"""Modal view definitions for Slack interactions."""

from typing import Any


def logs_modal(
    incident_id: str,
    logs: list[str],
    title: str = "Recent Logs",
) -> dict[str, Any]:
    """Create a modal view for displaying logs.

    Args:
        incident_id: Incident ID
        logs: List of log lines
        title: Modal title

    Returns:
        Slack modal view definition
    """
    # Format logs for display
    if logs:
        # Limit logs and truncate lines
        formatted_logs = []
        for log in logs[:50]:  # Limit to 50 lines
            if len(log) > 200:
                log = log[:200] + "..."
            formatted_logs.append(log)
        logs_text = "\n".join(formatted_logs)
    else:
        logs_text = "No logs available for this incident."

    return {
        "type": "modal",
        "callback_id": "logs_modal_submit",
        "private_metadata": incident_id,
        "title": {
            "type": "plain_text",
            "text": title[:24],  # Slack limits title to 24 chars
            "emoji": True,
        },
        "close": {
            "type": "plain_text",
            "text": "Close",
            "emoji": True,
        },
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Incident:* `{incident_id}`",
                },
            },
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"```\n{logs_text[:2900]}\n```",  # Slack text block limit
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f":information_source: Showing last {min(len(logs), 50)} log entries",
                    },
                ],
            },
        ],
    }


def add_note_modal(
    incident_id: str,
    current_notes: list[str] | None = None,
) -> dict[str, Any]:
    """Create a modal view for adding a note to an incident.

    Args:
        incident_id: Incident ID
        current_notes: Optional list of current notes

    Returns:
        Slack modal view definition
    """
    blocks: list[dict[str, Any]] = [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Adding note to incident:* `{incident_id}`",
            },
        },
        {
            "type": "input",
            "block_id": "note_input",
            "element": {
                "type": "plain_text_input",
                "action_id": "note_text",
                "multiline": True,
                "placeholder": {
                    "type": "plain_text",
                    "text": "Enter your note here...",
                },
            },
            "label": {
                "type": "plain_text",
                "text": "Note",
                "emoji": True,
            },
        },
        {
            "type": "input",
            "block_id": "note_visibility",
            "optional": True,
            "element": {
                "type": "static_select",
                "action_id": "visibility_select",
                "initial_option": {
                    "text": {"type": "plain_text", "text": "Team"},
                    "value": "team",
                },
                "options": [
                    {
                        "text": {"type": "plain_text", "text": "Team"},
                        "value": "team",
                    },
                    {
                        "text": {"type": "plain_text", "text": "Public"},
                        "value": "public",
                    },
                    {
                        "text": {"type": "plain_text", "text": "Private"},
                        "value": "private",
                    },
                ],
            },
            "label": {
                "type": "plain_text",
                "text": "Visibility",
                "emoji": True,
            },
        },
    ]

    # Add current notes if available
    if current_notes:
        notes_text = "\n".join([f"- {note}" for note in current_notes[-5:]])
        blocks.insert(1, {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Recent notes:*\n{notes_text}",
            },
        })
        blocks.insert(2, {"type": "divider"})

    return {
        "type": "modal",
        "callback_id": "add_note_modal_submit",
        "private_metadata": incident_id,
        "title": {
            "type": "plain_text",
            "text": "Add Note",
            "emoji": True,
        },
        "submit": {
            "type": "plain_text",
            "text": "Add Note",
            "emoji": True,
        },
        "close": {
            "type": "plain_text",
            "text": "Cancel",
            "emoji": True,
        },
        "blocks": blocks,
    }


