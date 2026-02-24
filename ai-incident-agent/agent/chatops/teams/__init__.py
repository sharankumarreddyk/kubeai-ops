"""Microsoft Teams ChatOps integration for the AI Incident Agent.

This module provides Microsoft Teams bot integration for incident management,
using the Bot Framework SDK with Adaptive Cards for rich interactive notifications.
"""

from .bot import KubeAITeamsBot, create_teams_bot
from .cards import (
    build_incident_card,
    build_status_card,
    build_diagnosis_card,
    build_help_card,
    build_incidents_list_card,
    build_remediation_card,
)
from .actions import handle_card_action, create_invoke_response, create_card_response
from .commands import CommandHandler
from .formatters import (
    format_incident_notification,
    format_status_message,
    format_diagnosis_message,
    format_error_message,
    format_success_message,
)
from .integration import TeamsIntegration, TeamsChatOps

__all__ = [
    # Bot
    "KubeAITeamsBot",
    "create_teams_bot",
    # Integration
    "TeamsIntegration",
    "TeamsChatOps",
    # Cards
    "build_incident_card",
    "build_status_card",
    "build_diagnosis_card",
    "build_help_card",
    "build_incidents_list_card",
    "build_remediation_card",
    # Actions
    "handle_card_action",
    "create_invoke_response",
    "create_card_response",
    # Commands
    "CommandHandler",
    # Formatters
    "format_incident_notification",
    "format_status_message",
    "format_diagnosis_message",
    "format_error_message",
    "format_success_message",
]
