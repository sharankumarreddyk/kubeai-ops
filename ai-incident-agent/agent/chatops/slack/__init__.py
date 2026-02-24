"""Slack ChatOps integration using Slack Bolt.

This module provides full Slack integration including:
- Slash commands for incident management
- Interactive buttons and modals
- Real-time incident notifications
- Thread-based incident updates
"""

from .app import SlackChatOps, create_slack_chatops
from .formatters import (
    format_diagnosis_result,
    format_help,
    format_incident_list,
    format_incident_notification,
    format_status_response,
)

__all__ = [
    "SlackChatOps",
    "create_slack_chatops",
    "format_incident_notification",
    "format_status_response",
    "format_diagnosis_result",
    "format_incident_list",
    "format_help",
]
