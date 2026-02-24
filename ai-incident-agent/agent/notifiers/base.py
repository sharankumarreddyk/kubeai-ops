"""Base notifier interface and common types."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


class Severity(str, Enum):
    """Incident severity levels."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class NotificationStatus(str, Enum):
    """Status of a notification delivery."""

    PENDING = "pending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    RETRYING = "retrying"


@dataclass
class AffectedService:
    """Information about an affected service."""

    name: str
    namespace: str | None = None
    type: str = "deployment"  # deployment, pod, node, etc.
    status: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RemediationAction:
    """A remediation action that can be taken."""

    action_id: str
    action_type: str
    description: str
    resource_name: str
    namespace: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    recommended: bool = False
    requires_approval: bool = True


@dataclass
class RootCause:
    """Root cause analysis information."""

    summary: str
    confidence: float  # 0.0 to 1.0
    details: str | None = None
    evidence: list[str] = field(default_factory=list)
    related_metrics: list[str] = field(default_factory=list)


@dataclass
class NotificationPayload:
    """Payload for incident notifications."""

    incident_id: str
    title: str
    description: str
    severity: Severity
    status: str = "open"  # open, acknowledged, investigating, resolved
    source: str = "ai-incident-agent"
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Optional detailed information
    affected_services: list[AffectedService] = field(default_factory=list)
    root_cause: RootCause | None = None
    recommended_actions: list[RemediationAction] = field(default_factory=list)
    metrics_snapshot: dict[str, Any] = field(default_factory=dict)
    logs_excerpt: list[str] = field(default_factory=list)
    related_incidents: list[str] = field(default_factory=list)

    # Links and references
    dashboard_url: str | None = None
    runbook_url: str | None = None
    alert_urls: list[str] = field(default_factory=list)

    # Metadata
    labels: dict[str, str] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class NotificationResult:
    """Result of a notification delivery attempt."""

    success: bool
    message: str
    status: NotificationStatus
    notifier_type: str
    sent_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    delivery_id: str | None = None
    response_data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    retry_count: int = 0


