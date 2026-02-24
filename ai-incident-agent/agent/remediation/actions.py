"""Individual remediation action implementations."""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


class ActionStatus(str, Enum):
    """Status of an action execution."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    TIMEOUT = "timeout"


@dataclass
class ActionResult:
    """Result of an action execution."""

    action_type: str
    status: ActionStatus
    message: str
    started_at: datetime
    completed_at: datetime | None = None
    duration_seconds: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)
    rollback_performed: bool = False
    error: str | None = None

    @property
    def success(self) -> bool:
        """Check if action was successful."""
        return self.status == ActionStatus.SUCCESS


class BaseAction(ABC):
    """Abstract base class for remediation actions."""

    action_type: str = "base"
    default_timeout: int = 300  # 5 minutes

    def __init__(
        self,
        k8s_client: Any,
        namespace: str = "default",
        timeout: int | None = None,
    ) -> None:
        """Initialize action.

        Args:
            k8s_client: Kubernetes client module
            namespace: Target namespace
            timeout: Execution timeout in seconds
        """
        self.k8s_client = k8s_client
        self.namespace = namespace
        self.timeout = timeout or self.default_timeout
        self.logger = logger.bind(action=self.action_type)

    @abstractmethod
    async def execute(self, **kwargs: Any) -> ActionResult:
        """Execute the remediation action.

        Args:
            **kwargs: Action-specific parameters

        Returns:
            ActionResult with execution details
        """
        pass

    @abstractmethod
    async def validate(self, **kwargs: Any) -> tuple[bool, str]:
        """Validate action can be executed.

        Args:
            **kwargs: Action-specific parameters

        Returns:
            Tuple of (is_valid, message)
        """
        pass

    @abstractmethod
    async def rollback(self, **kwargs: Any) -> ActionResult:
        """Rollback the action if possible.

        Args:
            **kwargs: Action-specific parameters

        Returns:
            ActionResult with rollback details
        """
        pass

    async def _execute_with_timeout(
        self,
        coro: Any,
        timeout: int | None = None,
    ) -> Any:
        """Execute coroutine with timeout.

        Args:
            coro: Coroutine to execute
            timeout: Timeout in seconds

        Returns:
            Result of coroutine

        Raises:
            asyncio.TimeoutError: If timeout is exceeded
        """
        return await asyncio.wait_for(
            coro,
            timeout=timeout or self.timeout,
        )

    def _create_result(
        self,
        status: ActionStatus,
        message: str,
        started_at: datetime,
        details: dict[str, Any] | None = None,
        error: str | None = None,
        rollback_performed: bool = False,
    ) -> ActionResult:
        """Create an ActionResult.

        Args:
            status: Action status
            message: Result message
            started_at: When action started
            details: Additional details
            error: Error message if failed
            rollback_performed: Whether rollback was done

        Returns:
            ActionResult instance
        """
        completed_at = datetime.now(timezone.utc)
        duration = (completed_at - started_at).total_seconds()

        return ActionResult(
            action_type=self.action_type,
            status=status,
            message=message,
            started_at=started_at,
            completed_at=completed_at,
            duration_seconds=duration,
            details=details or {},
            error=error,
            rollback_performed=rollback_performed,
        )


class RestartPodAction(BaseAction):
    """Restart a pod by deleting it (K8s will recreate via controller)."""

    action_type: str = "restart_pod"
    default_timeout: int = 120

    async def execute(
        self,
        pod_name: str,
        wait_for_ready: bool = True,
        **kwargs: Any,
    ) -> ActionResult:
        """Restart a pod by deleting it.

        Args:
            pod_name: Name of the pod to restart
            wait_for_ready: Wait for new pod to be ready

        Returns:
            ActionResult with execution details
        """
        started_at = datetime.now(timezone.utc)

        try:
            core_v1 = self.k8s_client.CoreV1Api()

            # Get pod info before deletion (for tracking)
            old_pod = await core_v1.read_namespaced_pod(
                name=pod_name,
                namespace=self.namespace,
            )
            owner_refs = old_pod.metadata.owner_references or []

            self.logger.info(
                "Deleting pod",
                pod=pod_name,
                namespace=self.namespace,
            )

            # Delete the pod
            await self._execute_with_timeout(
                core_v1.delete_namespaced_pod(
                    name=pod_name,
                    namespace=self.namespace,
                )
            )

            details = {
                "deleted_pod": pod_name,
                "namespace": self.namespace,
                "owner_kind": owner_refs[0].kind if owner_refs else None,
                "owner_name": owner_refs[0].name if owner_refs else None,
            }

            if wait_for_ready and owner_refs:
                # Wait for a new pod to be created and ready
                await self._wait_for_replacement_pod(
                    owner_refs[0].kind,
                    owner_refs[0].name,
                    pod_name,
                )
                details["replacement_ready"] = True

            self.logger.info(
                "Pod restarted successfully",
                pod=pod_name,
                namespace=self.namespace,
            )

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Successfully restarted pod {pod_name}",
                started_at=started_at,
                details=details,
            )

        except asyncio.TimeoutError:
            return self._create_result(
                status=ActionStatus.TIMEOUT,
                message=f"Timeout restarting pod {pod_name}",
                started_at=started_at,
                error="Operation timed out",
            )
        except Exception as e:
            self.logger.error(
                "Failed to restart pod",
                pod=pod_name,
                error=str(e),
            )
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to restart pod {pod_name}",
                started_at=started_at,
                error=str(e),
            )

    async def _wait_for_replacement_pod(
        self,
        owner_kind: str,
        owner_name: str,
        old_pod_name: str,
        max_wait: int = 60,
    ) -> None:
        """Wait for a replacement pod to be ready."""
        core_v1 = self.k8s_client.CoreV1Api()
        start_time = datetime.now(timezone.utc)

        while (datetime.now(timezone.utc) - start_time).total_seconds() < max_wait:
            pods = await core_v1.list_namespaced_pod(
                namespace=self.namespace,
                label_selector=f"app={owner_name}",
            )

            for pod in pods.items:
                # Skip the old pod
                if pod.metadata.name == old_pod_name:
                    continue

                # Check if new pod is ready
                if pod.status.phase == "Running":
                    conditions = pod.status.conditions or []
                    for cond in conditions:
                        if cond.type == "Ready" and cond.status == "True":
                            return

            await asyncio.sleep(2)

        self.logger.warning(
            "Replacement pod not ready within timeout",
            owner_kind=owner_kind,
            owner_name=owner_name,
        )

    async def validate(self, pod_name: str, **kwargs: Any) -> tuple[bool, str]:
        """Validate pod exists."""
        try:
            core_v1 = self.k8s_client.CoreV1Api()
            await core_v1.read_namespaced_pod(
                name=pod_name,
                namespace=self.namespace,
            )
            return True, f"Pod {pod_name} exists"
        except Exception as e:
            return False, f"Pod {pod_name} not found: {e}"

    async def rollback(self, **kwargs: Any) -> ActionResult:
        """Rollback not applicable for pod restart."""
        started_at = datetime.now(timezone.utc)
        return self._create_result(
            status=ActionStatus.SUCCESS,
            message="Rollback not applicable for pod restart (pod already recreated)",
            started_at=started_at,
        )


class RestartDeploymentAction(BaseAction):
    """Perform a rollout restart of a deployment."""

    action_type: str = "restart_deployment"
    default_timeout: int = 300

    async def execute(
        self,
        deployment_name: str,
        wait_for_rollout: bool = True,
        **kwargs: Any,
    ) -> ActionResult:
        """Restart deployment via rollout restart.

        Args:
            deployment_name: Name of the deployment
            wait_for_rollout: Wait for rollout to complete

        Returns:
            ActionResult with execution details
        """
        started_at = datetime.now(timezone.utc)

        try:
            apps_v1 = self.k8s_client.AppsV1Api()

            # Get current deployment
            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            # Store original generation for rollout tracking
            original_generation = deployment.metadata.generation

            # Trigger rollout restart by updating annotations
            restart_time = datetime.now(timezone.utc).isoformat()
            patch = {
                "spec": {
                    "template": {
                        "metadata": {
                            "annotations": {
                                "kubectl.kubernetes.io/restartedAt": restart_time
                            }
                        }
                    }
                }
            }

            self.logger.info(
                "Triggering deployment rollout restart",
                deployment=deployment_name,
                namespace=self.namespace,
            )

            await self._execute_with_timeout(
                apps_v1.patch_namespaced_deployment(
                    name=deployment_name,
                    namespace=self.namespace,
                    body=patch,
                )
            )

            details = {
                "deployment": deployment_name,
                "namespace": self.namespace,
                "restart_time": restart_time,
                "original_generation": original_generation,
            }

            if wait_for_rollout:
                rollout_success = await self._wait_for_rollout(
                    deployment_name,
                    original_generation,
                )
                details["rollout_completed"] = rollout_success

                if not rollout_success:
                    return self._create_result(
                        status=ActionStatus.FAILED,
                        message=f"Deployment {deployment_name} rollout did not complete in time",
                        started_at=started_at,
                        details=details,
                    )

            self.logger.info(
                "Deployment restarted successfully",
                deployment=deployment_name,
            )

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Successfully restarted deployment {deployment_name}",
                started_at=started_at,
                details=details,
            )

        except asyncio.TimeoutError:
            return self._create_result(
                status=ActionStatus.TIMEOUT,
                message=f"Timeout restarting deployment {deployment_name}",
                started_at=started_at,
                error="Operation timed out",
            )
        except Exception as e:
            self.logger.error(
                "Failed to restart deployment",
                deployment=deployment_name,
                error=str(e),
            )
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to restart deployment {deployment_name}",
                started_at=started_at,
                error=str(e),
            )

    async def _wait_for_rollout(
        self,
        deployment_name: str,
        original_generation: int,
        max_wait: int = 180,
    ) -> bool:
        """Wait for rollout to complete."""
        apps_v1 = self.k8s_client.AppsV1Api()
        start_time = datetime.now(timezone.utc)

        while (datetime.now(timezone.utc) - start_time).total_seconds() < max_wait:
            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            status = deployment.status
            spec = deployment.spec

            # Check if rollout is complete
            if (
                status.observed_generation > original_generation
                and status.updated_replicas == spec.replicas
                and status.ready_replicas == spec.replicas
                and status.available_replicas == spec.replicas
            ):
                return True

            await asyncio.sleep(5)

        return False

    async def validate(self, deployment_name: str, **kwargs: Any) -> tuple[bool, str]:
        """Validate deployment exists and is healthy."""
        try:
            apps_v1 = self.k8s_client.AppsV1Api()
            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            if deployment.status.ready_replicas == 0:
                return False, f"Deployment {deployment_name} has no ready replicas"

            return True, f"Deployment {deployment_name} is healthy"
        except Exception as e:
            return False, f"Deployment {deployment_name} not found: {e}"

    async def rollback(self, deployment_name: str, **kwargs: Any) -> ActionResult:
        """Rollback not needed - deployment restart is self-healing."""
        started_at = datetime.now(timezone.utc)
        return self._create_result(
            status=ActionStatus.SUCCESS,
            message="Rollback not needed for deployment restart",
            started_at=started_at,
        )


class ScaleDeploymentAction(BaseAction):
    """Scale a deployment to a target replica count."""

    action_type: str = "scale_deployment"
    default_timeout: int = 180

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize with original replica tracking."""
        super().__init__(*args, **kwargs)
        self._original_replicas: dict[str, int] = {}

    async def execute(
        self,
        deployment_name: str,
        replicas: int,
        wait_for_scale: bool = True,
        **kwargs: Any,
    ) -> ActionResult:
        """Scale deployment to target replicas.

        Args:
            deployment_name: Name of the deployment
            replicas: Target replica count
            wait_for_scale: Wait for scaling to complete

        Returns:
            ActionResult with execution details
        """
        started_at = datetime.now(timezone.utc)

        try:
            apps_v1 = self.k8s_client.AppsV1Api()

            # Get current deployment
            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            original_replicas = deployment.spec.replicas or 1
            self._original_replicas[deployment_name] = original_replicas

            self.logger.info(
                "Scaling deployment",
                deployment=deployment_name,
                from_replicas=original_replicas,
                to_replicas=replicas,
            )

            # Scale the deployment
            patch = {"spec": {"replicas": replicas}}
            await self._execute_with_timeout(
                apps_v1.patch_namespaced_deployment(
                    name=deployment_name,
                    namespace=self.namespace,
                    body=patch,
                )
            )

            details = {
                "deployment": deployment_name,
                "namespace": self.namespace,
                "original_replicas": original_replicas,
                "target_replicas": replicas,
            }

            if wait_for_scale:
                scale_success = await self._wait_for_scale(deployment_name, replicas)
                details["scale_completed"] = scale_success

                if not scale_success:
                    return self._create_result(
                        status=ActionStatus.FAILED,
                        message=f"Deployment {deployment_name} scaling did not complete",
                        started_at=started_at,
                        details=details,
                    )

            self.logger.info(
                "Deployment scaled successfully",
                deployment=deployment_name,
                replicas=replicas,
            )

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Scaled deployment {deployment_name} to {replicas} replicas",
                started_at=started_at,
                details=details,
            )

        except asyncio.TimeoutError:
            return self._create_result(
                status=ActionStatus.TIMEOUT,
                message=f"Timeout scaling deployment {deployment_name}",
                started_at=started_at,
                error="Operation timed out",
            )
        except Exception as e:
            self.logger.error(
                "Failed to scale deployment",
                deployment=deployment_name,
                error=str(e),
            )
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to scale deployment {deployment_name}",
                started_at=started_at,
                error=str(e),
            )

    async def _wait_for_scale(
        self,
        deployment_name: str,
        target_replicas: int,
        max_wait: int = 120,
    ) -> bool:
        """Wait for scaling to complete."""
        apps_v1 = self.k8s_client.AppsV1Api()
        start_time = datetime.now(timezone.utc)

        while (datetime.now(timezone.utc) - start_time).total_seconds() < max_wait:
            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            if deployment.status.ready_replicas == target_replicas:
                return True

            await asyncio.sleep(5)

        return False

    async def validate(
        self,
        deployment_name: str,
        replicas: int,
        **kwargs: Any,
    ) -> tuple[bool, str]:
        """Validate deployment and replica count."""
        if replicas < 0:
            return False, "Replica count cannot be negative"

        try:
            apps_v1 = self.k8s_client.AppsV1Api()
            await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )
            return True, f"Deployment {deployment_name} ready for scaling"
        except Exception as e:
            return False, f"Deployment {deployment_name} not found: {e}"

    async def rollback(self, deployment_name: str, **kwargs: Any) -> ActionResult:
        """Rollback to original replica count."""
        started_at = datetime.now(timezone.utc)

        original_replicas = self._original_replicas.get(deployment_name)
        if original_replicas is None:
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"No original replica count stored for {deployment_name}",
                started_at=started_at,
            )

        try:
            apps_v1 = self.k8s_client.AppsV1Api()
            patch = {"spec": {"replicas": original_replicas}}

            await apps_v1.patch_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
                body=patch,
            )

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Rolled back {deployment_name} to {original_replicas} replicas",
                started_at=started_at,
                rollback_performed=True,
                details={"restored_replicas": original_replicas},
            )

        except Exception as e:
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to rollback deployment {deployment_name}",
                started_at=started_at,
                error=str(e),
            )