def resolve_modal(
    incident_id: str,
    incident_title: str = "",
) -> dict[str, Any]:
    """Create a modal view for resolving an incident.

    Args:
        incident_id: Incident ID
        incident_title: Incident title for display

    Returns:
        Slack modal view definition
    """
    return {
        "type": "modal",
        "callback_id": "resolve_modal_submit",
        "private_metadata": incident_id,
        "title": {
            "type": "plain_text",
            "text": "Resolve Incident",
            "emoji": True,
        },
        "submit": {
            "type": "plain_text",
            "text": "Resolve",
            "emoji": True,
        },
        "close": {
            "type": "plain_text",
            "text": "Cancel",
            "emoji": True,
        },
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Resolving incident:* `{incident_id}`\n{incident_title}",
                },
            },
            {"type": "divider"},
            {
                "type": "input",
                "block_id": "resolution_input",
                "element": {
                    "type": "plain_text_input",
                    "action_id": "resolution_text",
                    "multiline": True,
                    "placeholder": {
                        "type": "plain_text",
                        "text": "Describe what was done to resolve this incident...",
                    },
                },
                "label": {
                    "type": "plain_text",
                    "text": "Resolution Summary",
                    "emoji": True,
                },
            },
            {
                "type": "input",
                "block_id": "root_cause_input",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "root_cause_text",
                    "multiline": True,
                    "placeholder": {
                        "type": "plain_text",
                        "text": "What was the root cause? (optional)",
                    },
                },
                "label": {
                    "type": "plain_text",
                    "text": "Root Cause",
                    "emoji": True,
                },
            },
            {
                "type": "input",
                "block_id": "followup_input",
                "optional": True,
                "element": {
                    "type": "checkboxes",
                    "action_id": "followup_checkboxes",
                    "options": [
                        {
                            "text": {"type": "plain_text", "text": "Create postmortem"},
                            "value": "create_postmortem",
                        },
                        {
                            "text": {"type": "plain_text", "text": "Schedule follow-up review"},
                            "value": "schedule_review",
                        },
                        {
                            "text": {"type": "plain_text", "text": "Update runbook"},
                            "value": "update_runbook",
                        },
                    ],
                },
                "label": {
                    "type": "plain_text",
                    "text": "Follow-up Actions",
                    "emoji": True,
                },
            },
        ],
    }


