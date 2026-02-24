"""PagerDuty webhook handling for event processing.

This module provides functionality to receive and process PagerDuty webhooks
for bidirectional incident synchronization.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Awaitable

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class WebhookEventType(str, Enum):
    """PagerDuty webhook event types."""

    # Incident events
    INCIDENT_TRIGGERED = "incident.triggered"
    INCIDENT_ACKNOWLEDGED = "incident.acknowledged"
    INCIDENT_UNACKNOWLEDGED = "incident.unacknowledged"
    INCIDENT_RESOLVED = "incident.resolved"
    INCIDENT_REASSIGNED = "incident.reassigned"
    INCIDENT_ESCALATED = "incident.escalated"
    INCIDENT_DELEGATED = "incident.delegated"
    INCIDENT_ANNOTATED = "incident.annotated"
    INCIDENT_PRIORITY_UPDATED = "incident.priority_updated"
    INCIDENT_RESPONDER_ADDED = "incident.responder.added"
    INCIDENT_RESPONDER_REPLIED = "incident.responder.replied"
    INCIDENT_STATUS_UPDATE_PUBLISHED = "incident.status_update_published"
    INCIDENT_REOPENED = "incident.reopened"

    # Service events
    SERVICE_CREATED = "service.created"
    SERVICE_UPDATED = "service.updated"
    SERVICE_DELETED = "service.deleted"


class WebhookActor(BaseModel):
    """Actor who triggered the webhook event."""

    id: str = Field(description="Actor ID")
    type: str = Field(description="Actor type (user, service, etc.)")
    name: str | None = Field(default=None, description="Actor name")
    email: str | None = Field(default=None, description="Actor email")
    html_url: str | None = Field(default=None, description="URL to actor")

    @classmethod
    def from_data(cls, data: dict[str, Any]) -> "WebhookActor":
        """Create an actor from webhook data.

        Args:
            data: Actor data from webhook

        Returns:
            WebhookActor instance
        """
        return cls(
            id=data.get("id", ""),
            type=data.get("type", "unknown"),
            name=data.get("summary") or data.get("name"),
            email=data.get("email"),
            html_url=data.get("html_url"),
        )


class WebhookIncident(BaseModel):
    """Incident data from a webhook event."""

    id: str = Field(description="PagerDuty incident ID")
    incident_number: int = Field(description="Human-readable incident number")
    title: str = Field(description="Incident title")
    status: str = Field(description="Incident status")
    urgency: str = Field(description="Incident urgency")
    html_url: str = Field(description="URL to incident")
    created_at: datetime = Field(description="When incident was created")
    service_id: str | None = Field(default=None, description="Service ID")
    service_name: str | None = Field(default=None, description="Service name")
    escalation_policy_id: str | None = Field(
        default=None,
        description="Escalation policy ID",
    )
    priority: dict[str, Any] | None = Field(default=None, description="Priority info")
    assignments: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Current assignments",
    )
    acknowledgements: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Acknowledgements",
    )
    dedup_key: str | None = Field(default=None, description="Deduplication key")

    @classmethod
    def from_data(cls, data: dict[str, Any]) -> "WebhookIncident":
        """Create an incident from webhook data.

        Args:
            data: Incident data from webhook

        Returns:
            WebhookIncident instance
        """
        service = data.get("service", {})
        escalation_policy = data.get("escalation_policy", {})

        # Parse created_at
        created_at_str = data.get("created_at", datetime.now(timezone.utc).isoformat())
        created_at = datetime.fromisoformat(
            created_at_str.replace("Z", "+00:00")
        )

        # Extract dedup key from first alert if available
        dedup_key = None
        first_alert = data.get("first_trigger_log_entry", {})
        if first_alert:
            channel = first_alert.get("channel", {})
            dedup_key = channel.get("details", {}).get("dedup_key")

        return cls(
            id=data.get("id", ""),
            incident_number=data.get("incident_number", 0),
            title=data.get("title", ""),
            status=data.get("status", "triggered"),
            urgency=data.get("urgency", "high"),
            html_url=data.get("html_url", ""),
            created_at=created_at,
            service_id=service.get("id"),
            service_name=service.get("summary"),
            escalation_policy_id=escalation_policy.get("id"),
            priority=data.get("priority"),
            assignments=data.get("assignments", []),
            acknowledgements=data.get("acknowledgements", []),
            dedup_key=dedup_key,
        )

    def get_kubeai_incident_id(self) -> str | None:
        """Extract KubeAI-Ops incident ID from dedup key.

        Returns:
            KubeAI-Ops incident ID if found in dedup key
        """
        if self.dedup_key and self.dedup_key.startswith("kubeai-incident-"):
            return self.dedup_key.replace("kubeai-incident-", "")
        return None


class WebhookEvent(BaseModel):
    """Parsed PagerDuty webhook event."""

    id: str = Field(description="Unique event ID")
    event_type: WebhookEventType = Field(description="Type of event")
    resource_type: str = Field(description="Resource type (incident, service, etc.)")
    occurred_at: datetime = Field(description="When event occurred")
    agent: WebhookActor | None = Field(default=None, description="Who triggered event")
    incident: WebhookIncident | None = Field(
        default=None,
        description="Incident data if applicable",
    )
    raw_data: dict[str, Any] = Field(
        default_factory=dict,
        description="Raw event data",
    )

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "WebhookEvent":
        """Create a WebhookEvent from webhook payload.

        Args:
            payload: Webhook payload from PagerDuty

        Returns:
            WebhookEvent instance
        """
        event = payload.get("event", {})
        occurred_at_str = event.get(
            "occurred_at",
            datetime.now(timezone.utc).isoformat()
        )
        occurred_at = datetime.fromisoformat(
            occurred_at_str.replace("Z", "+00:00")
        )

        # Parse agent
        agent = None
        agent_data = event.get("agent")
        if agent_data:
            agent = WebhookActor.from_data(agent_data)

        # Parse incident if present
        incident = None
        incident_data = event.get("data")
        if incident_data and event.get("resource_type") == "incident":
            incident = WebhookIncident.from_data(incident_data)

        return cls(
            id=event.get("id", ""),
            event_type=WebhookEventType(event.get("event_type", "incident.triggered")),
            resource_type=event.get("resource_type", "incident"),
            occurred_at=occurred_at,
            agent=agent,
            incident=incident,
            raw_data=payload,
        )


class WebhookResult(BaseModel):
    """Result of processing a webhook event."""

    success: bool = Field(description="Whether processing succeeded")
    event_id: str | None = Field(default=None, description="Processed event ID")
    event_type: str | None = Field(default=None, description="Event type processed")
    message: str = Field(description="Result message")
    actions_taken: list[str] = Field(
        default_factory=list,
        description="Actions taken in response",
    )
    error: str | None = Field(default=None, description="Error if failed")


# Type alias for event handlers
EventHandler = Callable[[WebhookEvent], Awaitable[WebhookResult]]


class WebhookProcessor:
    """Processor for PagerDuty webhooks.

    This class handles webhook signature verification and event processing,
    dispatching events to registered handlers.

    Example:
        ```python
        processor = WebhookProcessor(webhook_secret="your-secret")

        @processor.on(WebhookEventType.INCIDENT_TRIGGERED)
        async def handle_triggered(event: WebhookEvent) -> WebhookResult:
            # Handle the event
            return WebhookResult(success=True, message="Handled")

        # Process incoming webhook
        result = await processor.process(request_body, signature)
        ```
    """

    def __init__(
        self,
        webhook_secret: str | None = None,
        verify_signature: bool = True,
    ) -> None:
        """Initialize the webhook processor.

        Args:
            webhook_secret: Secret for signature verification
            verify_signature: Whether to verify webhook signatures
        """
        self.webhook_secret = webhook_secret
        self.verify_signature = verify_signature and webhook_secret is not None
        self.logger = logger.bind(component="pd_webhook_processor")

        # Event handlers
        self._handlers: dict[WebhookEventType, list[EventHandler]] = {}
        self._default_handler: EventHandler | None = None

    def on(
        self,
        event_type: WebhookEventType,
    ) -> Callable[[EventHandler], EventHandler]:
        """Decorator to register an event handler.

        Args:
            event_type: Event type to handle

        Returns:
            Decorator function
        """
        def decorator(handler: EventHandler) -> EventHandler:
            self.register_handler(event_type, handler)
            return handler
        return decorator

    def register_handler(
        self,
        event_type: WebhookEventType,
        handler: EventHandler,
    ) -> None:
        """Register an event handler.

        Args:
            event_type: Event type to handle
            handler: Handler function
        """
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)
        self.logger.debug(
            "Registered webhook handler",
            event_type=event_type.value,
        )

    def set_default_handler(self, handler: EventHandler) -> None:
        """Set the default handler for unhandled event types.

        Args:
            handler: Default handler function
        """
        self._default_handler = handler

    def _verify_signature(
        self,
        body: bytes,
        signature: str,
    ) -> bool:
        """Verify webhook signature.

        PagerDuty uses HMAC-SHA256 for webhook signatures.

        Args:
            body: Raw request body
            signature: Signature header value

        Returns:
            True if signature is valid
        """
        if not self.webhook_secret:
            return False

        # Parse signature version and value
        # Format: v1=<signature>
        parts = signature.split("=", 1)
        if len(parts) != 2 or parts[0] != "v1":
            return False

        expected = parts[1]

        # Calculate expected signature
        computed = hmac.new(
            self.webhook_secret.encode("utf-8"),
            body,
            hashlib.sha256,
        ).hexdigest()

        return hmac.compare_digest(computed, expected)

    async def process(
        self,
        body: bytes | str,
        signature: str | None = None,
    ) -> WebhookResult:
        """Process a webhook request.

        Args:
            body: Request body (raw bytes or JSON string)
            signature: X-PagerDuty-Signature header value

        Returns:
            WebhookResult with processing status
        """
        # Convert string to bytes if needed
        if isinstance(body, str):
            body = body.encode("utf-8")

        # Verify signature if required
        if self.verify_signature:
            if not signature:
                return WebhookResult(
                    success=False,
                    message="Missing signature header",
                    error="X-PagerDuty-Signature header is required",
                )

            if not self._verify_signature(body, signature):
                self.logger.warning("Invalid webhook signature")
                return WebhookResult(
                    success=False,
                    message="Invalid signature",
                    error="Webhook signature verification failed",
                )

        # Parse payload
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as e:
            return WebhookResult(
                success=False,
                message="Invalid JSON payload",
                error=str(e),
            )

        # Parse event
        try:
            event = WebhookEvent.from_payload(payload)
        except Exception as e:
            self.logger.error("Failed to parse webhook event", error=str(e))
            return WebhookResult(
                success=False,
                message="Failed to parse event",
                error=str(e),
            )

        self.logger.info(
            "Processing webhook event",
            event_id=event.id,
            event_type=event.event_type.value,
        )

        # Get handlers for this event type
        handlers = self._handlers.get(event.event_type, [])
        if not handlers and self._default_handler:
            handlers = [self._default_handler]

        if not handlers:
            return WebhookResult(
                success=True,
                event_id=event.id,
                event_type=event.event_type.value,
                message="No handlers registered for event type",
            )

        # Execute handlers
        actions_taken = []
        errors = []

        for handler in handlers:
            try:
                result = await handler(event)
                if result.success:
                    actions_taken.extend(result.actions_taken)
                else:
                    errors.append(result.error or result.message)
            except Exception as e:
                self.logger.error(
                    "Handler failed",
                    event_type=event.event_type.value,
                    error=str(e),
                )
                errors.append(str(e))

        success = len(errors) == 0
        return WebhookResult(
            success=success,
            event_id=event.id,
            event_type=event.event_type.value,
            message="Event processed" if success else "Some handlers failed",
            actions_taken=actions_taken,
            error="; ".join(errors) if errors else None,
        )


class WebhookHandler:
    """High-level webhook handler for KubeAI-Ops integration.

    This class provides pre-built handlers for common webhook scenarios,
    including bidirectional incident sync.

    Example:
        ```python
        handler = WebhookHandler(
            incident_manager=incident_manager,
            on_status_change=my_callback,
        )

        # Use with FastAPI
        @app.post("/webhooks/pagerduty")
        async def handle_webhook(request: Request):
            body = await request.body()
            signature = request.headers.get("X-PagerDuty-Signature")
            return await handler.handle(body, signature)
        ```
    """

    def __init__(
        self,
        incident_manager: Any | None = None,
        on_incident_triggered: Callable[[WebhookEvent], Awaitable[None]] | None = None,
        on_incident_acknowledged: Callable[[WebhookEvent], Awaitable[None]] | None = None,
        on_incident_resolved: Callable[[WebhookEvent], Awaitable[None]] | None = None,
        on_status_change: Callable[[str, str, WebhookEvent], Awaitable[None]] | None = None,
        webhook_secret: str | None = None,
    ) -> None:
        """Initialize the webhook handler.

        Args:
            incident_manager: KubeAI-Ops incident manager for syncing
            on_incident_triggered: Callback for triggered events
            on_incident_acknowledged: Callback for acknowledged events
            on_incident_resolved: Callback for resolved events
            on_status_change: Callback for any status change (incident_id, new_status, event)
            webhook_secret: Secret for signature verification
        """
        self.incident_manager = incident_manager
        self.on_incident_triggered = on_incident_triggered
        self.on_incident_acknowledged = on_incident_acknowledged
        self.on_incident_resolved = on_incident_resolved
        self.on_status_change = on_status_change

        self.processor = WebhookProcessor(
            webhook_secret=webhook_secret,
            verify_signature=webhook_secret is not None,
        )
        self.logger = logger.bind(component="pd_webhook_handler")

        # Register handlers
        self._register_handlers()

    def _register_handlers(self) -> None:
        """Register default event handlers."""

        @self.processor.on(WebhookEventType.INCIDENT_TRIGGERED)
        async def handle_triggered(event: WebhookEvent) -> WebhookResult:
            return await self._handle_incident_event(event, "triggered")

        @self.processor.on(WebhookEventType.INCIDENT_ACKNOWLEDGED)
        async def handle_acknowledged(event: WebhookEvent) -> WebhookResult:
            return await self._handle_incident_event(event, "acknowledged")

        @self.processor.on(WebhookEventType.INCIDENT_RESOLVED)
        async def handle_resolved(event: WebhookEvent) -> WebhookResult:
            return await self._handle_incident_event(event, "resolved")

        @self.processor.on(WebhookEventType.INCIDENT_REASSIGNED)
        async def handle_reassigned(event: WebhookEvent) -> WebhookResult:
            return await self._handle_incident_event(event, "reassigned")

        @self.processor.on(WebhookEventType.INCIDENT_ESCALATED)
        async def handle_escalated(event: WebhookEvent) -> WebhookResult:
            return await self._handle_incident_event(event, "escalated")

        @self.processor.on(WebhookEventType.INCIDENT_REOPENED)
        async def handle_reopened(event: WebhookEvent) -> WebhookResult:
            return await self._handle_incident_event(event, "reopened")

    async def _handle_incident_event(
        self,
        event: WebhookEvent,
        action: str,
    ) -> WebhookResult:
        """Handle an incident-related webhook event.

        Args:
            event: Webhook event
            action: Action type (triggered, acknowledged, resolved, etc.)

        Returns:
            WebhookResult
        """
        actions_taken = []

        if not event.incident:
            return WebhookResult(
                success=True,
                event_id=event.id,
                event_type=event.event_type.value,
                message="No incident data in event",
            )

        incident = event.incident
        kubeai_incident_id = incident.get_kubeai_incident_id()

        self.logger.info(
            "Processing incident event",
            pagerduty_incident_id=incident.id,
            kubeai_incident_id=kubeai_incident_id,
            action=action,
        )

        # Call specific callbacks
        if action == "triggered" and self.on_incident_triggered:
            await self.on_incident_triggered(event)
            actions_taken.append("Called on_incident_triggered callback")

        elif action == "acknowledged" and self.on_incident_acknowledged:
            await self.on_incident_acknowledged(event)
            actions_taken.append("Called on_incident_acknowledged callback")

        elif action == "resolved" and self.on_incident_resolved:
            await self.on_incident_resolved(event)
            actions_taken.append("Called on_incident_resolved callback")

        # Call generic status change callback
        if self.on_status_change and kubeai_incident_id:
            # Map PagerDuty status to KubeAI-Ops status
            status_map = {
                "triggered": "open",
                "acknowledged": "investigating",
                "resolved": "resolved",
                "reopened": "open",
            }
            new_status = status_map.get(action, action)
            await self.on_status_change(kubeai_incident_id, new_status, event)
            actions_taken.append(f"Status sync: {new_status}")

        return WebhookResult(
            success=True,
            event_id=event.id,
            event_type=event.event_type.value,
            message=f"Incident {action} event processed",
            actions_taken=actions_taken,
        )

    async def handle(
        self,
        body: bytes | str,
        signature: str | None = None,
    ) -> WebhookResult:
        """Handle an incoming webhook request.

        Args:
            body: Request body
            signature: Signature header value

        Returns:
            WebhookResult
        """
        return await self.processor.process(body, signature)


def create_webhook_handler_from_env(
    on_status_change: Callable[[str, str, WebhookEvent], Awaitable[None]] | None = None,
) -> WebhookHandler:
    """Create a webhook handler using environment variables.

    Environment variables:
        PAGERDUTY_WEBHOOK_SECRET: Webhook signing secret

    Args:
        on_status_change: Callback for status changes

    Returns:
        Configured WebhookHandler
    """
    import os

    return WebhookHandler(
        webhook_secret=os.environ.get("PAGERDUTY_WEBHOOK_SECRET"),
        on_status_change=on_status_change,
    )
