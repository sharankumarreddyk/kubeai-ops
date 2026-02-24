"""Audit Logging for KubeAI-Ops.

This module provides:
- Comprehensive audit logging for all state-changing operations
- Multiple audit destinations (file, database, external)
- Audit log querying API
- Retention policy management
"""

import asyncio
import json
import logging
import os
from abc import ABC, abstractmethod
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, AsyncIterator
from collections import deque

import aiofiles
import aiohttp

from .models import AuditEntry, AuditConfig, AuditOutcome

logger = logging.getLogger(__name__)


class AuditDestination(ABC):
    """Abstract base class for audit log destinations."""

    @abstractmethod
    async def write(self, entry: AuditEntry) -> None:
        """Write an audit entry to the destination.

        Args:
            entry: Audit entry to write
        """
        pass

    @abstractmethod
    async def query(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        outcome: AuditOutcome | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Query audit entries.

        Args:
            start_time: Filter by start time
            end_time: Filter by end time
            user_id: Filter by user ID
            action: Filter by action
            resource_type: Filter by resource type
            outcome: Filter by outcome
            limit: Maximum entries to return
            offset: Offset for pagination

        Returns:
            List of matching audit entries
        """
        pass

    @abstractmethod
    async def cleanup(self, retention_days: int) -> int:
        """Clean up old audit entries based on retention policy.

        Args:
            retention_days: Number of days to retain entries

        Returns:
            Number of entries deleted
        """
        pass

    async def close(self) -> None:
        """Close the destination and release resources."""
        pass


class FileAuditDestination(AuditDestination):
    """File-based audit log destination.

    Writes audit entries to a file in JSON Lines format.
    """

    def __init__(self, file_path: str, max_file_size_mb: int = 100):
        """Initialize file audit destination.

        Args:
            file_path: Path to audit log file
            max_file_size_mb: Maximum file size before rotation
        """
        self.file_path = Path(file_path)
        self.max_file_size = max_file_size_mb * 1024 * 1024
        self._lock = asyncio.Lock()
        self._ensure_directory()

    def _ensure_directory(self) -> None:
        """Ensure the directory exists."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)

    async def _rotate_if_needed(self) -> None:
        """Rotate log file if it exceeds max size."""
        if not self.file_path.exists():
            return

        try:
            size = self.file_path.stat().st_size
            if size >= self.max_file_size:
                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
                rotated_path = self.file_path.with_suffix(f".{timestamp}.log")
                self.file_path.rename(rotated_path)
                logger.info(f"Rotated audit log to {rotated_path}")
        except OSError as e:
            logger.warning(f"Failed to check/rotate audit log: {e}")

    async def write(self, entry: AuditEntry) -> None:
        """Write an audit entry to the file."""
        async with self._lock:
            await self._rotate_if_needed()

            try:
                entry_json = entry.model_dump_json()
                async with aiofiles.open(self.file_path, "a") as f:
                    await f.write(entry_json + "\n")
            except Exception as e:
                logger.error(f"Failed to write audit entry: {e}")
                raise

    async def query(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        outcome: AuditOutcome | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Query audit entries from the file."""
        if not self.file_path.exists():
            return []

        entries: list[AuditEntry] = []
        skipped = 0

        try:
            async with aiofiles.open(self.file_path, "r") as f:
                async for line in f:
                    if not line.strip():
                        continue

                    try:
                        data = json.loads(line)
                        entry = AuditEntry(**data)

                        # Apply filters
                        if start_time and entry.timestamp < start_time:
                            continue
                        if end_time and entry.timestamp > end_time:
                            continue
                        if user_id and entry.user_id != user_id:
                            continue
                        if action and entry.action != action:
                            continue
                        if resource_type and entry.resource_type != resource_type:
                            continue
                        if outcome and entry.outcome != outcome:
                            continue

                        # Apply pagination
                        if skipped < offset:
                            skipped += 1
                            continue

                        entries.append(entry)
                        if len(entries) >= limit:
                            break

                    except (json.JSONDecodeError, ValueError) as e:
                        logger.warning(f"Invalid audit entry: {e}")
                        continue

        except Exception as e:
            logger.error(f"Failed to query audit log: {e}")

        return entries

    async def cleanup(self, retention_days: int) -> int:
        """Clean up old entries (not efficient for file-based storage)."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        deleted_count = 0

        if not self.file_path.exists():
            return 0

        async with self._lock:
            try:
                # Read all entries
                valid_entries = []
                async with aiofiles.open(self.file_path, "r") as f:
                    async for line in f:
                        if not line.strip():
                            continue
                        try:
                            data = json.loads(line)
                            entry = AuditEntry(**data)
                            if entry.timestamp >= cutoff:
                                valid_entries.append(line)
                            else:
                                deleted_count += 1
                        except (json.JSONDecodeError, ValueError):
                            continue

                # Rewrite file with valid entries
                async with aiofiles.open(self.file_path, "w") as f:
                    await f.writelines(valid_entries)

            except Exception as e:
                logger.error(f"Failed to cleanup audit log: {e}")

        return deleted_count


class InMemoryAuditDestination(AuditDestination):
    """In-memory audit log destination for testing/development."""

    def __init__(self, max_entries: int = 10000):
        """Initialize in-memory audit destination.

        Args:
            max_entries: Maximum entries to keep in memory
        """
        self._entries: deque[AuditEntry] = deque(maxlen=max_entries)
        self._lock = asyncio.Lock()

    async def write(self, entry: AuditEntry) -> None:
        """Write an audit entry to memory."""
        async with self._lock:
            self._entries.append(entry)

    async def query(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        outcome: AuditOutcome | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Query audit entries from memory."""
        async with self._lock:
            filtered = []
            for entry in self._entries:
                if start_time and entry.timestamp < start_time:
                    continue
                if end_time and entry.timestamp > end_time:
                    continue
                if user_id and entry.user_id != user_id:
                    continue
                if action and entry.action != action:
                    continue
                if resource_type and entry.resource_type != resource_type:
                    continue
                if outcome and entry.outcome != outcome:
                    continue
                filtered.append(entry)

            return filtered[offset : offset + limit]

    async def cleanup(self, retention_days: int) -> int:
        """Clean up old entries from memory."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        deleted_count = 0

        async with self._lock:
            while self._entries and self._entries[0].timestamp < cutoff:
                self._entries.popleft()
                deleted_count += 1

        return deleted_count


class DatabaseAuditDestination(AuditDestination):
    """Database-backed audit log destination.

    Uses SQLAlchemy for database operations.
    """

    def __init__(self, connection_string: str | None = None):
        """Initialize database audit destination.

        Args:
            connection_string: Database connection string
        """
        self.connection_string = connection_string
        self._session_factory = None
        # Note: Actual database initialization would happen here
        # For now, we'll use in-memory storage as a fallback
        self._fallback = InMemoryAuditDestination()
        logger.info("Database audit destination initialized (using fallback)")

    async def write(self, entry: AuditEntry) -> None:
        """Write an audit entry to the database."""
        # TODO: Implement actual database write
        await self._fallback.write(entry)

    async def query(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        outcome: AuditOutcome | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Query audit entries from the database."""
        # TODO: Implement actual database query
        return await self._fallback.query(
            start_time=start_time,
            end_time=end_time,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            outcome=outcome,
            limit=limit,
            offset=offset,
        )

    async def cleanup(self, retention_days: int) -> int:
        """Clean up old entries from the database."""
        # TODO: Implement actual database cleanup
        return await self._fallback.cleanup(retention_days)


class ExternalAuditDestination(AuditDestination):
    """External audit log destination (e.g., SIEM, Splunk, ELK).

    Sends audit entries to an external HTTP endpoint.
    """

    def __init__(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        batch_size: int = 100,
        flush_interval_seconds: int = 5,
    ):
        """Initialize external audit destination.

        Args:
            url: External endpoint URL
            headers: HTTP headers to include
            batch_size: Number of entries to batch before sending
            flush_interval_seconds: Interval between flushes
        """
        self.url = url
        self.headers = headers or {"Content-Type": "application/json"}
        self.batch_size = batch_size
        self.flush_interval = flush_interval_seconds
        self._buffer: list[AuditEntry] = []
        self._lock = asyncio.Lock()
        self._flush_task: asyncio.Task | None = None
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create HTTP session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(headers=self.headers)
        return self._session

    async def _start_flush_task(self) -> None:
        """Start the periodic flush task."""
        if self._flush_task is None or self._flush_task.done():
            self._flush_task = asyncio.create_task(self._periodic_flush())

    async def _periodic_flush(self) -> None:
        """Periodically flush buffered entries."""
        while True:
            await asyncio.sleep(self.flush_interval)
            await self._flush()

    async def _flush(self) -> None:
        """Flush buffered entries to external endpoint."""
        async with self._lock:
            if not self._buffer:
                return

            entries_to_send = self._buffer.copy()
            self._buffer.clear()

        try:
            session = await self._get_session()
            payload = [e.model_dump() for e in entries_to_send]

            async with session.post(self.url, json=payload) as response:
                if response.status >= 400:
                    logger.error(
                        f"Failed to send audit entries: {response.status} - {await response.text()}"
                    )
                    # Re-add entries to buffer on failure
                    async with self._lock:
                        self._buffer = entries_to_send + self._buffer
                else:
                    logger.debug(f"Sent {len(entries_to_send)} audit entries to external destination")

        except Exception as e:
            logger.error(f"Failed to send audit entries: {e}")
            # Re-add entries to buffer on failure
            async with self._lock:
                self._buffer = entries_to_send + self._buffer

    async def write(self, entry: AuditEntry) -> None:
        """Write an audit entry to the buffer."""
        async with self._lock:
            self._buffer.append(entry)

            if len(self._buffer) >= self.batch_size:
                asyncio.create_task(self._flush())

        await self._start_flush_task()

    async def query(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        outcome: AuditOutcome | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Query is not supported for external destinations."""
        logger.warning("Query not supported for external audit destination")
        return []

    async def cleanup(self, retention_days: int) -> int:
        """Cleanup is not supported for external destinations."""
        logger.warning("Cleanup not supported for external audit destination")
        return 0

    async def close(self) -> None:
        """Close the destination and flush remaining entries."""
        if self._flush_task:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass

        await self._flush()

        if self._session:
            await self._session.close()


class AuditLogger:
    """Audit logger for recording user actions.

    Supports multiple destinations and configurable filtering.
    """

    def __init__(self, config: AuditConfig | None = None):
        """Initialize the audit logger.

        Args:
            config: Audit configuration
        """
        self.config = config or AuditConfig()
        self._destinations: list[AuditDestination] = []
        self._lock = asyncio.Lock()
        self._initialize_destinations()

    def _initialize_destinations(self) -> None:
        """Initialize audit destinations based on configuration."""
        if not self.config.enabled:
            return

        for dest_type in self.config.destinations:
            if dest_type == "file":
                self._destinations.append(
                    FileAuditDestination(self.config.file_path)
                )
            elif dest_type == "database":
                self._destinations.append(DatabaseAuditDestination())
            elif dest_type == "external" and self.config.external_url:
                self._destinations.append(
                    ExternalAuditDestination(self.config.external_url)
                )
            elif dest_type == "memory":
                self._destinations.append(InMemoryAuditDestination())

        if not self._destinations:
            # Default to in-memory if no destinations configured
            self._destinations.append(InMemoryAuditDestination())

    def add_destination(self, destination: AuditDestination) -> None:
        """Add a custom audit destination.

        Args:
            destination: Audit destination to add
        """
        self._destinations.append(destination)

    def _should_log(self, action: str) -> bool:
        """Check if an action should be logged.

        Args:
            action: Action name

        Returns:
            True if action should be logged
        """
        if not self.config.enabled:
            return False

        return action not in self.config.exclude_actions

    async def log(
        self,
        user_id: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        resource_name: str | None = None,
        outcome: AuditOutcome = AuditOutcome.SUCCESS,
        details: dict[str, Any] | None = None,
        changes: dict[str, Any] | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        user_email: str | None = None,
        user_name: str | None = None,
        session_id: str | None = None,
        team_id: str | None = None,
        namespace: str | None = None,
        cluster: str | None = None,
        error_message: str | None = None,
        duration_ms: int | None = None,
    ) -> AuditEntry | None:
        """Log an audit entry.

        Args:
            user_id: ID of user performing action
            action: Action performed
            resource_type: Type of resource affected
            resource_id: ID of affected resource
            resource_name: Name of affected resource
            outcome: Outcome of the action
            details: Additional action details
            changes: Before/after values for updates
            ip_address: Client IP address
            user_agent: Client user agent
            request_id: Request correlation ID
            user_email: User email for display
            user_name: User name for display
            session_id: Session ID
            team_id: Team context
            namespace: Kubernetes namespace context
            cluster: Kubernetes cluster context
            error_message: Error message if failed
            duration_ms: Action duration in milliseconds

        Returns:
            Created AuditEntry or None if logging is disabled/filtered
        """
        if not self._should_log(action):
            return None

        entry = AuditEntry(
            user_id=user_id,
            user_email=user_email,
            user_name=user_name,
            session_id=session_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            resource_name=resource_name,
            details=details or {},
            changes=changes,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            team_id=team_id,
            namespace=namespace,
            cluster=cluster,
            outcome=outcome,
            error_message=error_message,
            duration_ms=duration_ms,
        )

        # Write to all destinations concurrently
        tasks = [dest.write(entry) for dest in self._destinations]
        try:
            await asyncio.gather(*tasks, return_exceptions=True)
        except Exception as e:
            logger.error(f"Error writing audit entry: {e}")

        return entry

    async def log_success(
        self,
        user_id: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        **kwargs: Any,
    ) -> AuditEntry | None:
        """Log a successful action."""
        return await self.log(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=AuditOutcome.SUCCESS,
            **kwargs,
        )

    async def log_failure(
        self,
        user_id: str,
        action: str,
        resource_type: str,
        error_message: str,
        resource_id: str | None = None,
        **kwargs: Any,
    ) -> AuditEntry | None:
        """Log a failed action."""
        return await self.log(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=AuditOutcome.FAILURE,
            error_message=error_message,
            **kwargs,
        )

    async def log_denied(
        self,
        user_id: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        **kwargs: Any,
    ) -> AuditEntry | None:
        """Log a denied action (permission check failed)."""
        return await self.log(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=AuditOutcome.DENIED,
            **kwargs,
        )

    async def query(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        outcome: AuditOutcome | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Query audit entries from the first queryable destination.

        Args:
            start_time: Filter by start time
            end_time: Filter by end time
            user_id: Filter by user ID
            action: Filter by action
            resource_type: Filter by resource type
            outcome: Filter by outcome
            limit: Maximum entries to return
            offset: Offset for pagination

        Returns:
            List of matching audit entries
        """
        for dest in self._destinations:
            try:
                return await dest.query(
                    start_time=start_time,
                    end_time=end_time,
                    user_id=user_id,
                    action=action,
                    resource_type=resource_type,
                    outcome=outcome,
                    limit=limit,
                    offset=offset,
                )
            except Exception as e:
                logger.warning(f"Query failed for destination: {e}")
                continue

        return []

    async def cleanup(self) -> int:
        """Clean up old audit entries based on retention policy.

        Returns:
            Total number of entries deleted
        """
        total_deleted = 0
        for dest in self._destinations:
            try:
                deleted = await dest.cleanup(self.config.retention_days)
                total_deleted += deleted
            except Exception as e:
                logger.warning(f"Cleanup failed for destination: {e}")
                continue

        return total_deleted

    async def close(self) -> None:
        """Close all destinations and release resources."""
        for dest in self._destinations:
            try:
                await dest.close()
            except Exception as e:
                logger.warning(f"Failed to close destination: {e}")


# Global audit logger instance
_audit_logger: AuditLogger | None = None


def get_audit_logger() -> AuditLogger:
    """Get the global audit logger instance."""
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger()
    return _audit_logger


def initialize_audit(config: AuditConfig) -> AuditLogger:
    """Initialize the global audit logger with configuration.

    Args:
        config: Audit configuration

    Returns:
        Initialized AuditLogger
    """
    global _audit_logger
    _audit_logger = AuditLogger(config)
    return _audit_logger
