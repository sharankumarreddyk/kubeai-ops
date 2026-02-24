"""Pre-execution validators for remediation actions."""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from kubernetes_asyncio import client as k8s_client

    from .cooldown import CooldownManager

logger = structlog.get_logger(__name__)


@dataclass
class ValidationResult:
    """Result of a validation check."""

    valid: bool
    message: str
    validator_name: str
    details: dict[str, Any] = field(default_factory=dict)

    def __bool__(self) -> bool:
        """Allow using result directly in boolean context."""
        return self.valid


@dataclass
class ValidationContext:
    """Context passed to validators."""

    action_type: str
    resource_type: str
    resource_name: str
    namespace: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    incident_id: str | None = None
    k8s_client: Any = None  # Kubernetes client
    cooldown_manager: Any = None  # CooldownManager instance
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def resource_id(self) -> str:
        """Get unique resource identifier."""
        if self.namespace:
            return f"{self.namespace}/{self.resource_name}"
        return self.resource_name


class BaseValidator(ABC):
    """Abstract base class for validators."""

    def __init__(self, name: str | None = None) -> None:
        """Initialize validator.

        Args:
            name: Optional validator name
        """
        self.name = name or self.__class__.__name__
        self.logger = logger.bind(validator=self.name)

    @abstractmethod
    async def validate(self, context: ValidationContext) -> ValidationResult:
        """Validate the action.

        Args:
            context: Validation context with action details

        Returns:
            ValidationResult indicating if validation passed
        """
        pass


class ValidateResourceExists(BaseValidator):
    """Validate that the target resource exists in Kubernetes."""

    async def validate(self, context: ValidationContext) -> ValidationResult:
        """Check if the Kubernetes resource exists."""
        if context.k8s_client is None:
            return ValidationResult(
                valid=False,
                message="Kubernetes client not available",
                validator_name=self.name,
            )

        try:
            if context.resource_type == "pod":
                await self._check_pod_exists(context)
            elif context.resource_type == "deployment":
                await self._check_deployment_exists(context)
            elif context.resource_type == "node":
                await self._check_node_exists(context)
            else:
                return ValidationResult(
                    valid=False,
                    message=f"Unknown resource type: {context.resource_type}",
                    validator_name=self.name,
                )

            return ValidationResult(
                valid=True,
                message=f"Resource {context.resource_id} exists",
                validator_name=self.name,
            )

        except Exception as e:
            error_msg = str(e)
            if "404" in error_msg or "not found" in error_msg.lower():
                return ValidationResult(
                    valid=False,
                    message=f"Resource {context.resource_id} not found",
                    validator_name=self.name,
                )
            return ValidationResult(
                valid=False,
                message=f"Error checking resource: {error_msg}",
                validator_name=self.name,
            )

    async def _check_pod_exists(self, context: ValidationContext) -> None:
        """Check if pod exists."""
        core_v1 = context.k8s_client.CoreV1Api()
        await core_v1.read_namespaced_pod(
            name=context.resource_name,
            namespace=context.namespace or "default",
        )

    async def _check_deployment_exists(self, context: ValidationContext) -> None:
        """Check if deployment exists."""
        apps_v1 = context.k8s_client.AppsV1Api()
        await apps_v1.read_namespaced_deployment(
            name=context.resource_name,
            namespace=context.namespace or "default",
        )

    async def _check_node_exists(self, context: ValidationContext) -> None:
        """Check if node exists."""
        core_v1 = context.k8s_client.CoreV1Api()
        await core_v1.read_node(name=context.resource_name)


class ValidateNotInCooldown(BaseValidator):
    """Validate that the action is not in cooldown for the resource."""

    def __init__(
        self,
        cooldown_manager: "CooldownManager | None" = None,
        name: str | None = None,
    ) -> None:
        """Initialize validator.

        Args:
            cooldown_manager: CooldownManager instance
            name: Optional validator name
        """
        super().__init__(name)
        self._cooldown_manager = cooldown_manager

    async def validate(self, context: ValidationContext) -> ValidationResult:
        """Check if action is in cooldown."""
        cooldown_mgr = self._cooldown_manager or context.cooldown_manager

        if cooldown_mgr is None:
            # No cooldown manager, assume allowed
            return ValidationResult(
                valid=True,
                message="No cooldown manager configured",
                validator_name=self.name,
            )

        can_execute, reason = await cooldown_mgr.can_execute(
            resource_id=context.resource_id,
            action_type=context.action_type,
        )

        return ValidationResult(
            valid=can_execute,
            message=reason,
            validator_name=self.name,
        )


