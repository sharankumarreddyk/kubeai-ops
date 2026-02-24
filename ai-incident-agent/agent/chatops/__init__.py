"""ChatOps integration for the AI Incident Agent.

This module provides chat platform integrations for incident management,
supporting Slack, Discord, and Microsoft Teams for slash commands,
interactive messages, and real-time incident notifications.
"""

from typing import Any

from .base import ChatOpsProvider, ChatOpsResult, CommandContext
from .registry import ChatOpsRegistry

# Slack integration
from .slack import (
    SlackChatOps,
    create_slack_chatops,
    format_incident_notification,
    format_status_response,
    format_diagnosis_result,
    format_incident_list,
    format_help,
)

# Discord integration
from .discord import (
    KubeAIBot,
    create_discord_bot,
    IncidentActionsView,
    DiagnosisActionsView,
)
from .discord.integration import (
    DiscordIntegration,
    start_discord_integration,
    stop_discord_integration,
    get_discord_integration,
)

# Microsoft Teams integration
from .teams import (
    KubeAITeamsBot,
    create_teams_bot,
    TeamsIntegration,
    TeamsChatOps,
    build_incident_card,
    build_status_card,
    build_diagnosis_card,
    build_help_card,
)


def create_chatops_provider(provider: str, config: dict[str, Any]) -> ChatOpsProvider:
    """Factory function to create a ChatOps provider.

    Args:
        provider: Provider name ('slack', 'discord', 'teams')
        config: Configuration dictionary for the provider

    Returns:
        ChatOpsProvider instance

    Raises:
        ValueError: If provider is not supported
    """
    providers = {
        "slack": SlackChatOps,
        "teams": TeamsChatOps,
        # Add other providers here as they are implemented
        # "discord": DiscordChatOps,
    }

    if provider not in providers:
        supported = ", ".join(providers.keys())
        raise ValueError(
            f"Unknown ChatOps provider: {provider}. Supported: {supported}"
        )

    return providers[provider](config=config)


__all__ = [
    # Base classes
    "ChatOpsProvider",
    "ChatOpsResult",
    "CommandContext",
    "ChatOpsRegistry",
    # Factory
    "create_chatops_provider",
    # Slack
    "SlackChatOps",
    "create_slack_chatops",
    "format_incident_notification",
    "format_status_response",
    "format_diagnosis_result",
    "format_incident_list",
    "format_help",
    # Discord
    "KubeAIBot",
    "create_discord_bot",
    "IncidentActionsView",
    "DiagnosisActionsView",
    "DiscordIntegration",
    "start_discord_integration",
    "stop_discord_integration",
    "get_discord_integration",
    # Teams
    "KubeAITeamsBot",
    "create_teams_bot",
    "TeamsIntegration",
    "TeamsChatOps",
    "build_incident_card",
    "build_status_card",
    "build_diagnosis_card",
    "build_help_card",
]
