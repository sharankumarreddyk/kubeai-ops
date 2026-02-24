"""Opsgenie integration for KubeAI-Ops AI incident agent.

This module provides integration with Opsgenie for alert management,
on-call schedule queries, and incident escalation.

Example usage:
    from agent.integrations.opsgenie import OpsgenieClient, OpsgenieAlertManager

    client = OpsgenieClient()
    alert_manager = OpsgenieAlertManager(client)

    # Create an alert from an incident
    result = await alert_manager.create_alert_from_incident(incident)

    # Get on-call engineer
    on_call = await alert_manager.get_on_call_for_schedule("platform-team")
"""

from .client import (
    OpsgenieClient,
    OpsgenieClientError,
    OpsgenieAuthenticationError,
    OpsgenieRateLimitError,
    OpsgenieNotFoundError,
    OpsgenieConfig,
)
from .alerts import (
    OpsgenieAlertManager,
    OpsgenieAlert,
    OpsgenieAlertRequest,
    OpsgenieAlertPriority,
    AlertStatus,
)
from .schedules import (
    OpsgenieScheduleManager,
    OnCallParticipant,
    OnCallSchedule,
    ScheduleRotation,
)

__all__ = [
    # Client
    "OpsgenieClient",
    "OpsgenieClientError",
    "OpsgenieAuthenticationError",
    "OpsgenieRateLimitError",
    "OpsgenieNotFoundError",
    "OpsgenieConfig",
    # Alerts
    "OpsgenieAlertManager",
    "OpsgenieAlert",
    "OpsgenieAlertRequest",
    "OpsgenieAlertPriority",
    "AlertStatus",
    # Schedules
    "OpsgenieScheduleManager",
    "OnCallParticipant",
    "OnCallSchedule",
    "ScheduleRotation",
]