class ValidateDeploymentHealthy(BaseValidator):
    """Validate that deployment is in a healthy state before action."""

    def __init__(
        self,
        min_ready_replicas: int = 1,
        name: str | None = None,
    ) -> None:
        """Initialize validator.

        Args:
            min_ready_replicas: Minimum ready replicas required
            name: Optional validator name
        """
        super().__init__(name)
        self.min_ready_replicas = min_ready_replicas

    async def validate(self, context: ValidationContext) -> ValidationResult:
        """Check if deployment is healthy."""
        if context.resource_type != "deployment":
            return ValidationResult(
                valid=True,
                message="Not a deployment, skipping health check",
                validator_name=self.name,
            )

        if context.k8s_client is None:
            return ValidationResult(
                valid=False,
                message="Kubernetes client not available",
                validator_name=self.name,
            )

        try:
            apps_v1 = context.k8s_client.AppsV1Api()
            deployment = await apps_v1.read_namespaced_deployment(
                name=context.resource_name,
                namespace=context.namespace or "default",
            )

            status = deployment.status
            ready_replicas = status.ready_replicas or 0
            desired_replicas = deployment.spec.replicas or 1

            details = {
                "ready_replicas": ready_replicas,
                "desired_replicas": desired_replicas,
                "available_replicas": status.available_replicas or 0,
                "updated_replicas": status.updated_replicas or 0,
            }

            # Check if deployment is progressing
            conditions = status.conditions or []
            for condition in conditions:
                if condition.type == "Progressing" and condition.status != "True":
                    return ValidationResult(
                        valid=False,
                        message=f"Deployment is not progressing: {condition.message}",
                        validator_name=self.name,
                        details=details,
                    )

            if ready_replicas < self.min_ready_replicas:
                return ValidationResult(
                    valid=False,
                    message=(
                        f"Deployment has only {ready_replicas} ready replicas, "
                        f"minimum required: {self.min_ready_replicas}"
                    ),
                    validator_name=self.name,
                    details=details,
                )

            return ValidationResult(
                valid=True,
                message=f"Deployment healthy with {ready_replicas}/{desired_replicas} replicas",
                validator_name=self.name,
                details=details,
            )

        except Exception as e:
            return ValidationResult(
                valid=False,
                message=f"Error checking deployment health: {e}",
                validator_name=self.name,
            )


class ValidateClusterCapacity(BaseValidator):
    """Validate that cluster has sufficient capacity for the action."""

    def __init__(
        self,
        min_available_nodes: int = 1,
        max_cpu_utilization: float = 0.9,
        max_memory_utilization: float = 0.9,
        name: str | None = None,
    ) -> None:
        """Initialize validator.

        Args:
            min_available_nodes: Minimum available nodes required
            max_cpu_utilization: Maximum allowed cluster CPU utilization (0-1)
            max_memory_utilization: Maximum allowed cluster memory utilization (0-1)
            name: Optional validator name
        """
        super().__init__(name)
        self.min_available_nodes = min_available_nodes
        self.max_cpu_utilization = max_cpu_utilization
        self.max_memory_utilization = max_memory_utilization

    async def validate(self, context: ValidationContext) -> ValidationResult:
        """Check if cluster has sufficient capacity."""
        if context.k8s_client is None:
            return ValidationResult(
                valid=False,
                message="Kubernetes client not available",
                validator_name=self.name,
            )

        try:
            core_v1 = context.k8s_client.CoreV1Api()
            nodes = await core_v1.list_node()

            ready_nodes = 0
            schedulable_nodes = 0

            for node in nodes.items:
                # Check if node is ready
                is_ready = False
                for condition in node.status.conditions or []:
                    if condition.type == "Ready" and condition.status == "True":
                        is_ready = True
                        ready_nodes += 1
                        break

                # Check if node is schedulable
                if is_ready and not node.spec.unschedulable:
                    schedulable_nodes += 1

            details = {
                "total_nodes": len(nodes.items),
                "ready_nodes": ready_nodes,
                "schedulable_nodes": schedulable_nodes,
            }

            if schedulable_nodes < self.min_available_nodes:
                return ValidationResult(
                    valid=False,
                    message=(
                        f"Only {schedulable_nodes} schedulable nodes available, "
                        f"minimum required: {self.min_available_nodes}"
                    ),
                    validator_name=self.name,
                    details=details,
                )

            return ValidationResult(
                valid=True,
                message=f"Cluster has {schedulable_nodes} schedulable nodes",
                validator_name=self.name,
                details=details,
            )

        except Exception as e:
            return ValidationResult(
                valid=False,
                message=f"Error checking cluster capacity: {e}",
                validator_name=self.name,
            )


