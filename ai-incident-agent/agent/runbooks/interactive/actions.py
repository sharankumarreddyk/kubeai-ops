"""Action executor for runbook remediation actions.

This module provides safe execution of remediation actions with:
- Classification of safe vs dangerous actions
- Approval workflow for dangerous actions
- Implementation of common remediation actions (restart_pod, scale_up, rollback)
- Dry-run support for testing
- Audit logging of all actions
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional, Callable
import asyncio
import structlog

logger = structlog.get_logger()


class ActionType(str, Enum):
    """Types of remediation actions."""
    RESTART_POD = "restart_pod"
    RESTART_DEPLOYMENT = "restart_deployment"
    SCALE_UP = "scale_up"
    SCALE_DOWN = "scale_down"
    ROLLBACK = "rollback"
    APPLY_CONFIG = "apply_config"
    CORDON_NODE = "cordon_node"
    DRAIN_NODE = "drain_node"
    DELETE_POD = "delete_pod"
    PATCH_RESOURCE = "patch_resource"
    NOTIFY = "notify"
    QUERY_METRICS = "query_metrics"
    QUERY_LOGS = "query_logs"
    CHECK_HEALTH = "check_health"
    WAIT = "wait"


class ActionRisk(str, Enum):
    """Risk level of an action."""
    SAFE = "safe"          # Read-only operations, notifications
    LOW = "low"            # Restarts, health checks
    MEDIUM = "medium"      # Scaling operations
    HIGH = "high"          # Rollbacks, config changes
    CRITICAL = "critical"  # Node operations, deletes


# Classification of actions by risk level
SAFE_ACTIONS = {
    ActionType.NOTIFY,
    ActionType.QUERY_METRICS,
    ActionType.QUERY_LOGS,
    ActionType.CHECK_HEALTH,
    ActionType.WAIT,
}

LOW_RISK_ACTIONS = {
    ActionType.RESTART_POD,
    ActionType.RESTART_DEPLOYMENT,
}

MEDIUM_RISK_ACTIONS = {
    ActionType.SCALE_UP,
    ActionType.SCALE_DOWN,
    ActionType.PATCH_RESOURCE,
}

HIGH_RISK_ACTIONS = {
    ActionType.ROLLBACK,
    ActionType.APPLY_CONFIG,
    ActionType.DELETE_POD,
}

CRITICAL_ACTIONS = {
    ActionType.CORDON_NODE,
    ActionType.DRAIN_NODE,
}

# Dangerous actions that always require approval
DANGEROUS_ACTIONS = HIGH_RISK_ACTIONS | CRITICAL_ACTIONS


@dataclass
class ActionResult:
    """Result of executing an action."""
    action_type: str
    success: bool
    output: Any = None
    error: Optional[str] = None
    duration_seconds: float = 0.0
    dry_run: bool = False
    approved_by: Optional[str] = None
    rollback_available: bool = False
    rollback_data: Optional[dict] = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "action_type": self.action_type,
            "success": self.success,
            "output": self.output,
            "error": self.error,
            "duration_seconds": self.duration_seconds,
            "dry_run": self.dry_run,
            "approved_by": self.approved_by,
            "rollback_available": self.rollback_available,
            "rollback_data": self.rollback_data,
            "metadata": self.metadata,
        }


@dataclass
class ActionAuditEntry:
    """Audit log entry for an action."""
    timestamp: datetime
    action_type: str
    target: str
    namespace: str
    execution_id: str
    incident_id: str
    performed_by: str
    approved_by: Optional[str]
    success: bool
    dry_run: bool
    error: Optional[str] = None
    details: dict = field(default_factory=dict)


class ActionExecutor:
    """Execute remediation actions with safety controls.

    This executor provides:
    - Safe execution of Kubernetes operations
    - Approval workflow for dangerous actions
    - Dry-run mode for testing
    - Audit logging of all actions
    - Rollback capability where applicable
    """

    def __init__(
        self,
        k8s_client: Any,
        prometheus_client: Optional[Any] = None,
        loki_client: Optional[Any] = None,
        notification_callback: Optional[Callable] = None,
        dry_run: bool = False,
        auto_approve_safe: bool = True,
        auto_approve_low_risk: bool = False,
        audit_callback: Optional[Callable] = None,
    ):
        """Initialize the action executor.

        Args:
            k8s_client: Kubernetes client for cluster operations
            prometheus_client: Optional Prometheus client for metric queries
            loki_client: Optional Loki client for log queries
            notification_callback: Async callback for notifications
            dry_run: If True, simulate all actions without executing
            auto_approve_safe: Auto-approve safe actions
            auto_approve_low_risk: Auto-approve low-risk actions
            audit_callback: Callback for audit logging
        """
        self.k8s = k8s_client
        self.prometheus = prometheus_client
        self.loki = loki_client
        self.notify = notification_callback
        self.dry_run = dry_run
        self.auto_approve_safe = auto_approve_safe
        self.auto_approve_low_risk = auto_approve_low_risk
        self.audit_callback = audit_callback

        # Track original states for rollback
        self._rollback_states: dict[str, dict] = {}

        # Audit log
        self._audit_log: list[ActionAuditEntry] = []

    def get_action_risk(self, action_type: str) -> ActionRisk:
        """Get the risk level for an action type.

        Args:
            action_type: Type of action

        Returns:
            ActionRisk level
        """
        try:
            action = ActionType(action_type)
        except ValueError:
            return ActionRisk.HIGH  # Unknown actions are high risk

        if action in SAFE_ACTIONS:
            return ActionRisk.SAFE
        elif action in LOW_RISK_ACTIONS:
            return ActionRisk.LOW
        elif action in MEDIUM_RISK_ACTIONS:
            return ActionRisk.MEDIUM
        elif action in HIGH_RISK_ACTIONS:
            return ActionRisk.HIGH
        elif action in CRITICAL_ACTIONS:
            return ActionRisk.CRITICAL
        else:
            return ActionRisk.MEDIUM

    def requires_approval(self, action_type: str) -> bool:
        """Check if an action requires human approval.

        Args:
            action_type: Type of action

        Returns:
            True if approval is required
        """
        risk = self.get_action_risk(action_type)

        if risk == ActionRisk.SAFE:
            return not self.auto_approve_safe
        elif risk == ActionRisk.LOW:
            return not self.auto_approve_low_risk
        else:
            # Medium, high, and critical always require approval
            return True

    async def execute(
        self,
        action_type: str,
        parameters: dict,
        execution_id: str,
        incident_id: str,
        approved_by: Optional[str] = None,
        context: Optional[dict] = None,
    ) -> ActionResult:
        """Execute a remediation action.

        Args:
            action_type: Type of action to execute
            parameters: Action-specific parameters
            execution_id: ID of the runbook execution
            incident_id: ID of the incident
            approved_by: Who approved the action (if approval was required)
            context: Additional context for the action

        Returns:
            ActionResult with execution outcome
        """
        start_time = datetime.now(timezone.utc)
        context = context or {}

        logger.info(
            "Executing action",
            action_type=action_type,
            parameters=parameters,
            execution_id=execution_id,
            incident_id=incident_id,
            dry_run=self.dry_run,
        )

        try:
            # Route to appropriate handler
            if action_type == ActionType.RESTART_POD.value:
                result = await self.restart_pod(
                    namespace=parameters.get("namespace", "default"),
                    pod_name=parameters.get("pod_name"),
                    wait_for_ready=parameters.get("wait_for_ready", True),
                )
            elif action_type == ActionType.RESTART_DEPLOYMENT.value:
                result = await self.restart_deployment(
                    namespace=parameters.get("namespace", "default"),
                    deployment_name=parameters.get("deployment_name"),
                    wait_for_rollout=parameters.get("wait_for_rollout", True),
                )
            elif action_type == ActionType.SCALE_UP.value:
                result = await self.scale_deployment(
                    namespace=parameters.get("namespace", "default"),
                    deployment_name=parameters.get("deployment_name"),
                    replicas=parameters.get("replicas"),
                    direction="up",
                )
            elif action_type == ActionType.SCALE_DOWN.value:
                result = await self.scale_deployment(
                    namespace=parameters.get("namespace", "default"),
                    deployment_name=parameters.get("deployment_name"),
                    replicas=parameters.get("replicas"),
                    direction="down",
                )
            elif action_type == ActionType.ROLLBACK.value:
                result = await self.rollback_deployment(
                    namespace=parameters.get("namespace", "default"),
                    deployment_name=parameters.get("deployment_name"),
                    revision=parameters.get("revision"),
                )
            elif action_type == ActionType.DELETE_POD.value:
                result = await self.delete_pod(
                    namespace=parameters.get("namespace", "default"),
                    pod_name=parameters.get("pod_name"),
                    grace_period=parameters.get("grace_period", 30),
                )
            elif action_type == ActionType.CORDON_NODE.value:
                result = await self.cordon_node(
                    node_name=parameters.get("node_name"),
                )
            elif action_type == ActionType.DRAIN_NODE.value:
                result = await self.drain_node(
                    node_name=parameters.get("node_name"),
                    ignore_daemonsets=parameters.get("ignore_daemonsets", True),
                    force=parameters.get("force", False),
                )
            elif action_type == ActionType.NOTIFY.value:
                result = await self.send_notification(
                    message=parameters.get("message", ""),
                    severity=parameters.get("severity", "info"),
                    context=context,
                )
            elif action_type == ActionType.QUERY_METRICS.value:
                result = await self.query_metrics(
                    query=parameters.get("query", ""),
                    timeout=parameters.get("timeout", 30),
                )
            elif action_type == ActionType.QUERY_LOGS.value:
                result = await self.query_logs(
                    query=parameters.get("query", ""),
                    limit=parameters.get("limit", 100),
                )
            elif action_type == ActionType.CHECK_HEALTH.value:
                result = await self.check_health(
                    namespace=parameters.get("namespace", "default"),
                    resource_type=parameters.get("resource_type", "deployment"),
                    resource_name=parameters.get("resource_name"),
                )
            elif action_type == ActionType.WAIT.value:
                result = await self.wait_action(
                    seconds=parameters.get("seconds", 30),
                )
            else:
                result = ActionResult(
                    action_type=action_type,
                    success=False,
                    error=f"Unknown action type: {action_type}",
                )

            # Set common fields
            result.approved_by = approved_by
            result.dry_run = self.dry_run
            result.duration_seconds = (
                datetime.now(timezone.utc) - start_time
            ).total_seconds()

            # Audit log
            await self._audit_action(
                action_type=action_type,
                target=parameters.get("deployment_name")
                or parameters.get("pod_name")
                or parameters.get("node_name")
                or "unknown",
                namespace=parameters.get("namespace", "default"),
                execution_id=execution_id,
                incident_id=incident_id,
                approved_by=approved_by,
                result=result,
            )

            return result

        except Exception as e:
            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            logger.error(
                "Action execution failed",
                action_type=action_type,
                error=str(e),
                exc_info=True,
            )

            result = ActionResult(
                action_type=action_type,
                success=False,
                error=str(e),
                duration_seconds=duration,
                dry_run=self.dry_run,
                approved_by=approved_by,
            )

            await self._audit_action(
                action_type=action_type,
                target=parameters.get("deployment_name")
                or parameters.get("pod_name")
                or "unknown",
                namespace=parameters.get("namespace", "default"),
                execution_id=execution_id,
                incident_id=incident_id,
                approved_by=approved_by,
                result=result,
            )

            return result

    async def restart_pod(
        self,
        namespace: str,
        pod_name: str,
        wait_for_ready: bool = True,
        timeout: int = 120,
    ) -> ActionResult:
        """Restart a pod by deleting it.

        The pod's controller (Deployment, StatefulSet, etc.) will recreate it.

        Args:
            namespace: Kubernetes namespace
            pod_name: Name of the pod to restart
            wait_for_ready: Wait for the new pod to be ready
            timeout: Timeout in seconds for waiting

        Returns:
            ActionResult with execution details
        """
        if self.dry_run:
            return ActionResult(
                action_type=ActionType.RESTART_POD.value,
                success=True,
                output={"message": f"Would restart pod {namespace}/{pod_name}"},
                dry_run=True,
            )

        if not self.k8s:
            return ActionResult(
                action_type=ActionType.RESTART_POD.value,
                success=False,
                error="Kubernetes client not configured",
            )

        try:
            # Get pod info before deletion
            if hasattr(self.k8s, "get_pod"):
                pod_info = await self.k8s.get_pod(namespace, pod_name)
                owner_refs = pod_info.get("metadata", {}).get("ownerReferences", [])
            else:
                owner_refs = []

            # Delete the pod
            if hasattr(self.k8s, "delete_pod"):
                await self.k8s.delete_pod(namespace, pod_name)
            else:
                return ActionResult(
                    action_type=ActionType.RESTART_POD.value,
                    success=False,
                    error="K8s client does not support delete_pod",
                )

            output = {
                "deleted_pod": pod_name,
                "namespace": namespace,
                "owner": owner_refs[0] if owner_refs else None,
            }

            # Wait for replacement pod if requested
            if wait_for_ready and owner_refs:
                owner_name = owner_refs[0].get("name", "")
                if hasattr(self.k8s, "wait_for_pod_ready"):
                    ready = await asyncio.wait_for(
                        self.k8s.wait_for_pod_ready(namespace, owner_name),
                        timeout=timeout,
                    )
                    output["replacement_ready"] = ready

            logger.info(
                "Pod restarted",
                namespace=namespace,
                pod_name=pod_name,
            )

            return ActionResult(
                action_type=ActionType.RESTART_POD.value,
                success=True,
                output=output,
            )

        except asyncio.TimeoutError:
            return ActionResult(
                action_type=ActionType.RESTART_POD.value,
                success=False,
                error=f"Timeout waiting for pod restart after {timeout}s",
            )
        except Exception as e:
            return ActionResult(
                action_type=ActionType.RESTART_POD.value,
                success=False,
                error=str(e),
            )

    async def restart_deployment(
        self,
        namespace: str,
        deployment_name: str,
        wait_for_rollout: bool = True,
        timeout: int = 300,
    ) -> ActionResult:
        """Restart a deployment by triggering a rollout restart.

        Args:
            namespace: Kubernetes namespace
            deployment_name: Name of the deployment
            wait_for_rollout: Wait for rollout to complete
            timeout: Timeout in seconds

        Returns:
            ActionResult with execution details
        """
        if self.dry_run:
            return ActionResult(
                action_type=ActionType.RESTART_DEPLOYMENT.value,
                success=True,
                output={"message": f"Would restart deployment {namespace}/{deployment_name}"},
                dry_run=True,
            )

        if not self.k8s:
            return ActionResult(
                action_type=ActionType.RESTART_DEPLOYMENT.value,
                success=False,
                error="Kubernetes client not configured",
            )

        try:
            restart_time = datetime.now(timezone.utc).isoformat()

            # Patch deployment with restart annotation
            if hasattr(self.k8s, "patch_deployment"):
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
                await self.k8s.patch_deployment(namespace, deployment_name, patch)
            else:
                return ActionResult(
                    action_type=ActionType.RESTART_DEPLOYMENT.value,
                    success=False,
                    error="K8s client does not support patch_deployment",
                )

            output = {
                "deployment": deployment_name,
                "namespace": namespace,
                "restart_time": restart_time,
            }

            # Wait for rollout if requested
            if wait_for_rollout:
                if hasattr(self.k8s, "wait_for_rollout"):
                    success = await asyncio.wait_for(
                        self.k8s.wait_for_rollout(namespace, deployment_name),
                        timeout=timeout,
                    )
                    output["rollout_completed"] = success

            logger.info(
                "Deployment restarted",
                namespace=namespace,
                deployment_name=deployment_name,
            )

            return ActionResult(
                action_type=ActionType.RESTART_DEPLOYMENT.value,
                success=True,
                output=output,
            )

        except asyncio.TimeoutError:
            return ActionResult(
                action_type=ActionType.RESTART_DEPLOYMENT.value,
                success=False,
                error=f"Timeout waiting for rollout after {timeout}s",
            )
        except Exception as e:
            return ActionResult(
                action_type=ActionType.RESTART_DEPLOYMENT.value,
                success=False,
                error=str(e),
            )

    async def scale_deployment(
        self,
        namespace: str,
        deployment_name: str,
        replicas: Optional[int] = None,
        direction: str = "up",
        increment: int = 1,
        wait_for_scale: bool = True,
        timeout: int = 180,
    ) -> ActionResult:
        """Scale a deployment up or down.

        Args:
            namespace: Kubernetes namespace
            deployment_name: Name of the deployment
            replicas: Target replica count (if None, use increment)
            direction: "up" or "down"
            increment: Number of replicas to add/remove
            wait_for_scale: Wait for scaling to complete
            timeout: Timeout in seconds

        Returns:
            ActionResult with execution details
        """
        if not self.k8s:
            return ActionResult(
                action_type=ActionType.SCALE_UP.value if direction == "up" else ActionType.SCALE_DOWN.value,
                success=False,
                error="Kubernetes client not configured",
            )

        try:
            # Get current deployment state
            current_replicas = 1
            if hasattr(self.k8s, "get_deployment"):
                deployment = await self.k8s.get_deployment(namespace, deployment_name)
                current_replicas = deployment.get("spec", {}).get("replicas", 1)

            # Calculate target replicas
            if replicas is not None:
                target_replicas = replicas
            elif direction == "up":
                target_replicas = current_replicas + increment
            else:
                target_replicas = max(1, current_replicas - increment)

            # Store for rollback
            rollback_key = f"{namespace}/{deployment_name}"
            self._rollback_states[rollback_key] = {
                "type": "scale",
                "original_replicas": current_replicas,
            }

            if self.dry_run:
                return ActionResult(
                    action_type=ActionType.SCALE_UP.value if direction == "up" else ActionType.SCALE_DOWN.value,
                    success=True,
                    output={
                        "message": f"Would scale {namespace}/{deployment_name} from {current_replicas} to {target_replicas}",
                        "current_replicas": current_replicas,
                        "target_replicas": target_replicas,
                    },
                    dry_run=True,
                    rollback_available=True,
                    rollback_data={"original_replicas": current_replicas},
                )

            # Perform scale
            if hasattr(self.k8s, "scale_deployment"):
                await self.k8s.scale_deployment(namespace, deployment_name, target_replicas)
            elif hasattr(self.k8s, "patch_deployment"):
                patch = {"spec": {"replicas": target_replicas}}
                await self.k8s.patch_deployment(namespace, deployment_name, patch)
            else:
                return ActionResult(
                    action_type=ActionType.SCALE_UP.value,
                    success=False,
                    error="K8s client does not support scaling",
                )

            output = {
                "deployment": deployment_name,
                "namespace": namespace,
                "original_replicas": current_replicas,
                "target_replicas": target_replicas,
            }

            # Wait for scale if requested
            if wait_for_scale:
                if hasattr(self.k8s, "wait_for_replicas"):
                    success = await asyncio.wait_for(
                        self.k8s.wait_for_replicas(namespace, deployment_name, target_replicas),
                        timeout=timeout,
                    )
                    output["scale_completed"] = success

            logger.info(
                "Deployment scaled",
                namespace=namespace,
                deployment_name=deployment_name,
                from_replicas=current_replicas,
                to_replicas=target_replicas,
            )

            return ActionResult(
                action_type=ActionType.SCALE_UP.value if direction == "up" else ActionType.SCALE_DOWN.value,
                success=True,
                output=output,
                rollback_available=True,
                rollback_data={"original_replicas": current_replicas},
            )

        except asyncio.TimeoutError:
            return ActionResult(
                action_type=ActionType.SCALE_UP.value,
                success=False,
                error=f"Timeout waiting for scale after {timeout}s",
            )
        except Exception as e:
            return ActionResult(
                action_type=ActionType.SCALE_UP.value,
                success=False,
                error=str(e),
            )

    async def rollback_deployment(
        self,
        namespace: str,
        deployment_name: str,
        revision: Optional[int] = None,
        wait_for_rollout: bool = True,
        timeout: int = 300,
    ) -> ActionResult:
        """Rollback a deployment to a previous revision.

        Args:
            namespace: Kubernetes namespace
            deployment_name: Name of the deployment
            revision: Target revision (None = previous)
            wait_for_rollout: Wait for rollout to complete
            timeout: Timeout in seconds

        Returns:
            ActionResult with execution details
        """
        if self.dry_run:
            return ActionResult(
                action_type=ActionType.ROLLBACK.value,
                success=True,
                output={
                    "message": f"Would rollback {namespace}/{deployment_name} to revision {revision or 'previous'}"
                },
                dry_run=True,
            )

        if not self.k8s:
            return ActionResult(
                action_type=ActionType.ROLLBACK.value,
                success=False,
                error="Kubernetes client not configured",
            )

        try:
            # Perform rollback
            if hasattr(self.k8s, "rollback_deployment"):
                result = await self.k8s.rollback_deployment(
                    namespace, deployment_name, revision
                )
            else:
                return ActionResult(
                    action_type=ActionType.ROLLBACK.value,
                    success=False,
                    error="K8s client does not support rollback_deployment",
                )

            output = {
                "deployment": deployment_name,
                "namespace": namespace,
                "target_revision": revision or "previous",
                "result": result,
            }

            # Wait for rollout if requested
            if wait_for_rollout:
                if hasattr(self.k8s, "wait_for_rollout"):
                    success = await asyncio.wait_for(
                        self.k8s.wait_for_rollout(namespace, deployment_name),
                        timeout=timeout,
                    )
                    output["rollout_completed"] = success

            logger.info(
                "Deployment rolled back",
                namespace=namespace,
                deployment_name=deployment_name,
                revision=revision,
            )

            return ActionResult(
                action_type=ActionType.ROLLBACK.value,
                success=True,
                output=output,
            )

        except asyncio.TimeoutError:
            return ActionResult(
                action_type=ActionType.ROLLBACK.value,
                success=False,
                error=f"Timeout waiting for rollout after {timeout}s",
            )
        except Exception as e:
            return ActionResult(
                action_type=ActionType.ROLLBACK.value,
                success=False,
                error=str(e),
            )

    async def delete_pod(
        self,
        namespace: str,
        pod_name: str,
        grace_period: int = 30,
    ) -> ActionResult:
        """Delete a pod.

        Args:
            namespace: Kubernetes namespace
            pod_name: Name of the pod
            grace_period: Termination grace period in seconds

        Returns:
            ActionResult with execution details
        """
        if self.dry_run:
            return ActionResult(
                action_type=ActionType.DELETE_POD.value,
                success=True,
                output={"message": f"Would delete pod {namespace}/{pod_name}"},
                dry_run=True,
            )

        if not self.k8s:
            return ActionResult(
                action_type=ActionType.DELETE_POD.value,
                success=False,
                error="Kubernetes client not configured",
            )

        try:
            if hasattr(self.k8s, "delete_pod"):
                await self.k8s.delete_pod(namespace, pod_name, grace_period=grace_period)
            else:
                return ActionResult(
                    action_type=ActionType.DELETE_POD.value,
                    success=False,
                    error="K8s client does not support delete_pod",
                )

            logger.info(
                "Pod deleted",
                namespace=namespace,
                pod_name=pod_name,
            )

            return ActionResult(
                action_type=ActionType.DELETE_POD.value,
                success=True,
                output={
                    "pod_name": pod_name,
                    "namespace": namespace,
                    "grace_period": grace_period,
                },
            )

        except Exception as e:
            return ActionResult(
                action_type=ActionType.DELETE_POD.value,
                success=False,
                error=str(e),
            )

    async def cordon_node(
        self,
        node_name: str,
    ) -> ActionResult:
        """Cordon a node (mark as unschedulable).

        Args:
            node_name: Name of the node

        Returns:
            ActionResult with execution details
        """
        if self.dry_run:
            return ActionResult(
                action_type=ActionType.CORDON_NODE.value,
                success=True,
                output={"message": f"Would cordon node {node_name}"},
                dry_run=True,
                rollback_available=True,
            )

        if not self.k8s:
            return ActionResult(
                action_type=ActionType.CORDON_NODE.value,
                success=False,
                error="Kubernetes client not configured",
            )

        try:
            if hasattr(self.k8s, "cordon_node"):
                await self.k8s.cordon_node(node_name)
            elif hasattr(self.k8s, "patch_node"):
                patch = {"spec": {"unschedulable": True}}
                await self.k8s.patch_node(node_name, patch)
            else:
                return ActionResult(
                    action_type=ActionType.CORDON_NODE.value,
                    success=False,
                    error="K8s client does not support cordon operations",
                )

            logger.info("Node cordoned", node_name=node_name)

            return ActionResult(
                action_type=ActionType.CORDON_NODE.value,
                success=True,
                output={"node_name": node_name, "unschedulable": True},
                rollback_available=True,
                rollback_data={"action": "uncordon"},
            )

        except Exception as e:
            return ActionResult(
                action_type=ActionType.CORDON_NODE.value,
                success=False,
                error=str(e),
            )

    async def drain_node(
        self,
        node_name: str,
        ignore_daemonsets: bool = True,
        force: bool = False,
        grace_period: int = 30,
        timeout: int = 600,
    ) -> ActionResult:
        """Drain a node (evict all pods).

        Args:
            node_name: Name of the node
            ignore_daemonsets: Ignore DaemonSet pods
            force: Force eviction
            grace_period: Pod termination grace period
            timeout: Overall timeout in seconds

        Returns:
            ActionResult with execution details
        """
        if self.dry_run:
            return ActionResult(
                action_type=ActionType.DRAIN_NODE.value,
                success=True,
                output={
                    "message": f"Would drain node {node_name}",
                    "ignore_daemonsets": ignore_daemonsets,
                    "force": force,
                },
                dry_run=True,
                rollback_available=True,
            )

        if not self.k8s:
            return ActionResult(
                action_type=ActionType.DRAIN_NODE.value,
                success=False,
                error="Kubernetes client not configured",
            )

        try:
            # First cordon the node
            cordon_result = await self.cordon_node(node_name)
            if not cordon_result.success:
                return cordon_result

            # Then drain
            if hasattr(self.k8s, "drain_node"):
                result = await asyncio.wait_for(
                    self.k8s.drain_node(
                        node_name,
                        ignore_daemonsets=ignore_daemonsets,
                        force=force,
                        grace_period=grace_period,
                    ),
                    timeout=timeout,
                )
                evicted = result.get("evicted", [])
                skipped = result.get("skipped", [])
            else:
                evicted = []
                skipped = []

            logger.info(
                "Node drained",
                node_name=node_name,
                evicted_count=len(evicted),
                skipped_count=len(skipped),
            )

            return ActionResult(
                action_type=ActionType.DRAIN_NODE.value,
                success=True,
                output={
                    "node_name": node_name,
                    "evicted_pods": evicted,
                    "skipped_pods": skipped,
                    "evicted_count": len(evicted),
                },
                rollback_available=True,
                rollback_data={"action": "uncordon"},
            )

        except asyncio.TimeoutError:
            return ActionResult(
                action_type=ActionType.DRAIN_NODE.value,
                success=False,
                error=f"Timeout draining node after {timeout}s",
            )
        except Exception as e:
            return ActionResult(
                action_type=ActionType.DRAIN_NODE.value,
                success=False,
                error=str(e),
            )

    async def send_notification(
        self,
        message: str,
        severity: str = "info",
        context: Optional[dict] = None,
    ) -> ActionResult:
        """Send a notification.

        Args:
            message: Notification message
            severity: Severity level
            context: Additional context

        Returns:
            ActionResult
        """
        if self.notify:
            try:
                await self.notify({
                    "type": "notification",
                    "message": message,
                    "severity": severity,
                    "context": context or {},
                })
                return ActionResult(
                    action_type=ActionType.NOTIFY.value,
                    success=True,
                    output={"message": message, "sent": True},
                )
            except Exception as e:
                return ActionResult(
                    action_type=ActionType.NOTIFY.value,
                    success=False,
                    error=str(e),
                )
        else:
            return ActionResult(
                action_type=ActionType.NOTIFY.value,
                success=True,
                output={"message": message, "sent": False, "reason": "No notification callback configured"},
            )

    async def query_metrics(
        self,
        query: str,
        timeout: int = 30,
    ) -> ActionResult:
        """Query Prometheus metrics.

        Args:
            query: PromQL query
            timeout: Query timeout

        Returns:
            ActionResult with query results
        """
        if not self.prometheus:
            return ActionResult(
                action_type=ActionType.QUERY_METRICS.value,
                success=False,
                error="Prometheus client not configured",
            )

        try:
            result = await asyncio.wait_for(
                self.prometheus.query(query),
                timeout=timeout,
            )

            return ActionResult(
                action_type=ActionType.QUERY_METRICS.value,
                success=True,
                output={"query": query, "result": result},
            )

        except asyncio.TimeoutError:
            return ActionResult(
                action_type=ActionType.QUERY_METRICS.value,
                success=False,
                error=f"Query timed out after {timeout}s",
            )
        except Exception as e:
            return ActionResult(
                action_type=ActionType.QUERY_METRICS.value,
                success=False,
                error=str(e),
            )

    async def query_logs(
        self,
        query: str,
        limit: int = 100,
        timeout: int = 30,
    ) -> ActionResult:
        """Query Loki logs.

        Args:
            query: LogQL query
            limit: Maximum log entries
            timeout: Query timeout

        Returns:
            ActionResult with query results
        """
        if not self.loki:
            return ActionResult(
                action_type=ActionType.QUERY_LOGS.value,
                success=False,
                error="Loki client not configured",
            )

        try:
            result = await asyncio.wait_for(
                self.loki.query(query, limit=limit),
                timeout=timeout,
            )

            return ActionResult(
                action_type=ActionType.QUERY_LOGS.value,
                success=True,
                output={"query": query, "result": result, "count": len(result) if result else 0},
            )

        except asyncio.TimeoutError:
            return ActionResult(
                action_type=ActionType.QUERY_LOGS.value,
                success=False,
                error=f"Query timed out after {timeout}s",
            )
        except Exception as e:
            return ActionResult(
                action_type=ActionType.QUERY_LOGS.value,
                success=False,
                error=str(e),
            )

    async def check_health(
        self,
        namespace: str,
        resource_type: str,
        resource_name: str,
    ) -> ActionResult:
        """Check health of a Kubernetes resource.

        Args:
            namespace: Kubernetes namespace
            resource_type: Type of resource (deployment, pod, service)
            resource_name: Name of the resource

        Returns:
            ActionResult with health status
        """
        if not self.k8s:
            return ActionResult(
                action_type=ActionType.CHECK_HEALTH.value,
                success=False,
                error="Kubernetes client not configured",
            )

        try:
            healthy = False
            details = {}

            if resource_type == "deployment":
                if hasattr(self.k8s, "get_deployment_status"):
                    status = await self.k8s.get_deployment_status(namespace, resource_name)
                    healthy = status.get("available", False)
                    details = status
            elif resource_type == "pod":
                if hasattr(self.k8s, "get_pod_status"):
                    status = await self.k8s.get_pod_status(namespace, resource_name)
                    healthy = status.get("ready", False)
                    details = status
            elif resource_type == "service":
                if hasattr(self.k8s, "get_service_endpoints"):
                    endpoints = await self.k8s.get_service_endpoints(namespace, resource_name)
                    healthy = bool(endpoints.get("endpoints"))
                    details = endpoints

            return ActionResult(
                action_type=ActionType.CHECK_HEALTH.value,
                success=True,
                output={
                    "resource_type": resource_type,
                    "resource_name": resource_name,
                    "namespace": namespace,
                    "healthy": healthy,
                    "details": details,
                },
            )

        except Exception as e:
            return ActionResult(
                action_type=ActionType.CHECK_HEALTH.value,
                success=False,
                error=str(e),
            )

    async def wait_action(
        self,
        seconds: int = 30,
    ) -> ActionResult:
        """Wait for a specified duration.

        Args:
            seconds: Number of seconds to wait

        Returns:
            ActionResult
        """
        await asyncio.sleep(seconds)

        return ActionResult(
            action_type=ActionType.WAIT.value,
            success=True,
            output={"waited_seconds": seconds},
        )

    async def rollback_action(
        self,
        execution_key: str,
    ) -> ActionResult:
        """Rollback a previously executed action.

        Args:
            execution_key: Key identifying the execution to rollback

        Returns:
            ActionResult with rollback details
        """
        state = self._rollback_states.get(execution_key)
        if not state:
            return ActionResult(
                action_type="rollback",
                success=False,
                error=f"No rollback state found for {execution_key}",
            )

        rollback_type = state.get("type")

        if rollback_type == "scale":
            namespace, deployment = execution_key.split("/")
            return await self.scale_deployment(
                namespace=namespace,
                deployment_name=deployment,
                replicas=state.get("original_replicas", 1),
            )

        return ActionResult(
            action_type="rollback",
            success=False,
            error=f"Unknown rollback type: {rollback_type}",
        )

    async def _audit_action(
        self,
        action_type: str,
        target: str,
        namespace: str,
        execution_id: str,
        incident_id: str,
        approved_by: Optional[str],
        result: ActionResult,
    ) -> None:
        """Log action for audit trail.

        Args:
            action_type: Type of action
            target: Target resource
            namespace: Kubernetes namespace
            execution_id: Execution ID
            incident_id: Incident ID
            approved_by: Approver
            result: Action result
        """
        entry = ActionAuditEntry(
            timestamp=datetime.now(timezone.utc),
            action_type=action_type,
            target=target,
            namespace=namespace,
            execution_id=execution_id,
            incident_id=incident_id,
            performed_by="ai-incident-agent",
            approved_by=approved_by,
            success=result.success,
            dry_run=result.dry_run,
            error=result.error,
            details=result.output if isinstance(result.output, dict) else {"output": result.output},
        )

        self._audit_log.append(entry)

        # Call audit callback if configured
        if self.audit_callback:
            try:
                await self.audit_callback(entry)
            except Exception as e:
                logger.error("Audit callback failed", error=str(e))

        logger.info(
            "Action audited",
            action_type=action_type,
            target=target,
            success=result.success,
            dry_run=result.dry_run,
        )

    def get_audit_log(
        self,
        limit: int = 100,
        execution_id: Optional[str] = None,
        incident_id: Optional[str] = None,
    ) -> list[ActionAuditEntry]:
        """Get audit log entries.

        Args:
            limit: Maximum entries to return
            execution_id: Filter by execution ID
            incident_id: Filter by incident ID

        Returns:
            List of audit entries
        """
        entries = self._audit_log

        if execution_id:
            entries = [e for e in entries if e.execution_id == execution_id]

        if incident_id:
            entries = [e for e in entries if e.incident_id == incident_id]

        # Return most recent first
        return sorted(entries, key=lambda e: e.timestamp, reverse=True)[:limit]