class RollbackDeploymentAction(BaseAction):
    """Rollback a deployment to a previous revision."""

    action_type: str = "rollback_deployment"
    default_timeout: int = 300

    async def execute(
        self,
        deployment_name: str,
        revision: int | None = None,
        wait_for_rollout: bool = True,
        **kwargs: Any,
    ) -> ActionResult:
        """Rollback deployment to previous revision.

        Args:
            deployment_name: Name of the deployment
            revision: Target revision (None = previous)
            wait_for_rollout: Wait for rollout to complete

        Returns:
            ActionResult with execution details
        """
        started_at = datetime.now(timezone.utc)

        try:
            apps_v1 = self.k8s_client.AppsV1Api()

            # Get current deployment
            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            current_revision = deployment.metadata.annotations.get(
                "deployment.kubernetes.io/revision", "0"
            )

            # Get ReplicaSets to find rollback target
            replica_sets = await apps_v1.list_namespaced_replica_set(
                namespace=self.namespace,
                label_selector=f"app={deployment_name}",
            )

            # Find the previous ReplicaSet
            target_rs = None
            for rs in sorted(
                replica_sets.items,
                key=lambda x: int(
                    x.metadata.annotations.get(
                        "deployment.kubernetes.io/revision", "0"
                    )
                ),
                reverse=True,
            ):
                rs_revision = int(
                    rs.metadata.annotations.get(
                        "deployment.kubernetes.io/revision", "0"
                    )
                )
                if revision is not None:
                    if rs_revision == revision:
                        target_rs = rs
                        break
                elif rs_revision < int(current_revision):
                    target_rs = rs
                    break

            if target_rs is None:
                return self._create_result(
                    status=ActionStatus.FAILED,
                    message=f"No previous revision found for {deployment_name}",
                    started_at=started_at,
                )

            target_revision = target_rs.metadata.annotations.get(
                "deployment.kubernetes.io/revision"
            )

            self.logger.info(
                "Rolling back deployment",
                deployment=deployment_name,
                from_revision=current_revision,
                to_revision=target_revision,
            )

            # Perform rollback by patching with old template
            patch = {
                "spec": {
                    "template": target_rs.spec.template.to_dict(),
                }
            }

            await self._execute_with_timeout(
                apps_v1.patch_namespaced_deployment(
                    name=deployment_name,
                    namespace=self.namespace,
                    body=patch,
                )
            )

            details = {
                "deployment": deployment_name,
                "namespace": self.namespace,
                "from_revision": current_revision,
                "to_revision": target_revision,
            }

            if wait_for_rollout:
                rollout_success = await self._wait_for_rollout(deployment_name)
                details["rollout_completed"] = rollout_success

            self.logger.info(
                "Deployment rolled back successfully",
                deployment=deployment_name,
                to_revision=target_revision,
            )

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Rolled back {deployment_name} to revision {target_revision}",
                started_at=started_at,
                details=details,
            )

        except asyncio.TimeoutError:
            return self._create_result(
                status=ActionStatus.TIMEOUT,
                message=f"Timeout rolling back deployment {deployment_name}",
                started_at=started_at,
                error="Operation timed out",
            )
        except Exception as e:
            self.logger.error(
                "Failed to rollback deployment",
                deployment=deployment_name,
                error=str(e),
            )
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to rollback deployment {deployment_name}",
                started_at=started_at,
                error=str(e),
            )

    async def _wait_for_rollout(
        self,
        deployment_name: str,
        max_wait: int = 180,
    ) -> bool:
        """Wait for rollout to complete."""
        apps_v1 = self.k8s_client.AppsV1Api()
        start_time = datetime.now(timezone.utc)

        while (datetime.now(timezone.utc) - start_time).total_seconds() < max_wait:
            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            status = deployment.status
            spec = deployment.spec

            if (
                status.updated_replicas == spec.replicas
                and status.ready_replicas == spec.replicas
            ):
                return True

            await asyncio.sleep(5)

        return False

    async def validate(
        self,
        deployment_name: str,
        revision: int | None = None,
        **kwargs: Any,
    ) -> tuple[bool, str]:
        """Validate deployment has previous revisions."""
        try:
            apps_v1 = self.k8s_client.AppsV1Api()

            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            # Check for ReplicaSets
            replica_sets = await apps_v1.list_namespaced_replica_set(
                namespace=self.namespace,
                label_selector=f"app={deployment_name}",
            )

            if len(replica_sets.items) < 2:
                return False, f"No previous revisions available for {deployment_name}"

            return True, f"Deployment {deployment_name} has rollback history"
        except Exception as e:
            return False, f"Deployment {deployment_name} not found: {e}"

    async def rollback(self, **kwargs: Any) -> ActionResult:
        """Rollback not applicable - this IS the rollback action."""
        started_at = datetime.now(timezone.utc)
        return self._create_result(
            status=ActionStatus.SUCCESS,
            message="No further rollback available",
            started_at=started_at,
        )