def custom_remediation_modal(
    incident_id: str,
    available_actions: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Create a modal view for custom remediation actions.

    Args:
        incident_id: Incident ID
        available_actions: List of available remediation actions

    Returns:
        Slack modal view definition
    """
    # Default actions if none provided
    if not available_actions:
        available_actions = [
            {"text": "Restart Pod", "value": "restart_pod"},
            {"text": "Scale Up", "value": "scale_up"},
            {"text": "Rollback Deployment", "value": "rollback"},
            {"text": "Clear Queue", "value": "clear_queue"},
            {"text": "Flush Cache", "value": "flush_cache"},
            {"text": "Custom Command", "value": "custom"},
        ]

    action_options = [
        {
            "text": {"type": "plain_text", "text": action["text"]},
            "value": action["value"],
        }
        for action in available_actions
    ]

    return {
        "type": "modal",
        "callback_id": "custom_remediation_modal_submit",
        "private_metadata": incident_id,
        "title": {
            "type": "plain_text",
            "text": "Run Remediation",
            "emoji": True,
        },
        "submit": {
            "type": "plain_text",
            "text": "Execute",
            "emoji": True,
        },
        "close": {
            "type": "plain_text",
            "text": "Cancel",
            "emoji": True,
        },
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Run remediation for incident:* `{incident_id}`",
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": ":warning: Remediation actions will be executed immediately. Make sure you understand the impact.",
                    },
                ],
            },
            {"type": "divider"},
            {
                "type": "input",
                "block_id": "action_select",
                "element": {
                    "type": "static_select",
                    "action_id": "action_type",
                    "placeholder": {
                        "type": "plain_text",
                        "text": "Select an action",
                    },
                    "options": action_options,
                },
                "label": {
                    "type": "plain_text",
                    "text": "Remediation Action",
                    "emoji": True,
                },
            },
            {
                "type": "input",
                "block_id": "target_input",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "target_text",
                    "placeholder": {
                        "type": "plain_text",
                        "text": "e.g., pod name, deployment name",
                    },
                },
                "label": {
                    "type": "plain_text",
                    "text": "Target Resource (optional)",
                    "emoji": True,
                },
            },
            {
                "type": "input",
                "block_id": "namespace_input",
                "optional": True,
                "element": {
                    "type": "plain_text_input",
                    "action_id": "namespace_text",
                    "placeholder": {
                        "type": "plain_text",
                        "text": "e.g., production",
                    },
                },
                "label": {
                    "type": "plain_text",
                    "text": "Namespace (optional)",
                    "emoji": True,
                },
            },
            {
                "type": "input",
                "block_id": "reason_input",
                "element": {
                    "type": "plain_text_input",
                    "action_id": "reason_text",
                    "placeholder": {
                        "type": "plain_text",
                        "text": "Brief reason for this action",
                    },
                },
                "label": {
                    "type": "plain_text",
                    "text": "Reason",
                    "emoji": True,
                },
            },
            {
                "type": "input",
                "block_id": "confirmation_input",
                "element": {
                    "type": "checkboxes",
                    "action_id": "confirmation_checkbox",
                    "options": [
                        {
                            "text": {
                                "type": "plain_text",
                                "text": "I understand the impact of this action",
                            },
                            "value": "confirmed",
                        },
                    ],
                },
                "label": {
                    "type": "plain_text",
                    "text": "Confirmation",
                    "emoji": True,
                },
            },
        ],
    }


def escalation_modal(
    incident_id: str,
    incident_title: str = "",
    on_call_teams: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Create a modal view for escalating an incident.

    Args:
        incident_id: Incident ID
        incident_title: Incident title for display
        on_call_teams: List of on-call team options

    Returns:
        Slack modal view definition
    """
    if not on_call_teams:
        on_call_teams = [
            {"text": "Platform Engineering", "value": "platform"},
            {"text": "SRE Team", "value": "sre"},
            {"text": "Application Team", "value": "app"},
            {"text": "Security Team", "value": "security"},
            {"text": "Database Team", "value": "dba"},
        ]

    team_options = [
        {
            "text": {"type": "plain_text", "text": team["text"]},
            "value": team["value"],
        }
        for team in on_call_teams
    ]

    return {
        "type": "modal",
        "callback_id": "escalation_modal_submit",
        "private_metadata": incident_id,
        "title": {
            "type": "plain_text",
            "text": "Escalate Incident",
            "emoji": True,
        },
        "submit": {
            "type": "plain_text",
            "text": "Escalate",
            "emoji": True,
        },
        "close": {
            "type": "plain_text",
            "text": "Cancel",
            "emoji": True,
        },
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Escalating incident:* `{incident_id}`\n{incident_title}",
                },
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": ":pager: This will page the on-call engineer for the selected team.",
                    },
                ],
            },
            {"type": "divider"},
            {
                "type": "input",
                "block_id": "team_select",
                "element": {
                    "type": "static_select",
                    "action_id": "team_selection",
                    "placeholder": {
                        "type": "plain_text",
                        "text": "Select team to page",
                    },
                    "options": team_options,
                },
                "label": {
                    "type": "plain_text",
                    "text": "On-Call Team",
                    "emoji": True,
                },
            },
            {
                "type": "input",
                "block_id": "urgency_select",
                "element": {
                    "type": "static_select",
                    "action_id": "urgency_selection",
                    "initial_option": {
                        "text": {"type": "plain_text", "text": "High"},
                        "value": "high",
                    },
                    "options": [
                        {
                            "text": {"type": "plain_text", "text": "Critical"},
                            "value": "critical",
                        },
                        {
                            "text": {"type": "plain_text", "text": "High"},
                            "value": "high",
                        },
                        {
                            "text": {"type": "plain_text", "text": "Medium"},
                            "value": "medium",
                        },
                    ],
                },
                "label": {
                    "type": "plain_text",
                    "text": "Urgency",
                    "emoji": True,
                },
            },
            {
                "type": "input",
                "block_id": "message_input",
                "element": {
                    "type": "plain_text_input",
                    "action_id": "escalation_message",
                    "multiline": True,
                    "placeholder": {
                        "type": "plain_text",
                        "text": "Additional context for the on-call engineer...",
                    },
                },
                "label": {
                    "type": "plain_text",
                    "text": "Message",
                    "emoji": True,
                },
            },
        ],
    }