class ValidateNotCriticalWorkload(BaseValidator):
    """Validate that the resource is not marked as critical/protected."""

    def __init__(
        self,
        critical_namespaces: list[str] | None = None,
        critical_labels: dict[str, str] | None = None,
        name: str | None = None,
    ) -> None:
        """Initialize validator.

        Args:
            critical_namespaces: List of namespaces to protect
            critical_labels: Labels that mark critical workloads
            name: Optional validator name
        """
        super().__init__(name)
        self.critical_namespaces = critical_namespaces or [
            "kube-system",
            "kube-public",
            "kube-node-lease",
            "istio-system",
            "cert-manager",
        ]
        self.critical_labels = critical_labels or {
            "app.kubernetes.io/part-of": "infrastructure",
            "criticality": "high",
            "protected": "true",
        }

    async def validate(self, context: ValidationContext) -> ValidationResult:
        """Check if resource is critical."""
        # Check critical namespace
        if context.namespace in self.critical_namespaces:
            return ValidationResult(
                valid=False,
                message=(
                    f"Resource is in critical namespace '{context.namespace}'. "
                    "Manual intervention required."
                ),
                validator_name=self.name,
                details={"namespace": context.namespace},
            )

        # Check critical labels if we can access the resource
        if context.k8s_client is not None:
            try:
                labels = await self._get_resource_labels(context)
                for label_key, label_value in self.critical_labels.items():
                    if labels.get(label_key) == label_value:
                        return ValidationResult(
                            valid=False,
                            message=(
                                f"Resource has critical label {label_key}={label_value}. "
                                "Manual intervention required."
                            ),
                            validator_name=self.name,
                            details={"labels": labels},
                        )
            except Exception as e:
                self.logger.warning(
                    "Could not check resource labels",
                    error=str(e),
                    resource_id=context.resource_id,
                )

        return ValidationResult(
            valid=True,
            message="Resource is not marked as critical",
            validator_name=self.name,
        )

    async def _get_resource_labels(self, context: ValidationContext) -> dict[str, str]:
        """Get labels for a resource."""
        namespace = context.namespace or "default"

        if context.resource_type == "pod":
            core_v1 = context.k8s_client.CoreV1Api()
            resource = await core_v1.read_namespaced_pod(
                name=context.resource_name,
                namespace=namespace,
            )
        elif context.resource_type == "deployment":
            apps_v1 = context.k8s_client.AppsV1Api()
            resource = await apps_v1.read_namespaced_deployment(
                name=context.resource_name,
                namespace=namespace,
            )
        elif context.resource_type == "node":
            core_v1 = context.k8s_client.CoreV1Api()
            resource = await core_v1.read_node(name=context.resource_name)
        else:
            return {}

        return dict(resource.metadata.labels or {})