class CordonNodeAction(BaseAction):
    """Mark a node as unschedulable."""

    action_type: str = "cordon_node"
    default_timeout: int = 60

    async def execute(
        self,
        node_name: str,
        **kwargs: Any,
    ) -> ActionResult:
        """Cordon a node.

        Args:
            node_name: Name of the node

        Returns:
            ActionResult with execution details
        """
        started_at = datetime.now(timezone.utc)

        try:
            core_v1 = self.k8s_client.CoreV1Api()

            # Get current node state
            node = await core_v1.read_node(name=node_name)
            was_schedulable = not node.spec.unschedulable

            if not was_schedulable:
                return self._create_result(
                    status=ActionStatus.SUCCESS,
                    message=f"Node {node_name} is already cordoned",
                    started_at=started_at,
                    details={"already_cordoned": True},
                )

            self.logger.info("Cordoning node", node=node_name)

            # Cordon the node
            patch = {"spec": {"unschedulable": True}}
            await self._execute_with_timeout(
                core_v1.patch_node(name=node_name, body=patch)
            )

            self.logger.info("Node cordoned successfully", node=node_name)

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Successfully cordoned node {node_name}",
                started_at=started_at,
                details={
                    "node": node_name,
                    "was_schedulable": was_schedulable,
                },
            )

        except asyncio.TimeoutError:
            return self._create_result(
                status=ActionStatus.TIMEOUT,
                message=f"Timeout cordoning node {node_name}",
                started_at=started_at,
                error="Operation timed out",
            )
        except Exception as e:
            self.logger.error(
                "Failed to cordon node",
                node=node_name,
                error=str(e),
            )
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to cordon node {node_name}",
                started_at=started_at,
                error=str(e),
            )

    async def validate(self, node_name: str, **kwargs: Any) -> tuple[bool, str]:
        """Validate node exists."""
        try:
            core_v1 = self.k8s_client.CoreV1Api()
            await core_v1.read_node(name=node_name)
            return True, f"Node {node_name} exists"
        except Exception as e:
            return False, f"Node {node_name} not found: {e}"

    async def rollback(self, node_name: str, **kwargs: Any) -> ActionResult:
        """Uncordon the node."""
        started_at = datetime.now(timezone.utc)

        try:
            core_v1 = self.k8s_client.CoreV1Api()
            patch = {"spec": {"unschedulable": False}}
            await core_v1.patch_node(name=node_name, body=patch)

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Uncordoned node {node_name}",
                started_at=started_at,
                rollback_performed=True,
            )

        except Exception as e:
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to uncordon node {node_name}",
                started_at=started_at,
                error=str(e),
            )


