"""Discord ChatOps integration for the AI Incident Agent.

This module provides Discord bot integration for incident management,
including slash commands, interactive buttons, and real-time notifications.
"""

from .bot import KubeAIBot, create_discord_bot
from .formatters import (
    format_incident_embed,
    format_status_embed,
    format_diagnosis_embed,
    format_runbook_embed,
    format_help_embed,
)
from .views import (
    IncidentActionsView,
    DiagnosisActionsView,
    EscalationModal,
    ConfirmationView,
)

__all__ = [
    # Bot
    "KubeAIBot",
    "create_discord_bot",
    # Formatters
    "format_incident_embed",
    "format_status_embed",
    "format_diagnosis_embed",
    "format_runbook_embed",
    "format_help_embed",
    # Views
    "IncidentActionsView",
    "DiagnosisActionsView",
    "EscalationModal",
    "ConfirmationView",
]