class BaseNotifier(ABC):
    """Abstract base class for notification channels."""

    notifier_type: str = "base"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        """Initialize the notifier.

        Args:
            config: Configuration dictionary for the notifier
        """
        self.config = config or {}
        self.logger = logger.bind(notifier=self.notifier_type)
        self._enabled = True

    @abstractmethod
    async def send(self, payload: NotificationPayload) -> NotificationResult:
        """Send a notification.

        Args:
            payload: Notification payload

        Returns:
            NotificationResult with delivery status
        """
        pass

    @abstractmethod
    async def send_update(
        self,
        incident_id: str,
        update_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Send an update to an existing notification.

        Args:
            incident_id: ID of the incident to update
            update_message: Update message
            payload: Optional full payload for context

        Returns:
            NotificationResult with delivery status
        """
        pass

    @abstractmethod
    async def send_resolution(
        self,
        incident_id: str,
        resolution_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Send a resolution notification.

        Args:
            incident_id: ID of the resolved incident
            resolution_message: Resolution details
            payload: Optional full payload for context

        Returns:
            NotificationResult with delivery status
        """
        pass

    async def validate_config(self) -> tuple[bool, str]:
        """Validate the notifier configuration.

        Returns:
            Tuple of (is_valid, message)
        """
        return True, "Configuration valid"

    async def test_connection(self) -> tuple[bool, str]:
        """Test the connection to the notification service.

        Returns:
            Tuple of (success, message)
        """
        return True, "Connection test not implemented"

    def enable(self) -> None:
        """Enable the notifier."""
        self._enabled = True

    def disable(self) -> None:
        """Disable the notifier."""
        self._enabled = False

    @property
    def is_enabled(self) -> bool:
        """Check if notifier is enabled."""
        return self._enabled

    def _create_result(
        self,
        success: bool,
        message: str,
        status: NotificationStatus | None = None,
        delivery_id: str | None = None,
        response_data: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> NotificationResult:
        """Create a NotificationResult.

        Args:
            success: Whether the notification was successful
            message: Result message
            status: Notification status
            delivery_id: Delivery ID from the service
            response_data: Response data from the service
            error: Error message if failed

        Returns:
            NotificationResult
        """
        if status is None:
            status = NotificationStatus.SENT if success else NotificationStatus.FAILED

        return NotificationResult(
            success=success,
            message=message,
            status=status,
            notifier_type=self.notifier_type,
            delivery_id=delivery_id,
            response_data=response_data or {},
            error=error,
        )


class NotifierRegistry:
    """Registry for managing multiple notifiers."""

    def __init__(self) -> None:
        """Initialize the registry."""
        self._notifiers: dict[str, BaseNotifier] = {}
        self.logger = logger.bind(component="notifier_registry")

    def register(self, name: str, notifier: BaseNotifier) -> None:
        """Register a notifier.

        Args:
            name: Unique name for the notifier
            notifier: Notifier instance
        """
        self._notifiers[name] = notifier
        self.logger.info("Registered notifier", name=name, type=notifier.notifier_type)

    def unregister(self, name: str) -> None:
        """Unregister a notifier.

        Args:
            name: Name of the notifier to remove
        """
        if name in self._notifiers:
            del self._notifiers[name]
            self.logger.info("Unregistered notifier", name=name)

    def get(self, name: str) -> BaseNotifier | None:
        """Get a notifier by name.

        Args:
            name: Name of the notifier

        Returns:
            Notifier instance or None
        """
        return self._notifiers.get(name)

    def get_all(self) -> dict[str, BaseNotifier]:
        """Get all registered notifiers."""
        return dict(self._notifiers)

    def get_enabled(self) -> dict[str, BaseNotifier]:
        """Get all enabled notifiers."""
        return {k: v for k, v in self._notifiers.items() if v.is_enabled}

    async def broadcast(
        self,
        payload: NotificationPayload,
        notifiers: list[str] | None = None,
    ) -> dict[str, NotificationResult]:
        """Send notification to multiple notifiers.

        Args:
            payload: Notification payload
            notifiers: List of notifier names (None = all enabled)

        Returns:
            Dict of notifier name to result
        """
        results: dict[str, NotificationResult] = {}
        target_notifiers = self.get_enabled() if notifiers is None else {
            k: self._notifiers[k] for k in notifiers if k in self._notifiers
        }

        for name, notifier in target_notifiers.items():
            try:
                result = await notifier.send(payload)
                results[name] = result
            except Exception as e:
                self.logger.error(
                    "Notifier broadcast failed",
                    notifier=name,
                    error=str(e),
                )
                results[name] = NotificationResult(
                    success=False,
                    message=f"Broadcast failed: {e}",
                    status=NotificationStatus.FAILED,
                    notifier_type=notifier.notifier_type,
                    error=str(e),
                )

        return results

    async def broadcast_update(
        self,
        incident_id: str,
        update_message: str,
        payload: NotificationPayload | None = None,
        notifiers: list[str] | None = None,
    ) -> dict[str, NotificationResult]:
        """Broadcast an update to multiple notifiers.

        Args:
            incident_id: ID of the incident
            update_message: Update message
            payload: Optional full payload
            notifiers: List of notifier names (None = all enabled)

        Returns:
            Dict of notifier name to result
        """
        results: dict[str, NotificationResult] = {}
        target_notifiers = self.get_enabled() if notifiers is None else {
            k: self._notifiers[k] for k in notifiers if k in self._notifiers
        }

        for name, notifier in target_notifiers.items():
            try:
                result = await notifier.send_update(
                    incident_id, update_message, payload
                )
                results[name] = result
            except Exception as e:
                self.logger.error(
                    "Update broadcast failed",
                    notifier=name,
                    error=str(e),
                )
                results[name] = NotificationResult(
                    success=False,
                    message=f"Update broadcast failed: {e}",
                    status=NotificationStatus.FAILED,
                    notifier_type=notifier.notifier_type,
                    error=str(e),
                )

        return results