class DrainNodeAction(BaseAction):
    """Drain a node by evicting all pods."""

    action_type: str = "drain_node"
    default_timeout: int = 600

    async def execute(
        self,
        node_name: str,
        ignore_daemonsets: bool = True,
        delete_local_data: bool = False,
        force: bool = False,
        grace_period: int = 30,
        **kwargs: Any,
    ) -> ActionResult:
        """Drain a node.

        Args:
            node_name: Name of the node
            ignore_daemonsets: Ignore DaemonSet pods
            delete_local_data: Delete pods with local data
            force: Force delete pods
            grace_period: Pod termination grace period

        Returns:
            ActionResult with execution details
        """
        started_at = datetime.now(timezone.utc)

        try:
            core_v1 = self.k8s_client.CoreV1Api()

            # First cordon the node
            cordon_action = CordonNodeAction(self.k8s_client, self.namespace)
            cordon_result = await cordon_action.execute(node_name=node_name)

            if not cordon_result.success:
                return self._create_result(
                    status=ActionStatus.FAILED,
                    message=f"Failed to cordon node before drain: {cordon_result.message}",
                    started_at=started_at,
                    error=cordon_result.error,
                )

            self.logger.info(
                "Draining node",
                node=node_name,
                ignore_daemonsets=ignore_daemonsets,
            )

            # Get all pods on the node
            pods = await core_v1.list_pod_for_all_namespaces(
                field_selector=f"spec.nodeName={node_name}",
            )

            evicted_pods = []
            skipped_pods = []

            for pod in pods.items:
                pod_name = pod.metadata.name
                pod_namespace = pod.metadata.namespace

                # Skip DaemonSet pods if configured
                owner_refs = pod.metadata.owner_references or []
                is_daemonset = any(ref.kind == "DaemonSet" for ref in owner_refs)

                if is_daemonset and ignore_daemonsets:
                    skipped_pods.append(f"{pod_namespace}/{pod_name}")
                    continue

                # Skip mirror pods
                if pod.metadata.annotations and pod.metadata.annotations.get(
                    "kubernetes.io/config.mirror"
                ):
                    skipped_pods.append(f"{pod_namespace}/{pod_name}")
                    continue

                try:
                    # Evict the pod
                    eviction = self.k8s_client.V1Eviction(
                        metadata=self.k8s_client.V1ObjectMeta(
                            name=pod_name,
                            namespace=pod_namespace,
                        ),
                        delete_options=self.k8s_client.V1DeleteOptions(
                            grace_period_seconds=grace_period,
                        ),
                    )

                    await core_v1.create_namespaced_pod_eviction(
                        name=pod_name,
                        namespace=pod_namespace,
                        body=eviction,
                    )
                    evicted_pods.append(f"{pod_namespace}/{pod_name}")

                except Exception as e:
                    if force:
                        # Force delete
                        await core_v1.delete_namespaced_pod(
                            name=pod_name,
                            namespace=pod_namespace,
                            grace_period_seconds=0,
                        )
                        evicted_pods.append(f"{pod_namespace}/{pod_name}")
                    else:
                        self.logger.warning(
                            "Failed to evict pod",
                            pod=pod_name,
                            namespace=pod_namespace,
                            error=str(e),
                        )

            self.logger.info(
                "Node drained successfully",
                node=node_name,
                evicted_count=len(evicted_pods),
                skipped_count=len(skipped_pods),
            )

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Successfully drained node {node_name}",
                started_at=started_at,
                details={
                    "node": node_name,
                    "evicted_pods": evicted_pods,
                    "skipped_pods": skipped_pods,
                    "evicted_count": len(evicted_pods),
                    "skipped_count": len(skipped_pods),
                },
            )

        except asyncio.TimeoutError:
            return self._create_result(
                status=ActionStatus.TIMEOUT,
                message=f"Timeout draining node {node_name}",
                started_at=started_at,
                error="Operation timed out",
            )
        except Exception as e:
            self.logger.error(
                "Failed to drain node",
                node=node_name,
                error=str(e),
            )
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to drain node {node_name}",
                started_at=started_at,
                error=str(e),
            )

    async def validate(self, node_name: str, **kwargs: Any) -> tuple[bool, str]:
        """Validate node exists and is drainable."""
        try:
            core_v1 = self.k8s_client.CoreV1Api()
            node = await core_v1.read_node(name=node_name)

            # Check node conditions
            for condition in node.status.conditions or []:
                if condition.type == "Ready" and condition.status != "True":
                    return False, f"Node {node_name} is not ready"

            return True, f"Node {node_name} is ready for drain"
        except Exception as e:
            return False, f"Node {node_name} not found: {e}"

    async def rollback(self, node_name: str, **kwargs: Any) -> ActionResult:
        """Uncordon the node (pods will be rescheduled by their controllers)."""
        started_at = datetime.now(timezone.utc)

        try:
            core_v1 = self.k8s_client.CoreV1Api()
            patch = {"spec": {"unschedulable": False}}
            await core_v1.patch_node(name=node_name, body=patch)

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Uncordoned node {node_name} (pods must be rescheduled manually)",
                started_at=started_at,
                rollback_performed=True,
            )

        except Exception as e:
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to uncordon node {node_name}",
                started_at=started_at,
                error=str(e),
            )


