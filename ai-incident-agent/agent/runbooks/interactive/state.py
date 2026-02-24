"""Execution state persistence."""

from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional
import json
import structlog

from .engine import ExecutionState, ExecutionStatus

logger = structlog.get_logger()


class StateManager:
    """Persist and recover execution state.

    This manager handles:
    - Saving execution state to disk for recovery
    - Loading state on startup
    - Cleaning up old execution states
    - Listing active executions
    """

    def __init__(self, storage_path: Path):
        """Initialize the state manager.

        Args:
            storage_path: Directory path for storing state files
        """
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)
        logger.info("State manager initialized", storage_path=str(self.storage_path))

    async def save(self, state: ExecutionState) -> None:
        """Save execution state to disk.

        Args:
            state: ExecutionState to save
        """
        path = self.storage_path / f"{state.execution_id}.json"
        try:
            data = state.to_dict()
            path.write_text(json.dumps(data, indent=2, default=str))
            logger.debug(
                "Saved execution state",
                execution_id=state.execution_id,
                status=state.status.value,
            )
        except Exception as e:
            logger.error(
                "Failed to save execution state",
                execution_id=state.execution_id,
                error=str(e),
            )
            raise

    async def load(self, execution_id: str) -> Optional[ExecutionState]:
        """Load execution state from disk.

        Args:
            execution_id: ID of the execution to load

        Returns:
            ExecutionState or None if not found
        """
        path = self.storage_path / f"{execution_id}.json"

        if not path.exists():
            return None

        try:
            data = json.loads(path.read_text())
            state = ExecutionState.from_dict(data)
            logger.debug(
                "Loaded execution state",
                execution_id=execution_id,
                status=state.status.value,
            )
            return state
        except Exception as e:
            logger.error(
                "Failed to load execution state",
                execution_id=execution_id,
                error=str(e),
            )
            return None

    async def delete(self, execution_id: str) -> bool:
        """Delete execution state from disk.

        Args:
            execution_id: ID of the execution to delete

        Returns:
            True if deleted, False if not found
        """
        path = self.storage_path / f"{execution_id}.json"

        if not path.exists():
            return False

        try:
            path.unlink()
            logger.debug("Deleted execution state", execution_id=execution_id)
            return True
        except Exception as e:
            logger.error(
                "Failed to delete execution state",
                execution_id=execution_id,
                error=str(e),
            )
            return False

    async def list_all(self) -> list[ExecutionState]:
        """List all execution states.

        Returns:
            List of all ExecutionState objects
        """
        states = []

        for path in self.storage_path.glob("exec-*.json"):
            try:
                data = json.loads(path.read_text())
                state = ExecutionState.from_dict(data)
                states.append(state)
            except Exception as e:
                logger.warning(
                    "Failed to load state file",
                    path=str(path),
                    error=str(e),
                )

        # Sort by started_at descending
        return sorted(states, key=lambda s: s.started_at, reverse=True)

    async def list_active(self) -> list[ExecutionState]:
        """List active (non-terminal) executions.

        Returns:
            List of ExecutionState objects that are still active
        """
        active_statuses = {
            ExecutionStatus.PENDING,
            ExecutionStatus.RUNNING,
            ExecutionStatus.WAITING_INPUT,
            ExecutionStatus.WAITING_APPROVAL,
        }

        all_states = await self.list_all()
        return [s for s in all_states if s.status in active_statuses]

    async def list_by_status(self, status: ExecutionStatus) -> list[ExecutionState]:
        """List executions with a specific status.

        Args:
            status: Status to filter by

        Returns:
            List of matching ExecutionState objects
        """
        all_states = await self.list_all()
        return [s for s in all_states if s.status == status]

    async def list_by_incident(self, incident_id: str) -> list[ExecutionState]:
        """List executions for a specific incident.

        Args:
            incident_id: Incident ID to filter by

        Returns:
            List of matching ExecutionState objects
        """
        all_states = await self.list_all()
        return [s for s in all_states if s.incident_id == incident_id]

    async def cleanup_old(self, days: int = 7) -> int:
        """Clean up old execution states.

        Args:
            days: Delete completed executions older than this many days

        Returns:
            Number of states deleted
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        deleted = 0

        terminal_statuses = {
            ExecutionStatus.COMPLETED,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
            ExecutionStatus.TIMED_OUT,
        }

        for path in self.storage_path.glob("exec-*.json"):
            try:
                data = json.loads(path.read_text())
                state = ExecutionState.from_dict(data)

                # Only delete terminal states older than cutoff
                if state.status in terminal_statuses:
                    completed_at = state.completed_at or state.started_at
                    if completed_at < cutoff:
                        path.unlink()
                        deleted += 1
                        logger.debug(
                            "Cleaned up old execution state",
                            execution_id=state.execution_id,
                            completed_at=completed_at.isoformat(),
                        )
            except Exception as e:
                logger.warning(
                    "Failed to process state file for cleanup",
                    path=str(path),
                    error=str(e),
                )

        if deleted > 0:
            logger.info("Cleaned up old execution states", deleted=deleted, days=days)

        return deleted

    async def get_stats(self) -> dict:
        """Get statistics about stored executions.

        Returns:
            Dictionary with execution statistics
        """
        all_states = await self.list_all()

        stats = {
            "total": len(all_states),
            "by_status": {},
            "active": 0,
            "completed": 0,
            "failed": 0,
        }

        for state in all_states:
            status_key = state.status.value
            stats["by_status"][status_key] = stats["by_status"].get(status_key, 0) + 1

            if state.status in {
                ExecutionStatus.PENDING,
                ExecutionStatus.RUNNING,
                ExecutionStatus.WAITING_INPUT,
                ExecutionStatus.WAITING_APPROVAL,
            }:
                stats["active"] += 1
            elif state.status == ExecutionStatus.COMPLETED:
                stats["completed"] += 1
            elif state.status in {
                ExecutionStatus.FAILED,
                ExecutionStatus.CANCELLED,
                ExecutionStatus.TIMED_OUT,
            }:
                stats["failed"] += 1

        return stats

    async def update_status(
        self,
        execution_id: str,
        status: ExecutionStatus,
        error_message: Optional[str] = None,
    ) -> bool:
        """Update the status of an execution.

        Args:
            execution_id: ID of the execution
            status: New status
            error_message: Optional error message

        Returns:
            True if updated successfully
        """
        state = await self.load(execution_id)
        if not state:
            return False

        state.status = status
        if error_message:
            state.error_message = error_message

        if status in {
            ExecutionStatus.COMPLETED,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
            ExecutionStatus.TIMED_OUT,
        }:
            state.completed_at = datetime.now(timezone.utc)

        await self.save(state)
        return True
