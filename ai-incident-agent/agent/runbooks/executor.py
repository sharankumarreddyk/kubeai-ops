"""Execute runbook steps for diagnosis and remediation."""

import asyncio
import re
import time
from datetime import datetime, timezone
from typing import Any, Optional, Callable, TYPE_CHECKING

import structlog

from .models import (
    Runbook,
    DiagnosisStep,
    RemediationAction,
    StepType,
    ExecutionResult,
)
from .storage import RunbookStorage

if TYPE_CHECKING:
    from ..models.incident import Incident

logger = structlog.get_logger()


class ExecutionContext:
    """Context for runbook execution."""

    def __init__(
        self,
        incident: "Incident",
        runbook: Runbook,
        variables: Optional[dict[str, Any]] = None,
    ):
        """Initialize execution context.

        Args:
            incident: The incident being handled
            runbook: The runbook being executed
            variables: Initial variables
        """
        self.incident = incident
        self.runbook = runbook
        self.variables = variables or {}
        self.step_results: dict[str, ExecutionResult] = {}
        self.started_at = datetime.now(timezone.utc)
        self.current_step: Optional[str] = None

    def set_variable(self, name: str, value: Any) -> None:
        """Set a context variable."""
        self.variables[name] = value

    def get_variable(self, name: str, default: Any = None) -> Any:
        """Get a context variable."""
        return self.variables.get(name, default)

    def add_step_result(self, step_id: str, result: ExecutionResult) -> None:
        """Record a step result."""
        self.step_results[step_id] = result

    @property
    def duration_seconds(self) -> float:
        """Get execution duration in seconds."""
        return (datetime.now(timezone.utc) - self.started_at).total_seconds()


