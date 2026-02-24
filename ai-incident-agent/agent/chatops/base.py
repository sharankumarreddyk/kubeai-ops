"""Abstract ChatOps interface for multi-platform support."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


class ChatOpsResultStatus(str, Enum):
    """Status of a ChatOps operation."""

    SUCCESS = "success"
    ERROR = "error"
    PENDING = "pending"
    RATE_LIMITED = "rate_limited"


@dataclass
class ChatOpsResult:
    """Result of a ChatOps operation."""

    success: bool
    message: str
    status: ChatOpsResultStatus = ChatOpsResultStatus.SUCCESS
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @classmethod
    def ok(cls, message: str, data: dict[str, Any] | None = None) -> "ChatOpsResult":
        """Create a success result."""
        return cls(
            success=True,
            message=message,
            status=ChatOpsResultStatus.SUCCESS,
            data=data or {},
        )

    @classmethod
    def fail(cls, message: str, error: str | None = None) -> "ChatOpsResult":
        """Create a failure result."""
        return cls(
            success=False,
            message=message,
            status=ChatOpsResultStatus.ERROR,
            error=error,
        )


@dataclass
class CommandContext:
    """Context for a ChatOps command execution."""

    user_id: str
    user_name: str
    channel_id: str
    channel_name: str | None = None
    team_id: str | None = None
    command: str = ""
    args: list[str] = field(default_factory=list)
    raw_text: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def full_command(self) -> str:
        """Get the full command string including arguments."""
        if self.args:
            return f"{self.command} {' '.join(self.args)}"
        return self.command


@dataclass
class IncidentNotification:
    """Incident data for notifications."""

    id: str
    title: str
    severity: str
    status: str
    service: str | None = None
    namespace: str | None = None
    description: str = ""
    alert_count: int = 0
    created_at: datetime | None = None
    root_cause: str | None = None
    recommended_action: str | None = None
    affected_services: list[str] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)


@dataclass
class AnalysisResult:
    """AI analysis result for notifications."""

    summary: str
    root_cause: str | None = None
    recommendation: str | None = None
    confidence: float = 0.0
    evidence: list[str] = field(default_factory=list)
    related_incidents: list[str] = field(default_factory=list)


@dataclass
class RemediationResult:
    """Remediation execution result."""

    action: str
    success: bool
    message: str
    executed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    duration_seconds: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)


class ChatOpsProvider(ABC):
    """Abstract base class for ChatOps providers (Slack, Teams, Discord, etc.)."""

    provider_name: str = "base"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        """Initialize the ChatOps provider.

        Args:
            config: Provider-specific configuration
        """
        self.config = config or {}
        self.logger = logger.bind(provider=self.provider_name)
        self._enabled = True

    @abstractmethod
    async def initialize(self) -> ChatOpsResult:
        """Initialize the provider connection.

        Returns:
            Result indicating success or failure
        """
        pass

    @abstractmethod
    async def shutdown(self) -> None:
        """Shutdown the provider gracefully."""
        pass

    @abstractmethod
    async def send_incident_notification(
        self,
        incident: IncidentNotification,
        channel: str | None = None,
        thread_ts: str | None = None,
    ) -> ChatOpsResult:
        """Send an incident notification.

        Args:
            incident: Incident data to notify about
            channel: Optional channel override
            thread_ts: Optional thread timestamp for threading

        Returns:
            Result with message timestamp for threading
        """
        pass

    @abstractmethod
    async def send_analysis_result(
        self,
        incident: IncidentNotification,
        analysis: AnalysisResult,
        channel: str | None = None,
        thread_ts: str | None = None,
    ) -> ChatOpsResult:
        """Send AI analysis results.

        Args:
            incident: Related incident
            analysis: AI analysis result
            channel: Optional channel override
            thread_ts: Optional thread timestamp

        Returns:
            Result of the operation
        """
        pass

    @abstractmethod
    async def send_remediation_result(
        self,
        incident: IncidentNotification,
        result: RemediationResult,
        channel: str | None = None,
        thread_ts: str | None = None,
    ) -> ChatOpsResult:
        """Send remediation execution results.

        Args:
            incident: Related incident
            result: Remediation result
            channel: Optional channel override
            thread_ts: Optional thread timestamp

        Returns:
            Result of the operation
        """
        pass

    @abstractmethod
    async def handle_command(
        self,
        command: str,
        args: list[str],
        context: CommandContext,
    ) -> ChatOpsResult:
        """Handle a slash command.

        Args:
            command: Command name (e.g., "status", "incidents")
            args: Command arguments
            context: Command execution context

        Returns:
            Result to send back to the user
        """
        pass

    @abstractmethod
    async def update_message(
        self,
        channel: str,
        message_ts: str,
        content: dict[str, Any],
    ) -> ChatOpsResult:
        """Update an existing message.

        Args:
            channel: Channel ID
            message_ts: Message timestamp
            content: New message content

        Returns:
            Result of the update
        """
        pass

    def enable(self) -> None:
        """Enable the provider."""
        self._enabled = True
        self.logger.info("Provider enabled")

    def disable(self) -> None:
        """Disable the provider."""
        self._enabled = False
        self.logger.info("Provider disabled")

    @property
    def is_enabled(self) -> bool:
        """Check if provider is enabled."""
        return self._enabled

    async def health_check(self) -> tuple[bool, str]:
        """Check provider health.

        Returns:
            Tuple of (healthy, message)
        """
        return True, "Health check not implemented"
