"""Interactive runbook execution engine."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Optional
import structlog
import asyncio
import uuid

from ..models import Runbook, DiagnosisStep, StepType

logger = structlog.get_logger()


class ExecutionStatus(str, Enum):
    """Status of a runbook execution or step."""
    PENDING = "pending"
    RUNNING = "running"
    WAITING_INPUT = "waiting_input"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


@dataclass
class StepResult:
    """Result of executing a step."""
    step_id: str
    status: ExecutionStatus
    output: Any = None
    error: Optional[str] = None
    duration_seconds: float = 0.0
    next_step: Optional[str] = None
    requires_approval: bool = False
    approval_reason: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "step_id": self.step_id,
            "status": self.status.value,
            "output": self.output,
            "error": self.error,
            "duration_seconds": self.duration_seconds,
            "next_step": self.next_step,
            "requires_approval": self.requires_approval,
            "approval_reason": self.approval_reason,
        }


@dataclass
class ExecutionState:
    """State of a runbook execution."""
    execution_id: str
    runbook_id: str
    incident_id: str
    status: ExecutionStatus
    current_step_id: Optional[str] = None
    step_results: dict[str, StepResult] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    approved_by: Optional[str] = None
    approval_history: list[dict[str, Any]] = field(default_factory=list)
    error_message: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "execution_id": self.execution_id,
            "runbook_id": self.runbook_id,
            "incident_id": self.incident_id,
            "status": self.status.value,
            "current_step_id": self.current_step_id,
            "step_results": {k: v.to_dict() for k, v in self.step_results.items()},
            "context": self.context,
            "started_at": self.started_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "approved_by": self.approved_by,
            "approval_history": self.approval_history,
            "error_message": self.error_message,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ExecutionState":
        """Create ExecutionState from dictionary."""
        step_results = {}
        for k, v in data.get("step_results", {}).items():
            step_results[k] = StepResult(
                step_id=v["step_id"],
                status=ExecutionStatus(v["status"]),
                output=v.get("output"),
                error=v.get("error"),
                duration_seconds=v.get("duration_seconds", 0.0),
                next_step=v.get("next_step"),
                requires_approval=v.get("requires_approval", False),
                approval_reason=v.get("approval_reason"),
            )

        return cls(
            execution_id=data["execution_id"],
            runbook_id=data["runbook_id"],
            incident_id=data["incident_id"],
            status=ExecutionStatus(data["status"]),
            current_step_id=data.get("current_step_id"),
            step_results=step_results,
            context=data.get("context", {}),
            started_at=datetime.fromisoformat(data["started_at"]),
            completed_at=datetime.fromisoformat(data["completed_at"]) if data.get("completed_at") else None,
            approved_by=data.get("approved_by"),
            approval_history=data.get("approval_history", []),
            error_message=data.get("error_message"),
        )

    def get_progress(self) -> dict:
        """Get execution progress summary."""
        completed = sum(1 for r in self.step_results.values() if r.status == ExecutionStatus.COMPLETED)
        failed = sum(1 for r in self.step_results.values() if r.status == ExecutionStatus.FAILED)
        total = len(self.step_results)

        return {
            "total_steps_executed": total,
            "completed": completed,
            "failed": failed,
            "current_step": self.current_step_id,
            "status": self.status.value,
        }


class InteractiveRunbookEngine:
    """Execute runbooks interactively with decision trees.

    This engine supports:
    - Step-by-step execution with branching logic
    - Human-in-the-loop approval for dangerous actions
    - State persistence for execution recovery
    - Context-aware variable interpolation
    - Multiple execution management
    """

    def __init__(
        self,
        prometheus_client: Any,
        loki_client: Any,
        k8s_client: Any,
        notification_callback: Optional[Callable] = None,
        state_manager: Optional["StateManager"] = None,
        execution_timeout: float = 3600,
        approval_timeout: float = 3600,
        auto_approve_safe: bool = True,
    ):
        """Initialize the interactive runbook engine.

        Args:
            prometheus_client: Client for Prometheus queries
            loki_client: Client for Loki log queries
            k8s_client: Client for Kubernetes operations
            notification_callback: Async callback for progress notifications
            state_manager: Optional state manager for persistence
            execution_timeout: Maximum execution time in seconds
            approval_timeout: Maximum time to wait for approval
            auto_approve_safe: Automatically approve safe actions
        """
        self.prometheus = prometheus_client
        self.loki = loki_client
        self.k8s = k8s_client
        self.notify = notification_callback
        self.state_manager = state_manager
        self.execution_timeout = execution_timeout
        self.approval_timeout = approval_timeout
        self.auto_approve_safe = auto_approve_safe

        # Active executions
        self._executions: dict[str, ExecutionState] = {}

        # Pending approvals - maps execution_id to Event
        self._pending_approvals: dict[str, asyncio.Event] = {}

        # Execution tasks for cancellation
        self._execution_tasks: dict[str, asyncio.Task] = {}

        # Safe actions that can be auto-approved
        self._safe_actions = {"check_health", "query_metrics", "query_logs", "notify"}

        # Dangerous actions requiring approval
        self._dangerous_actions = {"rollback", "delete_pod", "scale_down", "restart_deployment"}

    async def start_execution(
        self,
        runbook: Runbook,
        incident_id: str,
        initial_context: Optional[dict] = None,
    ) -> ExecutionState:
        """Start executing a runbook.

        Args:
            runbook: The runbook to execute
            incident_id: ID of the incident triggering execution
            initial_context: Initial context variables

        Returns:
            ExecutionState for tracking the execution
        """
        execution_id = f"exec-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"

        state = ExecutionState(
            execution_id=execution_id,
            runbook_id=runbook.id,
            incident_id=incident_id,
            status=ExecutionStatus.PENDING,
            context=initial_context or {},
        )

        # Add runbook metadata to context
        state.context["runbook_name"] = runbook.name
        state.context["runbook_version"] = runbook.version
        state.context["incident_id"] = incident_id

        self._executions[execution_id] = state

        # Persist initial state
        if self.state_manager:
            await self.state_manager.save(state)

        logger.info(
            "Starting runbook execution",
            execution_id=execution_id,
            runbook_id=runbook.id,
            incident_id=incident_id,
        )

        # Start execution in background with timeout
        task = asyncio.create_task(
            asyncio.wait_for(
                self._run_execution(runbook, state),
                timeout=self.execution_timeout,
            )
        )
        self._execution_tasks[execution_id] = task

        # Handle task completion
        task.add_done_callback(
            lambda t: self._on_execution_complete(execution_id, t)
        )

        return state

    def _on_execution_complete(self, execution_id: str, task: asyncio.Task) -> None:
        """Handle execution task completion."""
        try:
            task.result()
        except asyncio.TimeoutError:
            state = self._executions.get(execution_id)
            if state:
                state.status = ExecutionStatus.TIMED_OUT
                state.completed_at = datetime.now(timezone.utc)
                state.error_message = f"Execution timed out after {self.execution_timeout} seconds"
                logger.error("Runbook execution timed out", execution_id=execution_id)
        except asyncio.CancelledError:
            state = self._executions.get(execution_id)
            if state and state.status not in (ExecutionStatus.COMPLETED, ExecutionStatus.FAILED):
                state.status = ExecutionStatus.CANCELLED
                state.completed_at = datetime.now(timezone.utc)
                logger.info("Runbook execution cancelled", execution_id=execution_id)
        except Exception as e:
            logger.error("Runbook execution error", execution_id=execution_id, error=str(e))
        finally:
            # Clean up
            self._execution_tasks.pop(execution_id, None)

    async def _run_execution(self, runbook: Runbook, state: ExecutionState) -> None:
        """Run the execution loop.

        Args:
            runbook: The runbook being executed
            state: Current execution state
        """
        try:
            state.status = ExecutionStatus.RUNNING

            # Start with first diagnosis step
            if runbook.diagnosis:
                state.current_step_id = runbook.diagnosis[0].id
            else:
                logger.warning("Runbook has no diagnosis steps", runbook_id=runbook.id)
                state.status = ExecutionStatus.COMPLETED
                state.completed_at = datetime.now(timezone.utc)
                return

            while state.current_step_id and state.status == ExecutionStatus.RUNNING:
                step = self._get_step(runbook, state.current_step_id)
                if not step:
                    logger.warning(
                        "Step not found",
                        execution_id=state.execution_id,
                        step_id=state.current_step_id,
                    )
                    break

                logger.info(
                    "Executing step",
                    execution_id=state.execution_id,
                    step_id=step.id,
                    step_name=step.name,
                    step_type=step.step_type.value,
                )

                # Execute step
                result = await self._execute_step(step, state)
                state.step_results[step.id] = result

                # Persist state after each step
                if self.state_manager:
                    await self.state_manager.save(state)

                # Handle result based on status
                if result.status == ExecutionStatus.WAITING_APPROVAL:
                    state.status = ExecutionStatus.WAITING_APPROVAL

                    # Notify about approval request
                    if self.notify:
                        await self.notify({
                            "type": "approval_required",
                            "execution_id": state.execution_id,
                            "step_id": step.id,
                            "reason": result.approval_reason,
                            "state": state.to_dict(),
                        })

                    # Wait for approval
                    try:
                        approved = await self._wait_for_approval(state.execution_id)
                        if approved:
                            state.status = ExecutionStatus.RUNNING
                            # Re-execute with approval
                            result = await self._execute_step(step, state, pre_approved=True)
                            state.step_results[step.id] = result
                        else:
                            state.status = ExecutionStatus.CANCELLED
                            state.error_message = "Approval denied or timed out"
                            break
                    except asyncio.TimeoutError:
                        state.status = ExecutionStatus.TIMED_OUT
                        state.error_message = "Approval wait timed out"
                        break

                elif result.status == ExecutionStatus.WAITING_INPUT:
                    state.status = ExecutionStatus.WAITING_INPUT

                    # Notify about input request
                    if self.notify:
                        await self.notify({
                            "type": "input_required",
                            "execution_id": state.execution_id,
                            "step_id": step.id,
                            "message": result.output.get("message") if isinstance(result.output, dict) else str(result.output),
                            "state": state.to_dict(),
                        })

                    # Wait for user input
                    try:
                        await self._wait_for_input(state.execution_id)
                        state.status = ExecutionStatus.RUNNING
                    except asyncio.TimeoutError:
                        state.status = ExecutionStatus.TIMED_OUT
                        state.error_message = "Input wait timed out"
                        break

                elif result.status == ExecutionStatus.FAILED:
                    # Use failure branch if available
                    if step.on_failure:
                        state.current_step_id = step.on_failure
                        logger.info(
                            "Step failed, following failure branch",
                            step_id=step.id,
                            next_step=step.on_failure,
                        )
                    else:
                        state.current_step_id = result.next_step
                        if not state.current_step_id:
                            # No failure handling, execution fails
                            state.status = ExecutionStatus.FAILED
                            state.error_message = result.error or "Step execution failed"
                            break

                else:
                    # Use success branch
                    state.current_step_id = step.on_success or result.next_step

                # Notify progress
                if self.notify:
                    await self.notify({
                        "type": "step_completed",
                        "execution_id": state.execution_id,
                        "step_id": step.id,
                        "result": result.to_dict(),
                        "progress": state.get_progress(),
                    })

            # Execution complete
            if state.status == ExecutionStatus.RUNNING:
                state.status = ExecutionStatus.COMPLETED
                logger.info(
                    "Runbook execution completed",
                    execution_id=state.execution_id,
                    steps_executed=len(state.step_results),
                )

            state.completed_at = datetime.now(timezone.utc)

            # Final state persistence
            if self.state_manager:
                await self.state_manager.save(state)

            # Final notification
            if self.notify:
                await self.notify({
                    "type": "execution_completed",
                    "execution_id": state.execution_id,
                    "status": state.status.value,
                    "state": state.to_dict(),
                })

        except Exception as e:
            logger.error(
                "Runbook execution failed",
                error=str(e),
                execution_id=state.execution_id,
                exc_info=True,
            )
            state.status = ExecutionStatus.FAILED
            state.error_message = str(e)
            state.completed_at = datetime.now(timezone.utc)

            if self.state_manager:
                await self.state_manager.save(state)

    async def _execute_step(
        self,
        step: DiagnosisStep,
        state: ExecutionState,
        pre_approved: bool = False,
    ) -> StepResult:
        """Execute a single step.

        Args:
            step: The step to execute
            state: Current execution state
            pre_approved: Whether the step has been pre-approved

        Returns:
            StepResult with execution outcome
        """
        start_time = datetime.now(timezone.utc)

        try:
            # Check if step requires approval
            if not pre_approved and self._requires_approval(step, state):
                return StepResult(
                    step_id=step.id,
                    status=ExecutionStatus.WAITING_APPROVAL,
                    requires_approval=True,
                    approval_reason=f"Step '{step.name}' requires approval: {step.description}",
                )

            # Execute based on step type
            if step.step_type == StepType.CHECK:
                output = await self._execute_check(step, state)
            elif step.step_type == StepType.COMMAND:
                output = await self._execute_command(step, state)
            elif step.step_type == StepType.QUERY:
                output = await self._execute_query(step, state)
            elif step.step_type == StepType.WAIT:
                output = await self._execute_wait(step, state)
            elif step.step_type == StepType.DECISION:
                output = await self._execute_decision(step, state)
            elif step.step_type == StepType.NOTIFY:
                output = await self._execute_notify(step, state)
            elif step.step_type == StepType.MANUAL:
                return StepResult(
                    step_id=step.id,
                    status=ExecutionStatus.WAITING_INPUT,
                    output={"message": step.description, "step_name": step.name},
                )
            else:
                output = {"message": f"Unknown step type: {step.step_type}"}

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()

            # Check if output matches expected
            success = True
            if step.expected_result:
                success = self._check_expected(output, step.expected_result)

            # Store result in context for later steps
            state.context[f"step_{step.id}_result"] = output
            state.context[f"step_{step.id}_success"] = success

            return StepResult(
                step_id=step.id,
                status=ExecutionStatus.COMPLETED if success else ExecutionStatus.FAILED,
                output=output,
                duration_seconds=duration,
                next_step=step.on_success if success else step.on_failure,
            )

        except asyncio.TimeoutError:
            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            return StepResult(
                step_id=step.id,
                status=ExecutionStatus.TIMED_OUT,
                error=f"Step timed out after {step.timeout_seconds} seconds",
                duration_seconds=duration,
                next_step=step.on_failure,
            )
        except Exception as e:
            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            logger.error(
                "Step execution failed",
                step_id=step.id,
                error=str(e),
                exc_info=True,
            )
            return StepResult(
                step_id=step.id,
                status=ExecutionStatus.FAILED,
                error=str(e),
                duration_seconds=duration,
                next_step=step.on_failure,
            )

    def _requires_approval(self, step: DiagnosisStep, state: ExecutionState) -> bool:
        """Check if a step requires human approval.

        Args:
            step: The step to check
            state: Current execution state

        Returns:
            True if approval is required
        """
        # Manual steps always need input
        if step.step_type == StepType.MANUAL:
            return False  # Manual steps need input, not approval

        # Check if command is in dangerous list
        if step.command:
            for dangerous in self._dangerous_actions:
                if dangerous in step.command.lower():
                    if not self.auto_approve_safe:
                        return True

        # Check if step explicitly requires approval (via description or metadata)
        if "requires_approval" in step.description.lower():
            return True

        return False

    async def _execute_check(self, step: DiagnosisStep, state: ExecutionState) -> dict:
        """Execute a check step (health check, status check).

        Args:
            step: The check step to execute
            state: Current execution state

        Returns:
            Check result dictionary
        """
        # Template command/query with context
        check_target = self._interpolate(step.command or step.description, state.context)

        result = {
            "check": check_target,
            "status": "unknown",
            "details": {},
        }

        # Determine what to check based on the step content
        if "pod" in check_target.lower() and self.k8s:
            # Pod health check
            namespace = state.context.get("namespace", "default")
            pod_name = state.context.get("pod_name", "")
            if pod_name:
                try:
                    pod_status = await self.k8s.get_pod_status(namespace, pod_name)
                    result["status"] = "healthy" if pod_status.get("ready") else "unhealthy"
                    result["details"] = pod_status
                except Exception as e:
                    result["status"] = "error"
                    result["details"]["error"] = str(e)

        elif "deployment" in check_target.lower() and self.k8s:
            # Deployment health check
            namespace = state.context.get("namespace", "default")
            deployment_name = state.context.get("deployment_name", "")
            if deployment_name:
                try:
                    deployment_status = await self.k8s.get_deployment_status(namespace, deployment_name)
                    result["status"] = "healthy" if deployment_status.get("available") else "unhealthy"
                    result["details"] = deployment_status
                except Exception as e:
                    result["status"] = "error"
                    result["details"]["error"] = str(e)

        elif "service" in check_target.lower() and self.k8s:
            # Service endpoint check
            namespace = state.context.get("namespace", "default")
            service_name = state.context.get("service_name", "")
            if service_name:
                try:
                    service_status = await self.k8s.get_service_endpoints(namespace, service_name)
                    result["status"] = "healthy" if service_status.get("endpoints") else "unhealthy"
                    result["details"] = service_status
                except Exception as e:
                    result["status"] = "error"
                    result["details"]["error"] = str(e)
        else:
            result["status"] = "completed"
            result["details"]["message"] = f"Check executed: {check_target}"

        return result

    async def _execute_command(self, step: DiagnosisStep, state: ExecutionState) -> dict:
        """Execute a kubectl or other command.

        Args:
            step: The command step to execute
            state: Current execution state

        Returns:
            Command result dictionary
        """
        if not step.command:
            return {"error": "No command specified"}

        # Template command with context
        command = self._interpolate(step.command, state.context)

        result = {
            "command": command,
            "output": None,
            "exit_code": None,
        }

        # Execute via k8s client if it supports command execution
        if self.k8s and hasattr(self.k8s, "execute_command"):
            try:
                cmd_result = await asyncio.wait_for(
                    self.k8s.execute_command(command),
                    timeout=step.timeout_seconds,
                )
                result["output"] = cmd_result.get("output", "")
                result["exit_code"] = cmd_result.get("exit_code", 0)
            except Exception as e:
                result["error"] = str(e)
                result["exit_code"] = 1
        else:
            # Simulate command execution for safety
            result["output"] = f"Command would execute: {command}"
            result["exit_code"] = 0
            result["simulated"] = True

        return result

    async def _execute_query(self, step: DiagnosisStep, state: ExecutionState) -> dict:
        """Execute a Prometheus or Loki query.

        Args:
            step: The query step to execute
            state: Current execution state

        Returns:
            Query result dictionary
        """
        if not step.query:
            return {"error": "No query specified"}

        query = self._interpolate(step.query, state.context)

        result = {
            "query": query,
            "result": None,
            "type": None,
        }

        # Determine query type and execute
        if "rate(" in query or "sum(" in query or "avg(" in query or "histogram" in query:
            # Prometheus query
            result["type"] = "prometheus"
            if self.prometheus:
                try:
                    prom_result = await asyncio.wait_for(
                        self.prometheus.query(query),
                        timeout=step.timeout_seconds,
                    )
                    result["result"] = prom_result
                except Exception as e:
                    result["error"] = str(e)
            else:
                result["error"] = "Prometheus client not configured"
        else:
            # Assume Loki query
            result["type"] = "loki"
            if self.loki:
                try:
                    loki_result = await asyncio.wait_for(
                        self.loki.query(query),
                        timeout=step.timeout_seconds,
                    )
                    result["result"] = loki_result
                except Exception as e:
                    result["error"] = str(e)
            else:
                result["error"] = "Loki client not configured"

        # Store in context for later steps
        state.context[f"step_{step.id}_result"] = result

        return result

    async def _execute_wait(self, step: DiagnosisStep, state: ExecutionState) -> dict:
        """Wait for a condition to be met.

        Args:
            step: The wait step to execute
            state: Current execution state

        Returns:
            Wait result dictionary
        """
        # Default wait time from command or 30 seconds
        wait_time = 30
        if step.command:
            try:
                wait_time = int(self._interpolate(step.command, state.context))
            except ValueError:
                pass

        result = {
            "wait_seconds": wait_time,
            "condition": step.expected_result,
            "met": False,
        }

        # If there's an expected condition, poll for it
        if step.expected_result and step.query:
            check_interval = 5
            elapsed = 0

            while elapsed < wait_time:
                query_result = await self._execute_query(step, state)
                if self._check_expected(query_result, step.expected_result):
                    result["met"] = True
                    result["elapsed_seconds"] = elapsed
                    break

                await asyncio.sleep(check_interval)
                elapsed += check_interval

            if not result["met"]:
                result["elapsed_seconds"] = wait_time
                result["timeout"] = True
        else:
            # Simple wait
            await asyncio.sleep(wait_time)
            result["met"] = True
            result["elapsed_seconds"] = wait_time

        return result

    async def _execute_decision(self, step: DiagnosisStep, state: ExecutionState) -> dict:
        """Evaluate a decision and determine next step.

        Args:
            step: The decision step to execute
            state: Current execution state

        Returns:
            Decision result dictionary
        """
        # Condition is stored in command field
        condition = step.command or ""
        condition = self._interpolate(condition, state.context)

        result = {
            "condition": condition,
            "result": False,
            "next_step": None,
        }

        # Evaluate condition safely
        try:
            # Create a safe evaluation context
            eval_context = {
                "context": state.context,
                "True": True,
                "False": False,
                "None": None,
            }

            # Add helper functions
            eval_context["get"] = lambda key, default=None: state.context.get(key, default)
            eval_context["has"] = lambda key: key in state.context

            # Evaluate
            evaluation = eval(condition, {"__builtins__": {}}, eval_context)
            result["result"] = bool(evaluation)
            result["next_step"] = step.on_success if result["result"] else step.on_failure

        except Exception as e:
            result["error"] = f"Condition evaluation failed: {str(e)}"
            result["next_step"] = step.on_failure

        return result

    async def _execute_notify(self, step: DiagnosisStep, state: ExecutionState) -> dict:
        """Execute a notification step.

        Args:
            step: The notify step to execute
            state: Current execution state

        Returns:
            Notification result dictionary
        """
        message = self._interpolate(step.description, state.context)

        result = {
            "message": message,
            "sent": False,
        }

        if self.notify:
            try:
                await self.notify({
                    "type": "notification",
                    "execution_id": state.execution_id,
                    "step_id": step.id,
                    "message": message,
                })
                result["sent"] = True
            except Exception as e:
                result["error"] = str(e)

        return result

    async def approve_step(self, execution_id: str, approved_by: str) -> bool:
        """Approve a pending step.

        Args:
            execution_id: ID of the execution
            approved_by: User/system approving the step

        Returns:
            True if approval was recorded
        """
        state = self._executions.get(execution_id)
        if not state or state.status != ExecutionStatus.WAITING_APPROVAL:
            return False

        state.approved_by = approved_by
        state.approval_history.append({
            "step_id": state.current_step_id,
            "approved_by": approved_by,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        # Signal the waiting approval
        if execution_id in self._pending_approvals:
            self._pending_approvals[execution_id].set()
            return True

        return False

    async def deny_approval(self, execution_id: str, denied_by: str, reason: str = "") -> bool:
        """Deny a pending approval request.

        Args:
            execution_id: ID of the execution
            denied_by: User/system denying approval
            reason: Optional reason for denial

        Returns:
            True if denial was recorded
        """
        state = self._executions.get(execution_id)
        if not state or state.status != ExecutionStatus.WAITING_APPROVAL:
            return False

        state.approval_history.append({
            "step_id": state.current_step_id,
            "denied_by": denied_by,
            "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        state.status = ExecutionStatus.CANCELLED
        state.error_message = f"Approval denied by {denied_by}: {reason}"
        state.completed_at = datetime.now(timezone.utc)

        # Clean up approval event without signaling
        self._pending_approvals.pop(execution_id, None)

        if self.state_manager:
            await self.state_manager.save(state)

        return True

    async def provide_input(self, execution_id: str, input_data: dict) -> bool:
        """Provide input for a waiting step.

        Args:
            execution_id: ID of the execution
            input_data: Dictionary of input values

        Returns:
            True if input was accepted
        """
        state = self._executions.get(execution_id)
        if not state or state.status != ExecutionStatus.WAITING_INPUT:
            return False

        # Merge input into context
        state.context.update(input_data)

        # Record input
        state.context[f"input_{state.current_step_id}"] = input_data

        # Signal the waiting event
        if execution_id in self._pending_approvals:
            self._pending_approvals[execution_id].set()
            return True

        return False

    async def cancel_execution(self, execution_id: str, reason: str = "User requested") -> bool:
        """Cancel a running execution.

        Args:
            execution_id: ID of the execution to cancel
            reason: Reason for cancellation

        Returns:
            True if cancellation was successful
        """
        state = self._executions.get(execution_id)
        if not state:
            return False

        if state.status not in (
            ExecutionStatus.RUNNING,
            ExecutionStatus.WAITING_INPUT,
            ExecutionStatus.WAITING_APPROVAL,
            ExecutionStatus.PENDING,
        ):
            return False

        state.status = ExecutionStatus.CANCELLED
        state.error_message = reason
        state.completed_at = datetime.now(timezone.utc)

        # Cancel the running task
        task = self._execution_tasks.get(execution_id)
        if task and not task.done():
            task.cancel()

        # Clear any pending approvals
        event = self._pending_approvals.pop(execution_id, None)
        if event:
            event.set()

        # Persist state
        if self.state_manager:
            await self.state_manager.save(state)

        logger.info("Execution cancelled", execution_id=execution_id, reason=reason)

        return True

    def get_execution(self, execution_id: str) -> Optional[ExecutionState]:
        """Get execution state.

        Args:
            execution_id: ID of the execution

        Returns:
            ExecutionState or None if not found
        """
        return self._executions.get(execution_id)

    def list_executions(
        self,
        status: Optional[ExecutionStatus] = None,
        incident_id: Optional[str] = None,
    ) -> list[ExecutionState]:
        """List all executions, optionally filtered.

        Args:
            status: Filter by status
            incident_id: Filter by incident ID

        Returns:
            List of matching executions
        """
        executions = list(self._executions.values())

        if status:
            executions = [e for e in executions if e.status == status]

        if incident_id:
            executions = [e for e in executions if e.incident_id == incident_id]

        return sorted(executions, key=lambda e: e.started_at, reverse=True)

    async def _wait_for_approval(self, execution_id: str) -> bool:
        """Wait for approval with timeout.

        Args:
            execution_id: ID of the execution

        Returns:
            True if approved, False if denied/timeout
        """
        event = asyncio.Event()
        self._pending_approvals[execution_id] = event

        try:
            await asyncio.wait_for(event.wait(), timeout=self.approval_timeout)
            # Check if it was approved or denied
            state = self._executions.get(execution_id)
            return state and state.status != ExecutionStatus.CANCELLED
        except asyncio.TimeoutError:
            logger.warning("Approval timeout", execution_id=execution_id)
            raise
        finally:
            self._pending_approvals.pop(execution_id, None)

    async def _wait_for_input(self, execution_id: str) -> None:
        """Wait for user input with timeout.

        Args:
            execution_id: ID of the execution
        """
        # Same mechanism as approval wait
        await self._wait_for_approval(execution_id)

    def _get_step(self, runbook: Runbook, step_id: str) -> Optional[DiagnosisStep]:
        """Get step by ID.

        Args:
            runbook: The runbook to search
            step_id: ID of the step

        Returns:
            DiagnosisStep or None if not found
        """
        for step in runbook.diagnosis:
            if step.id == step_id:
                return step
        return None

    def _check_expected(self, output: Any, expected: str) -> bool:
        """Check if output matches expected result.

        Args:
            output: The actual output
            expected: Expected result string

        Returns:
            True if output matches expected
        """
        if isinstance(output, dict):
            output_str = str(output)
        else:
            output_str = str(output)

        # Case-insensitive contains check
        return expected.lower() in output_str.lower()

    def _interpolate(self, template: str, context: dict) -> str:
        """Interpolate variables in a template string.

        Args:
            template: Template string with {variable} placeholders
            context: Dictionary of variable values

        Returns:
            Interpolated string
        """
        if not template:
            return ""

        try:
            return template.format(**context)
        except KeyError as e:
            logger.warning(f"Missing context variable: {e}")
            # Return template as-is if interpolation fails
            return template
        except Exception:
            return template

    async def recover_executions(self) -> int:
        """Recover active executions from state manager.

        Returns:
            Number of executions recovered
        """
        if not self.state_manager:
            return 0

        try:
            active_states = await self.state_manager.list_active()
            recovered = 0

            for state in active_states:
                if state.execution_id not in self._executions:
                    self._executions[state.execution_id] = state
                    # Mark as needing attention - don't auto-resume
                    if state.status == ExecutionStatus.RUNNING:
                        state.status = ExecutionStatus.WAITING_INPUT
                        state.context["_recovered"] = True
                    recovered += 1
                    logger.info(
                        "Recovered execution state",
                        execution_id=state.execution_id,
                        status=state.status.value,
                    )

            return recovered
        except Exception as e:
            logger.error("Failed to recover executions", error=str(e))
            return 0
