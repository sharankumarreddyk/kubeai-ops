"""PagerDuty integration for KubeAI-Ops AI Incident Agent.

This module provides comprehensive PagerDuty integration including:
- Async HTTP client for PagerDuty APIs
- Incident creation, update, and resolution with bidirectional sync
- On-call schedule and escalation policy management
- Webhook handling for real-time event processing

Example usage:
    ```python
    from agent.integrations.pagerduty import (
        PagerDutyConfig,
        PagerDutyClient,
        PagerDutyIncidentManager,
        OnCallManager,
        WebhookHandler,
    )

    # Initialize client
    config = PagerDutyConfig(
        api_key="your-api-key",
        routing_key="your-routing-key",
    )
    client = PagerDutyClient(config)

    # Create incident manager
    incident_manager = PagerDutyIncidentManager(client)

    # Create incident from KubeAI-Ops incident
    result = await incident_manager.create_incident(kubeai_incident)

    # Get on-call information
    oncall_manager = OnCallManager(client)
    on_call = await oncall_manager.get_current_on_call(service_id="ABC123")

    # Format for Slack
    slack_message = await oncall_manager.format_on_call_for_slack()
    ```

Environment Variables:
    PAGERDUTY_API_KEY: PagerDuty REST API key for reading data
    PAGERDUTY_ROUTING_KEY: PagerDuty Events API v2 routing key
    PAGERDUTY_WEBHOOK_SECRET: Webhook signing secret for verification
"""

from .client import (
    PagerDutyAPIError,
    PagerDutyClient,
    PagerDutyConfig,
    RateLimitError,
    EventAction,
    EventResponse,
    EventSeverity,
    create_client_from_env,
)

from .incidents import (
    IncidentSyncResult,
    PagerDutyIncidentManager,
    PDIncident,
    PDIncidentStatus,
    PDIncidentUrgency,
    PRIORITY_TO_SEVERITY,
    STATUS_TO_ACTION,
)

from .oncall import (
    EscalationLevel,
    EscalationPolicy,
    OnCallEntry,
    OnCallManager,
    OnCallUser,
    Schedule,
)

from .webhooks import (
    WebhookActor,
    WebhookEvent,
    WebhookEventType,
    WebhookHandler,
    WebhookIncident,
    WebhookProcessor,
    WebhookResult,
    create_webhook_handler_from_env,
)

__all__ = [
    # Client
    "PagerDutyAPIError",
    "PagerDutyClient",
    "PagerDutyConfig",
    "RateLimitError",
    "EventAction",
    "EventResponse",
    "EventSeverity",
    "create_client_from_env",
    # Incidents
    "IncidentSyncResult",
    "PagerDutyIncidentManager",
    "PDIncident",
    "PDIncidentStatus",
    "PDIncidentUrgency",
    "PRIORITY_TO_SEVERITY",
    "STATUS_TO_ACTION",
    # On-call
    "EscalationLevel",
    "EscalationPolicy",
    "OnCallEntry",
    "OnCallManager",
    "OnCallUser",
    "Schedule",
    # Webhooks
    "WebhookActor",
    "WebhookEvent",
    "WebhookEventType",
    "WebhookHandler",
    "WebhookIncident",
    "WebhookProcessor",
    "WebhookResult",
    "create_webhook_handler_from_env",
]


def create_integration(
    api_key: str | None = None,
    routing_key: str | None = None,
    webhook_secret: str | None = None,
    slack_user_mapping: dict[str, str] | None = None,
) -> tuple[PagerDutyClient, PagerDutyIncidentManager, OnCallManager, WebhookHandler]:
    """Create a complete PagerDuty integration setup.

    This is a convenience function to create all components of the
    PagerDuty integration in one call.

    Args:
        api_key: PagerDuty REST API key
        routing_key: PagerDuty Events API routing key
        webhook_secret: Webhook signing secret
        slack_user_mapping: Mapping of PagerDuty email to Slack user ID

    Returns:
        Tuple of (client, incident_manager, oncall_manager, webhook_handler)

    Example:
        ```python
        client, incidents, oncall, webhooks = create_integration(
            api_key="your-api-key",
            routing_key="your-routing-key",
            webhook_secret="your-secret",
        )
        ```
    """
    import os

    # Use environment variables as fallback
    api_key = api_key or os.environ.get("PAGERDUTY_API_KEY")
    routing_key = routing_key or os.environ.get("PAGERDUTY_ROUTING_KEY")
    webhook_secret = webhook_secret or os.environ.get("PAGERDUTY_WEBHOOK_SECRET")

    # Create config and client
    config = PagerDutyConfig(
        api_key=api_key,
        routing_key=routing_key,
    )
    client = PagerDutyClient(config)

    # Create managers
    incident_manager = PagerDutyIncidentManager(client)
    oncall_manager = OnCallManager(
        client,
        slack_user_mapping=slack_user_mapping,
    )
    webhook_handler = WebhookHandler(
        incident_manager=incident_manager,
        webhook_secret=webhook_secret,
    )

    return client, incident_manager, oncall_manager, webhook_handler
