"""Remediation executor for safely executing automated incident responses.

This module provides a high-level interface for executing remediation actions
with proper validation, cooldown checks, and execution tracking.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import structlog

from .remediation import (
    CooldownManager,
    ValidationChain,
    ValidationContext,
    ValidateClusterCapacity,
    ValidateDeploymentHealthy,
    ValidateNotCriticalWorkload,
    ValidateNotInCooldown,
    ValidateResourceExists,
)
from .remediation.actions import (
    ACTION_REGISTRY,
    ActionResult,
    ActionStatus,
    BaseAction,
    CordonNodeAction,
    RestartDeploymentAction,
    RestartPodAction,
    RollbackDeploymentAction,
    ScaleDeploymentAction,
    get_action_class,
)

logger = structlog.get_logger(__name__)


class ExecutionMode(str, Enum):
    """Mode of execution for remediation actions."""

    AUTO = "auto"  # Fully automated execution
    SEMI_AUTO = "semi_auto"  # Requires approval for dangerous actions
    MANUAL = "manual"  # All actions require approval


@dataclass
class ExecutionRequest:
    """Request to execute a remediation action."""

    action_type: str
    resource_type: str
    resource_name: str
    namespace: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    incident_id: str | None = None
    requested_by: str | None = None
    approved: bool = False
    approved_by: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionResult:
    """Result of a remediation execution."""

    request: ExecutionRequest
    action_result: ActionResult | None
    validation_passed: bool
    validation_messages: list[str]
    cooldown_started: bool = False
    cooldown_expires_at: datetime | None = None
    executed_at: datetime | None = None

    @property
    def success(self) -> bool:
        """Check if execution was successful."""
        return (
            self.validation_passed
            and self.action_result is not None
            and self.action_result.success
        )


class RemediationExecutor:
    """Executes remediation actions safely with validation and cooldown management."""

    def __init__(
        self,
        k8s_client: Any = None,
        cooldown_manager: CooldownManager | None = None,
        execution_mode: ExecutionMode = ExecutionMode.SEMI_AUTO,
        max_concurrent_actions: int = 5,
        enable_validation: bool = True,
    ) -> None:
        """Initialize RemediationExecutor.

        Args:
            k8s_client: Kubernetes client module (kubernetes_asyncio.client)
            cooldown_manager: CooldownManager instance for tracking cooldowns
            execution_mode: Mode of execution (auto, semi_auto, manual)
            max_concurrent_actions: Maximum concurrent action executions
            enable_validation: Whether to run pre-execution validation
        """
        self.k8s_client = k8s_client
        self.cooldown_manager = cooldown_manager or CooldownManager()
        self.execution_mode = execution_mode
        self.max_concurrent_actions = max_concurrent_actions
        self.enable_validation = enable_validation

        self._semaphore = asyncio.Semaphore(max_concurrent_actions)
        self._action_instances: dict[str, BaseAction] = {}
        self._execution_history: list[ExecutionResult] = []

        self.logger = logger.bind(component="remediation_executor")

    async def initialize(self) -> None:
        """Initialize the executor and load Kubernetes client if not provided."""
        if self.k8s_client is None:
            try:
                from kubernetes_asyncio import client, config

                # Try in-cluster config first, fall back to kubeconfig
                try:
                    config.load_incluster_config()
                    self.logger.info("Loaded in-cluster Kubernetes config")
                except config.ConfigException:
                    await config.load_kube_config()
                    self.logger.info("Loaded kubeconfig")

                self.k8s_client = client
            except ImportError:
                self.logger.warning(
                    "kubernetes_asyncio not installed, running in dry-run mode"
                )
            except Exception as e:
                self.logger.error(
                    "Failed to initialize Kubernetes client",
                    error=str(e),
                )

    def _get_action(
        self,
        action_type: str,
        namespace: str = "default",
    ) -> BaseAction | None:
        """Get or create an action instance.

        Args:
            action_type: Type of action to get
            namespace: Target namespace

        Returns:
            Action instance or None if not found
        """
        action_class = get_action_class(action_type)
        if action_class is None:
            return None

        # Create a new instance with the correct namespace
        return action_class(
            k8s_client=self.k8s_client,
            namespace=namespace,
        )

    def _build_validation_chain(self) -> ValidationChain:
        """Build the validation chain for pre-execution checks."""
        return ValidationChain(
            [
                ValidateResourceExists(),
                ValidateNotInCooldown(self.cooldown_manager),
                ValidateNotCriticalWorkload(),
                ValidateDeploymentHealthy(min_ready_replicas=1),
                ValidateClusterCapacity(min_available_nodes=1),
            ]
        )

    def _build_validation_context(self, request: ExecutionRequest) -> ValidationContext:
        """Build validation context from execution request."""
        return ValidationContext(
            action_type=request.action_type,
            resource_type=request.resource_type,
            resource_name=request.resource_name,
            namespace=request.namespace,
            parameters=request.parameters,
            incident_id=request.incident_id,
            k8s_client=self.k8s_client,
            cooldown_manager=self.cooldown_manager,
            metadata={
                "approved": request.approved,
                "approved_by": request.approved_by,
                "requested_by": request.requested_by,
                **request.metadata,
            },
        )

    async def _validate_request(
        self,
        request: ExecutionRequest,
    ) -> tuple[bool, list[str]]:
        """Validate an execution request.

        Args:
            request: Execution request to validate

        Returns:
            Tuple of (validation_passed, validation_messages)
        """
        if not self.enable_validation:
            return True, ["Validation disabled"]

        context = self._build_validation_context(request)
        chain = self._build_validation_chain()

        all_passed, results = await chain.validate_all(context)

        messages = [r.message for r in results]

        if not all_passed:
            failed = [r for r in results if not r.valid]
            self.logger.warning(
                "Validation failed",
                action_type=request.action_type,
                resource=f"{request.namespace}/{request.resource_name}",
                failures=[f.message for f in failed],
            )

        return all_passed, messages

    async def execute(self, request: ExecutionRequest) -> ExecutionResult:
        """Execute a remediation action.

        Args:
            request: Execution request

        Returns:
            ExecutionResult with details of the execution
        """
        self.logger.info(
            "Executing remediation action",
            action_type=request.action_type,
            resource_type=request.resource_type,
            resource_name=request.resource_name,
            namespace=request.namespace,
            incident_id=request.incident_id,
        )

        # Check execution mode and approval
        if self.execution_mode == ExecutionMode.MANUAL and not request.approved:
            return ExecutionResult(
                request=request,
                action_result=None,
                validation_passed=False,
                validation_messages=[
                    "Manual mode requires explicit approval for all actions"
                ],
            )

        # Validate the request
        validation_passed, validation_messages = await self._validate_request(request)

        if not validation_passed:
            return ExecutionResult(
                request=request,
                action_result=None,
                validation_passed=False,
                validation_messages=validation_messages,
            )

        # Acquire semaphore for concurrent execution limiting
        async with self._semaphore:
            # Get the action
            action = self._get_action(
                request.action_type,
                request.namespace or "default",
            )

            if action is None:
                return ExecutionResult(
                    request=request,
                    action_result=None,
                    validation_passed=True,
                    validation_messages=validation_messages + [
                        f"Unknown action type: {request.action_type}"
                    ],
                )

            # Execute the action
            try:
                action_result = await self._execute_action(action, request)
            except Exception as e:
                self.logger.error(
                    "Action execution failed",
                    action_type=request.action_type,
                    error=str(e),
                )
                action_result = ActionResult(
                    action_type=request.action_type,
                    status=ActionStatus.FAILED,
                    message=f"Execution failed: {e}",
                    started_at=datetime.now(timezone.utc),
                    error=str(e),
                )

            # Start cooldown if action succeeded
            cooldown_started = False
            cooldown_expires_at = None

            if action_result.success:
                resource_id = (
                    f"{request.namespace}/{request.resource_name}"
                    if request.namespace
                    else request.resource_name
                )
                cooldown_expires_at = await self.cooldown_manager.start_cooldown(
                    resource_id=resource_id,
                    action_type=request.action_type,
                    incident_id=request.incident_id,
                )
                cooldown_started = True

            result = ExecutionResult(
                request=request,
                action_result=action_result,
                validation_passed=True,
                validation_messages=validation_messages,
                cooldown_started=cooldown_started,
                cooldown_expires_at=cooldown_expires_at,
                executed_at=datetime.now(timezone.utc),
            )

            # Store in history
            self._execution_history.append(result)

            return result

    async def _execute_action(
        self,
        action: BaseAction,
        request: ExecutionRequest,
    ) -> ActionResult:
        """Execute a specific action.

        Args:
            action: Action instance to execute
            request: Execution request

        Returns:
            ActionResult from the action
        """
        # Build action parameters based on action type
        params = {**request.parameters}

        if request.action_type == "restart_pod":
            params["pod_name"] = request.resource_name
        elif request.action_type == "restart_deployment":
            params["deployment_name"] = request.resource_name
        elif request.action_type == "scale_deployment":
            params["deployment_name"] = request.resource_name
        elif request.action_type == "rollback_deployment":
            params["deployment_name"] = request.resource_name
        elif request.action_type == "cordon_node":
            params["node_name"] = request.resource_name

        return await action.execute(**params)

    async def execute_batch(
        self,
        requests: list[ExecutionRequest],
        stop_on_failure: bool = True,
    ) -> list[ExecutionResult]:
        """Execute multiple remediation actions.

        Args:
            requests: List of execution requests
            stop_on_failure: Stop executing if any action fails

        Returns:
            List of execution results
        """
        results: list[ExecutionResult] = []

        for request in requests:
            result = await self.execute(request)
            results.append(result)

            if stop_on_failure and not result.success:
                self.logger.warning(
                    "Stopping batch execution due to failure",
                    failed_action=request.action_type,
                    remaining=len(requests) - len(results),
                )
                break

        return results

    async def rollback(self, request: ExecutionRequest) -> ExecutionResult:
        """Rollback a previously executed action.

        Args:
            request: Original execution request

        Returns:
            ExecutionResult for the rollback
        """
        action = self._get_action(
            request.action_type,
            request.namespace or "default",
        )

        if action is None:
            return ExecutionResult(
                request=request,
                action_result=None,
                validation_passed=False,
                validation_messages=[f"Unknown action type: {request.action_type}"],
            )

        # Build rollback parameters
        params = {**request.parameters}
        if request.action_type in ["restart_deployment", "scale_deployment"]:
            params["deployment_name"] = request.resource_name
        elif request.action_type == "cordon_node":
            params["node_name"] = request.resource_name

        try:
            action_result = await action.rollback(**params)
        except Exception as e:
            action_result = ActionResult(
                action_type=f"rollback_{request.action_type}",
                status=ActionStatus.FAILED,
                message=f"Rollback failed: {e}",
                started_at=datetime.now(timezone.utc),
                error=str(e),
            )

        return ExecutionResult(
            request=request,
            action_result=action_result,
            validation_passed=True,
            validation_messages=["Rollback execution"],
            executed_at=datetime.now(timezone.utc),
        )

    def get_supported_actions(self) -> list[str]:
        """Get list of supported action types."""
        return list(ACTION_REGISTRY.keys())

    def get_execution_history(
        self,
        incident_id: str | None = None,
        action_type: str | None = None,
        limit: int = 100,
    ) -> list[ExecutionResult]:
        """Get execution history with optional filtering.

        Args:
            incident_id: Filter by incident ID
            action_type: Filter by action type
            limit: Maximum results to return

        Returns:
            List of execution results
        """
        results = self._execution_history

        if incident_id:
            results = [r for r in results if r.request.incident_id == incident_id]

        if action_type:
            results = [r for r in results if r.request.action_type == action_type]

        return list(reversed(results[-limit:]))

    async def can_execute_action(
        self,
        action_type: str,
        resource_type: str,
        resource_name: str,
        namespace: str | None = None,
    ) -> tuple[bool, str]:
        """Check if an action can be executed without actually executing it.

        Args:
            action_type: Type of action
            resource_type: Type of resource
            resource_name: Name of resource
            namespace: Resource namespace

        Returns:
            Tuple of (can_execute, reason)
        """
        request = ExecutionRequest(
            action_type=action_type,
            resource_type=resource_type,
            resource_name=resource_name,
            namespace=namespace,
        )

        validation_passed, messages = await self._validate_request(request)

        if validation_passed:
            return True, "Action can be executed"
        else:
            failed_messages = [m for m in messages if "failed" in m.lower() or "not" in m.lower()]
            return False, "; ".join(failed_messages) or "Validation failed"


# Convenience functions for common actions
async def restart_pod(
    executor: RemediationExecutor,
    pod_name: str,
    namespace: str = "default",
    incident_id: str | None = None,
) -> ExecutionResult:
    """Convenience function to restart a pod.

    Args:
        executor: RemediationExecutor instance
        pod_name: Name of the pod
        namespace: Pod namespace
        incident_id: Associated incident ID

    Returns:
        ExecutionResult
    """
    return await executor.execute(
        ExecutionRequest(
            action_type="restart_pod",
            resource_type="pod",
            resource_name=pod_name,
            namespace=namespace,
            incident_id=incident_id,
        )
    )


async def restart_deployment(
    executor: RemediationExecutor,
    deployment_name: str,
    namespace: str = "default",
    incident_id: str | None = None,
) -> ExecutionResult:
    """Convenience function to restart a deployment.

    Args:
        executor: RemediationExecutor instance
        deployment_name: Name of the deployment
        namespace: Deployment namespace
        incident_id: Associated incident ID

    Returns:
        ExecutionResult
    """
    return await executor.execute(
        ExecutionRequest(
            action_type="restart_deployment",
            resource_type="deployment",
            resource_name=deployment_name,
            namespace=namespace,
            incident_id=incident_id,
        )
    )


async def scale_deployment(
    executor: RemediationExecutor,
    deployment_name: str,
    replicas: int,
    namespace: str = "default",
    incident_id: str | None = None,
) -> ExecutionResult:
    """Convenience function to scale a deployment.

    Args:
        executor: RemediationExecutor instance
        deployment_name: Name of the deployment
        replicas: Target replica count
        namespace: Deployment namespace
        incident_id: Associated incident ID

    Returns:
        ExecutionResult
    """
    return await executor.execute(
        ExecutionRequest(
            action_type="scale_deployment",
            resource_type="deployment",
            resource_name=deployment_name,
            namespace=namespace,
            parameters={"replicas": replicas},
            incident_id=incident_id,
        )
    )


async def rollback_deployment(
    executor: RemediationExecutor,
    deployment_name: str,
    namespace: str = "default",
    revision: int | None = None,
    incident_id: str | None = None,
) -> ExecutionResult:
    """Convenience function to rollback a deployment.

    Args:
        executor: RemediationExecutor instance
        deployment_name: Name of the deployment
        namespace: Deployment namespace
        revision: Target revision (None = previous)
        incident_id: Associated incident ID

    Returns:
        ExecutionResult
    """
    return await executor.execute(
        ExecutionRequest(
            action_type="rollback_deployment",
            resource_type="deployment",
            resource_name=deployment_name,
            namespace=namespace,
            parameters={"revision": revision} if revision else {},
            incident_id=incident_id,
        )
    )


async def cordon_node(
    executor: RemediationExecutor,
    node_name: str,
    incident_id: str | None = None,
) -> ExecutionResult:
    """Convenience function to cordon a node.

    Args:
        executor: RemediationExecutor instance
        node_name: Name of the node
        incident_id: Associated incident ID

    Returns:
        ExecutionResult
    """
    return await executor.execute(
        ExecutionRequest(
            action_type="cordon_node",
            resource_type="node",
            resource_name=node_name,
            incident_id=incident_id,
        )
    )