class ValidateApprovalRequired(BaseValidator):
    """Validate that dangerous actions have approval."""

    def __init__(
        self,
        dangerous_actions: list[str] | None = None,
        approval_store: Any = None,
        name: str | None = None,
    ) -> None:
        """Initialize validator.

        Args:
            dangerous_actions: Actions requiring approval
            approval_store: Store for checking approvals
            name: Optional validator name
        """
        super().__init__(name)
        self.dangerous_actions = dangerous_actions or [
            "drain_node",
            "rollback_deployment",
            "scale_deployment",  # If scaling to 0
        ]
        self.approval_store = approval_store

    async def validate(self, context: ValidationContext) -> ValidationResult:
        """Check if dangerous action has approval."""
        # Check if action requires approval
        requires_approval = context.action_type in self.dangerous_actions

        # Special case: scale to 0 always requires approval
        if context.action_type == "scale_deployment":
            target_replicas = context.parameters.get("replicas", 1)
            if target_replicas == 0:
                requires_approval = True

        if not requires_approval:
            return ValidationResult(
                valid=True,
                message="Action does not require approval",
                validator_name=self.name,
            )

        # Check for approval in metadata
        if context.metadata.get("approved"):
            return ValidationResult(
                valid=True,
                message="Action has been approved",
                validator_name=self.name,
                details={"approved_by": context.metadata.get("approved_by")},
            )

        # Check approval store if available
        if self.approval_store is not None:
            try:
                approval = await self.approval_store.get_approval(
                    incident_id=context.incident_id,
                    action_type=context.action_type,
                    resource_id=context.resource_id,
                )
                if approval:
                    return ValidationResult(
                        valid=True,
                        message="Action approved via approval store",
                        validator_name=self.name,
                        details=approval,
                    )
            except Exception as e:
                self.logger.warning(
                    "Error checking approval store",
                    error=str(e),
                )

        return ValidationResult(
            valid=False,
            message=(
                f"Action '{context.action_type}' requires manual approval. "
                "Please approve via Slack or the incident dashboard."
            ),
            validator_name=self.name,
            details={"requires_approval": True},
        )


class ValidationChain:
    """Chain multiple validators together."""

    def __init__(self, validators: list[BaseValidator] | None = None) -> None:
        """Initialize validation chain.

        Args:
            validators: List of validators to run
        """
        self.validators = validators or []
        self.logger = logger.bind(component="validation_chain")

    def add(self, validator: BaseValidator) -> "ValidationChain":
        """Add a validator to the chain.

        Args:
            validator: Validator to add

        Returns:
            Self for chaining
        """
        self.validators.append(validator)
        return self

    async def validate(
        self,
        context: ValidationContext,
        fail_fast: bool = True,
    ) -> list[ValidationResult]:
        """Run all validators.

        Args:
            context: Validation context
            fail_fast: Stop on first failure

        Returns:
            List of validation results
        """
        results: list[ValidationResult] = []

        for validator in self.validators:
            try:
                result = await validator.validate(context)
                results.append(result)

                self.logger.debug(
                    "Validation result",
                    validator=validator.name,
                    valid=result.valid,
                    message=result.message,
                )

                if not result.valid and fail_fast:
                    break

            except Exception as e:
                self.logger.error(
                    "Validator error",
                    validator=validator.name,
                    error=str(e),
                )
                results.append(
                    ValidationResult(
                        valid=False,
                        message=f"Validator error: {e}",
                        validator_name=validator.name,
                    )
                )
                if fail_fast:
                    break

        return results

    async def validate_all(
        self,
        context: ValidationContext,
    ) -> tuple[bool, list[ValidationResult]]:
        """Run all validators and return overall result.

        Args:
            context: Validation context

        Returns:
            Tuple of (all_passed, results)
        """
        results = await self.validate(context, fail_fast=False)
        all_passed = all(r.valid for r in results)
        return all_passed, results

    @classmethod
    def default_chain(
        cls,
        cooldown_manager: "CooldownManager | None" = None,
    ) -> "ValidationChain":
        """Create a default validation chain.

        Args:
            cooldown_manager: CooldownManager instance

        Returns:
            ValidationChain with default validators
        """
        return cls(
            [
                ValidateResourceExists(),
                ValidateNotInCooldown(cooldown_manager),
                ValidateNotCriticalWorkload(),
                ValidateDeploymentHealthy(),
                ValidateApprovalRequired(),
            ]
        )