class ApplyResourceLimitsAction(BaseAction):
    """Apply resource limits to a deployment."""

    action_type: str = "apply_resource_limits"
    default_timeout: int = 120

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize with original limits tracking."""
        super().__init__(*args, **kwargs)
        self._original_limits: dict[str, dict[str, Any]] = {}

    async def execute(
        self,
        deployment_name: str,
        container_name: str | None = None,
        cpu_limit: str | None = None,
        memory_limit: str | None = None,
        cpu_request: str | None = None,
        memory_request: str | None = None,
        **kwargs: Any,
    ) -> ActionResult:
        """Apply resource limits to deployment containers.

        Args:
            deployment_name: Name of the deployment
            container_name: Specific container (None = all)
            cpu_limit: CPU limit (e.g., "500m", "1")
            memory_limit: Memory limit (e.g., "512Mi", "1Gi")
            cpu_request: CPU request
            memory_request: Memory request

        Returns:
            ActionResult with execution details
        """
        started_at = datetime.now(timezone.utc)

        try:
            apps_v1 = self.k8s_client.AppsV1Api()

            # Get current deployment
            deployment = await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )

            # Store original limits
            containers = deployment.spec.template.spec.containers
            self._original_limits[deployment_name] = {
                c.name: {
                    "limits": c.resources.limits if c.resources else None,
                    "requests": c.resources.requests if c.resources else None,
                }
                for c in containers
            }

            self.logger.info(
                "Applying resource limits",
                deployment=deployment_name,
                container=container_name,
                cpu_limit=cpu_limit,
                memory_limit=memory_limit,
            )

            # Build resource patch
            new_resources: dict[str, dict[str, str]] = {}
            if cpu_limit or memory_limit:
                new_resources["limits"] = {}
                if cpu_limit:
                    new_resources["limits"]["cpu"] = cpu_limit
                if memory_limit:
                    new_resources["limits"]["memory"] = memory_limit

            if cpu_request or memory_request:
                new_resources["requests"] = {}
                if cpu_request:
                    new_resources["requests"]["cpu"] = cpu_request
                if memory_request:
                    new_resources["requests"]["memory"] = memory_request

            # Apply to specified container or all
            container_patches = []
            for container in containers:
                if container_name is None or container.name == container_name:
                    container_patches.append(
                        {
                            "name": container.name,
                            "resources": new_resources,
                        }
                    )

            patch = {
                "spec": {
                    "template": {
                        "spec": {
                            "containers": container_patches,
                        }
                    }
                }
            }

            await self._execute_with_timeout(
                apps_v1.patch_namespaced_deployment(
                    name=deployment_name,
                    namespace=self.namespace,
                    body=patch,
                )
            )

            self.logger.info(
                "Resource limits applied successfully",
                deployment=deployment_name,
            )

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Applied resource limits to {deployment_name}",
                started_at=started_at,
                details={
                    "deployment": deployment_name,
                    "namespace": self.namespace,
                    "new_resources": new_resources,
                    "containers_updated": [p["name"] for p in container_patches],
                },
            )

        except asyncio.TimeoutError:
            return self._create_result(
                status=ActionStatus.TIMEOUT,
                message=f"Timeout applying resource limits to {deployment_name}",
                started_at=started_at,
                error="Operation timed out",
            )
        except Exception as e:
            self.logger.error(
                "Failed to apply resource limits",
                deployment=deployment_name,
                error=str(e),
            )
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to apply resource limits to {deployment_name}",
                started_at=started_at,
                error=str(e),
            )

    async def validate(
        self,
        deployment_name: str,
        **kwargs: Any,
    ) -> tuple[bool, str]:
        """Validate deployment exists."""
        try:
            apps_v1 = self.k8s_client.AppsV1Api()
            await apps_v1.read_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
            )
            return True, f"Deployment {deployment_name} exists"
        except Exception as e:
            return False, f"Deployment {deployment_name} not found: {e}"

    async def rollback(self, deployment_name: str, **kwargs: Any) -> ActionResult:
        """Restore original resource limits."""
        started_at = datetime.now(timezone.utc)

        original = self._original_limits.get(deployment_name)
        if original is None:
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"No original limits stored for {deployment_name}",
                started_at=started_at,
            )

        try:
            apps_v1 = self.k8s_client.AppsV1Api()

            container_patches = [
                {
                    "name": name,
                    "resources": {
                        "limits": limits.get("limits"),
                        "requests": limits.get("requests"),
                    },
                }
                for name, limits in original.items()
            ]

            patch = {
                "spec": {
                    "template": {
                        "spec": {
                            "containers": container_patches,
                        }
                    }
                }
            }

            await apps_v1.patch_namespaced_deployment(
                name=deployment_name,
                namespace=self.namespace,
                body=patch,
            )

            return self._create_result(
                status=ActionStatus.SUCCESS,
                message=f"Restored original resource limits for {deployment_name}",
                started_at=started_at,
                rollback_performed=True,
            )

        except Exception as e:
            return self._create_result(
                status=ActionStatus.FAILED,
                message=f"Failed to restore resource limits for {deployment_name}",
                started_at=started_at,
                error=str(e),
            )


# Action registry for dynamic lookup
ACTION_REGISTRY: dict[str, type[BaseAction]] = {
    "restart_pod": RestartPodAction,
    "restart_deployment": RestartDeploymentAction,
    "scale_deployment": ScaleDeploymentAction,
    "rollback_deployment": RollbackDeploymentAction,
    "cordon_node": CordonNodeAction,
    "drain_node": DrainNodeAction,
    "apply_resource_limits": ApplyResourceLimitsAction,
}


def get_action_class(action_type: str) -> type[BaseAction] | None:
    """Get action class by type name.

    Args:
        action_type: Type of action

    Returns:
        Action class or None if not found
    """
    return ACTION_REGISTRY.get(action_type)