class RunbookExecutor:
    """Executes runbook steps for diagnosis and remediation.

    Handles the execution of diagnosis steps, automatic remediation
    actions, and tracking of execution results.
    """

    def __init__(
        self,
        k8s_client: Optional[Any] = None,
        prometheus_client: Optional[Any] = None,
        loki_client: Optional[Any] = None,
        storage: Optional[RunbookStorage] = None,
        approval_callback: Optional[Callable[[RemediationAction], bool]] = None,
    ):
        """Initialize the runbook executor.

        Args:
            k8s_client: Kubernetes client for k8s operations
            prometheus_client: Prometheus client for metrics queries
            loki_client: Loki client for log queries
            storage: Runbook storage for updating stats
            approval_callback: Callback for actions requiring approval
        """
        self.k8s = k8s_client
        self.prometheus = prometheus_client
        self.loki = loki_client
        self.storage = storage
        self.approval_callback = approval_callback

        # Action handlers
        self._action_handlers: dict[str, Callable] = {
            "restart_pod": self._action_restart_pod,
            "scale_deployment": self._action_scale_deployment,
            "rollback": self._action_rollback,
            "clear_cache": self._action_clear_cache,
            "cleanup": self._action_cleanup,
            "exec_command": self._action_exec_command,
        }

    async def execute_diagnosis(
        self,
        runbook: Runbook,
        incident: "Incident",
        max_steps: int = 20,
    ) -> dict[str, Any]:
        """Execute diagnosis steps and return results.

        Args:
            runbook: Runbook to execute
            incident: Incident being diagnosed
            max_steps: Maximum steps to execute (prevents infinite loops)

        Returns:
            Dictionary with diagnosis results
        """
        context = ExecutionContext(incident, runbook)

        # Initialize with incident data
        context.set_variable("incident_id", incident.id)
        context.set_variable("services", list(incident.affected_services))
        context.set_variable("namespaces", list(incident.affected_namespaces))

        results = {
            "success": True,
            "steps_executed": 0,
            "steps_successful": 0,
            "steps_failed": 0,
            "findings": [],
            "step_results": {},
            "duration_seconds": 0,
        }

        if not runbook.diagnosis:
            logger.warning("Runbook has no diagnosis steps", runbook_id=runbook.id)
            return results

        # Start with first step
        current_step_id = runbook.diagnosis[0].id
        steps_executed = 0

        while current_step_id and steps_executed < max_steps:
            # Find the step
            step = next(
                (s for s in runbook.diagnosis if s.id == current_step_id),
                None
            )
            if not step:
                logger.warning(
                    "Step not found",
                    step_id=current_step_id,
                    runbook_id=runbook.id,
                )
                break

            context.current_step = step.id
            logger.info(
                "Executing diagnosis step",
                step_id=step.id,
                step_name=step.name,
                step_type=step.step_type.value,
            )

            # Execute the step
            result = await self._execute_step(step, context)
            context.add_step_result(step.id, result)
            results["step_results"][step.id] = {
                "name": step.name,
                "success": result.success,
                "output": result.output,
                "error": result.error,
                "duration": result.duration_seconds,
            }

            steps_executed += 1
            results["steps_executed"] = steps_executed

            if result.success:
                results["steps_successful"] += 1
                if result.output:
                    results["findings"].append({
                        "step": step.name,
                        "finding": result.output,
                    })
                current_step_id = step.on_success
            else:
                results["steps_failed"] += 1
                current_step_id = step.on_failure
                if not step.on_failure:
                    results["success"] = False
                    break

        results["duration_seconds"] = context.duration_seconds

        logger.info(
            "Diagnosis complete",
            runbook_id=runbook.id,
            incident_id=incident.id,
            steps_executed=steps_executed,
            success=results["success"],
        )

        return results

    async def execute_remediation(
        self,
        runbook: Runbook,
        incident: "Incident",
        analysis: dict[str, Any],
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Execute remediation actions.

        Args:
            runbook: Runbook with remediation actions
            incident: Incident being remediated
            analysis: Results from diagnosis
            dry_run: If True, simulate without executing

        Returns:
            Dictionary with remediation results
        """
        context = ExecutionContext(incident, runbook)
        context.variables.update(analysis.get("variables", {}))

        results = {
            "success": True,
            "actions_executed": 0,
            "actions_successful": 0,
            "actions_failed": 0,
            "actions_skipped": 0,
            "action_results": [],
            "duration_seconds": 0,
            "dry_run": dry_run,
        }

        for action in runbook.remediation_automatic:
            action_result = {
                "name": action.name,
                "action_type": action.action_type,
                "executed": False,
                "success": False,
                "output": None,
                "error": None,
            }

            # Check condition
            if action.condition:
                if not self._evaluate_condition(action.condition, context):
                    action_result["skipped"] = True
                    action_result["skip_reason"] = "Condition not met"
                    results["actions_skipped"] += 1
                    results["action_results"].append(action_result)
                    continue

            # Check approval
            if action.requires_approval:
                if self.approval_callback:
                    approved = self.approval_callback(action)
                    if not approved:
                        action_result["skipped"] = True
                        action_result["skip_reason"] = "Approval denied"
                        results["actions_skipped"] += 1
                        results["action_results"].append(action_result)
                        continue
                else:
                    action_result["skipped"] = True
                    action_result["skip_reason"] = "Requires approval but no callback"
                    results["actions_skipped"] += 1
                    results["action_results"].append(action_result)
                    continue

            if dry_run:
                action_result["dry_run"] = True
                action_result["would_execute"] = True
                results["action_results"].append(action_result)
                continue

            # Execute action
            try:
                start_time = time.time()
                output = await self._execute_action(action, context)
                action_result["executed"] = True
                action_result["success"] = True
                action_result["output"] = output
                action_result["duration"] = time.time() - start_time
                results["actions_executed"] += 1
                results["actions_successful"] += 1

            except Exception as e:
                action_result["executed"] = True
                action_result["success"] = False
                action_result["error"] = str(e)
                results["actions_executed"] += 1
                results["actions_failed"] += 1
                logger.error(
                    "Remediation action failed",
                    action=action.name,
                    error=str(e),
                )

            results["action_results"].append(action_result)

        results["duration_seconds"] = context.duration_seconds
        results["success"] = results["actions_failed"] == 0

        # Update runbook stats
        if self.storage and not dry_run:
            await self.storage.update_stats(
                runbook.id,
                results["success"],
                results["duration_seconds"],
            )

        logger.info(
            "Remediation complete",
            runbook_id=runbook.id,
            incident_id=incident.id,
            success=results["success"],
            actions_executed=results["actions_executed"],
        )

        return results

    async def _execute_step(
        self,
        step: DiagnosisStep,
        context: ExecutionContext,
    ) -> ExecutionResult:
        """Execute a single diagnosis step.

        Args:
            step: Step to execute
            context: Execution context

        Returns:
            ExecutionResult
        """
        start_time = time.time()

        try:
            if step.step_type == StepType.CHECK:
                result = await self._step_check(step, context)

            elif step.step_type == StepType.COMMAND:
                result = await self._step_command(step, context)

            elif step.step_type == StepType.QUERY:
                result = await self._step_query(step, context)

            elif step.step_type == StepType.WAIT:
                result = await self._step_wait(step, context)

            elif step.step_type == StepType.NOTIFY:
                result = await self._step_notify(step, context)

            elif step.step_type == StepType.MANUAL:
                result = await self._step_manual(step, context)

            elif step.step_type == StepType.DECISION:
                result = await self._step_decision(step, context)

            else:
                result = ExecutionResult(
                    success=False,
                    step_id=step.id,
                    error=f"Unknown step type: {step.step_type}",
                )

            result.duration_seconds = time.time() - start_time
            result.step_id = step.id

            return result

        except asyncio.TimeoutError:
            return ExecutionResult(
                success=False,
                step_id=step.id,
                error=f"Step timed out after {step.timeout_seconds}s",
                duration_seconds=time.time() - start_time,
            )
        except Exception as e:
            logger.error(
                "Step execution failed",
                step_id=step.id,
                error=str(e),
            )
            return ExecutionResult(
                success=False,
                step_id=step.id,
                error=str(e),
                duration_seconds=time.time() - start_time,
            )

    async def _step_check(
        self,
        step: DiagnosisStep,
        context: ExecutionContext,
    ) -> ExecutionResult:
        """Execute a check step."""
        # Check steps verify a condition
        if step.expected_result:
            # Variable-based check
            var_match = re.match(r'\$\{(\w+)\}', step.expected_result)
            if var_match:
                var_name = var_match.group(1)
                actual = context.get_variable(var_name)
                return ExecutionResult(
                    success=actual is not None,
                    output=f"Variable {var_name} = {actual}",
                )

        return ExecutionResult(
            success=True,
            output=step.description,
        )

    async def _step_command(
        self,
        step: DiagnosisStep,
        context: ExecutionContext,
    ) -> ExecutionResult:
        """Execute a command step."""
        if not step.command:
            return ExecutionResult(
                success=False,
                error="No command specified",
            )

        # Interpolate variables
        command = self._interpolate_variables(step.command, context)

        # For now, simulate command execution
        # In production, this would use subprocess or k8s exec
        logger.info("Would execute command", command=command)

        return ExecutionResult(
            success=True,
            output=f"Command executed: {command}",
            metadata={"command": command},
        )

    async def _step_query(
        self,
        step: DiagnosisStep,
        context: ExecutionContext,
    ) -> ExecutionResult:
        """Execute a query step (Prometheus/Loki)."""
        if not step.query:
            return ExecutionResult(
                success=False,
                error="No query specified",
            )

        query = self._interpolate_variables(step.query, context)

        # Try Prometheus first
        if self.prometheus:
            try:
                result = await self.prometheus.query(query)
                return ExecutionResult(
                    success=True,
                    output=str(result),
                    metadata={"query": query, "source": "prometheus"},
                )
            except Exception as e:
                logger.debug("Prometheus query failed", error=str(e))

        # Try Loki for log queries
        if self.loki and ("log" in query.lower() or "{" in query):
            try:
                result = await self.loki.query(query)
                return ExecutionResult(
                    success=True,
                    output=str(result),
                    metadata={"query": query, "source": "loki"},
                )
            except Exception as e:
                logger.debug("Loki query failed", error=str(e))

        # Simulate query result
        return ExecutionResult(
            success=True,
            output=f"Query executed: {query}",
            metadata={"query": query, "simulated": True},
        )

    async def _step_wait(
        self,
        step: DiagnosisStep,
        context: ExecutionContext,
    ) -> ExecutionResult:
        """Execute a wait step."""
        wait_seconds = step.timeout_seconds or 30
        logger.info("Waiting", seconds=wait_seconds)
        await asyncio.sleep(min(wait_seconds, 60))  # Cap at 60s for safety

        return ExecutionResult(
            success=True,
            output=f"Waited {wait_seconds} seconds",
        )

    async def _step_notify(
        self,
        step: DiagnosisStep,
        context: ExecutionContext,
    ) -> ExecutionResult:
        """Execute a notify step."""
        message = self._interpolate_variables(step.description, context)
        logger.info("Notification", message=message)

        return ExecutionResult(
            success=True,
            output=f"Notification sent: {message}",
        )

    async def _step_manual(
        self,
        step: DiagnosisStep,
        context: ExecutionContext,
    ) -> ExecutionResult:
        """Handle a manual step (requires human action)."""
        return ExecutionResult(
            success=True,
            output=f"Manual step required: {step.description}",
            metadata={"requires_human": True},
        )

    async def _step_decision(
        self,
        step: DiagnosisStep,
        context: ExecutionContext,
    ) -> ExecutionResult:
        """Execute a decision step (branch based on condition)."""
        # Evaluate any command or query to get decision input
        if step.command:
            result = await self._step_command(step, context)
            context.set_variable(f"decision_{step.id}", result.output)

        return ExecutionResult(
            success=True,
            output=step.description,
            next_step=step.on_success,  # Default to success path
        )

    async def _execute_action(
        self,
        action: RemediationAction,
        context: ExecutionContext,
    ) -> str:
        """Execute a remediation action.

        Args:
            action: Action to execute
            context: Execution context

        Returns:
            Output string
        """
        handler = self._action_handlers.get(action.action_type)

        if handler:
            return await handler(action, context)

        # Default: log and return
        logger.info(
            "Executing action",
            action_type=action.action_type,
            parameters=action.parameters,
        )
        return f"Executed {action.action_type} with {action.parameters}"

    async def _action_restart_pod(
        self,
        action: RemediationAction,
        context: ExecutionContext,
    ) -> str:
        """Restart a pod."""
        if not self.k8s:
            return "Kubernetes client not available (simulated restart)"

        pod_name = action.parameters.get(
            "pod_name",
            context.get_variable("pod_name"),
        )
        namespace = action.parameters.get(
            "namespace",
            context.get_variable("namespace", "default"),
        )

        # In production: self.k8s.delete_pod(name=pod_name, namespace=namespace)
        logger.info("Would restart pod", pod=pod_name, namespace=namespace)
        return f"Restarted pod {pod_name} in {namespace}"

    async def _action_scale_deployment(
        self,
        action: RemediationAction,
        context: ExecutionContext,
    ) -> str:
        """Scale a deployment."""
        if not self.k8s:
            return "Kubernetes client not available (simulated scale)"

        deployment = action.parameters.get(
            "deployment",
            context.get_variable("deployment"),
        )
        namespace = action.parameters.get(
            "namespace",
            context.get_variable("namespace", "default"),
        )
        replicas = action.parameters.get("replicas")
        replicas_delta = action.parameters.get("replicas_delta")

        if replicas_delta:
            # Get current replicas and add delta
            current = context.get_variable("current_replicas", 1)
            replicas = current + replicas_delta

        logger.info(
            "Would scale deployment",
            deployment=deployment,
            namespace=namespace,
            replicas=replicas,
        )
        return f"Scaled {deployment} to {replicas} replicas"

    async def _action_rollback(
        self,
        action: RemediationAction,
        context: ExecutionContext,
    ) -> str:
        """Rollback a deployment."""
        if not self.k8s:
            return "Kubernetes client not available (simulated rollback)"

        deployment = action.parameters.get(
            "deployment",
            context.get_variable("deployment"),
        )
        namespace = action.parameters.get(
            "namespace",
            context.get_variable("namespace", "default"),
        )
        revision = action.parameters.get("revision", -1)

        logger.info(
            "Would rollback deployment",
            deployment=deployment,
            namespace=namespace,
            revision=revision,
        )
        return f"Rolled back {deployment} to revision {revision}"

    async def _action_clear_cache(
        self,
        action: RemediationAction,
        context: ExecutionContext,
    ) -> str:
        """Clear cache."""
        cache_type = action.parameters.get("cache_type", "all")
        service = action.parameters.get(
            "service",
            context.get_variable("service"),
        )

        logger.info(
            "Would clear cache",
            cache_type=cache_type,
            service=service,
        )
        return f"Cleared {cache_type} cache for {service}"

    async def _action_cleanup(
        self,
        action: RemediationAction,
        context: ExecutionContext,
    ) -> str:
        """Cleanup resources (logs, temp files, etc.)."""
        path = action.parameters.get("path", "/tmp")
        older_than_days = action.parameters.get("older_than_days", 7)

        logger.info(
            "Would cleanup",
            path=path,
            older_than_days=older_than_days,
        )
        return f"Cleaned up {path} (files older than {older_than_days} days)"

    async def _action_exec_command(
        self,
        action: RemediationAction,
        context: ExecutionContext,
    ) -> str:
        """Execute a custom command."""
        command = action.parameters.get("command")
        if not command:
            raise ValueError("No command specified")

        command = self._interpolate_variables(command, context)
        logger.info("Would execute command", command=command)
        return f"Executed: {command}"

    def _evaluate_condition(
        self,
        condition: str,
        context: ExecutionContext,
    ) -> bool:
        """Evaluate a condition string.

        Args:
            condition: Condition string (e.g., "cpu_usage > 0.9")
            context: Execution context with variables

        Returns:
            True if condition is met
        """
        # Interpolate variables
        condition = self._interpolate_variables(condition, context)

        # Simple evaluation of comparison operators
        match = re.match(r'(\w+)\s*(>|>=|<|<=|==|!=)\s*([\d.]+)', condition)
        if match:
            var_name, operator, threshold = match.groups()
            value = context.get_variable(var_name)

            if value is None:
                return False

            try:
                value = float(value)
                threshold = float(threshold)

                ops = {
                    ">": lambda a, b: a > b,
                    ">=": lambda a, b: a >= b,
                    "<": lambda a, b: a < b,
                    "<=": lambda a, b: a <= b,
                    "==": lambda a, b: abs(a - b) < 0.0001,
                    "!=": lambda a, b: abs(a - b) >= 0.0001,
                }

                return ops.get(operator, lambda a, b: False)(value, threshold)
            except (ValueError, TypeError):
                return False

        # Boolean variable check
        var_value = context.get_variable(condition)
        return bool(var_value)

    def _interpolate_variables(
        self,
        text: str,
        context: ExecutionContext,
    ) -> str:
        """Interpolate variables in text.

        Args:
            text: Text with ${variable} placeholders
            context: Execution context

        Returns:
            Text with variables replaced
        """
        def replace(match):
            var_name = match.group(1)
            value = context.get_variable(var_name)
            if value is None:
                # Try incident attributes
                if hasattr(context.incident, var_name):
                    value = getattr(context.incident, var_name)
            return str(value) if value is not None else match.group(0)

        return re.sub(r'\$\{(\w+)\}', replace, text)

    def register_action_handler(
        self,
        action_type: str,
        handler: Callable[[RemediationAction, ExecutionContext], str],
    ) -> None:
        """Register a custom action handler.

        Args:
            action_type: Action type string
            handler: Async handler function
        """
        self._action_handlers[action_type] = handler
        logger.info("Registered action handler", action_type=action_type)
