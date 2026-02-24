"""Block Kit message formatters for Slack notifications."""

from datetime import datetime, timezone
from typing import Any

from ..base import AnalysisResult, IncidentNotification, RemediationResult


# Severity emoji mapping
SEVERITY_EMOJI = {
    "critical": ":red_circle:",
    "high": ":large_orange_circle:",
    "medium": ":large_yellow_circle:",
    "low": ":large_blue_circle:",
    "info": ":white_circle:",
}

# Status emoji mapping
STATUS_EMOJI = {
    "open": ":warning:",
    "investigating": ":mag:",
    "mitigating": ":hammer_and_wrench:",
    "resolved": ":white_check_mark:",
    "acknowledged": ":eyes:",
}


def format_incident_notification(
    incident: IncidentNotification,
    analysis: AnalysisResult | None = None,
) -> list[dict[str, Any]]:
    """Format an incident notification as Block Kit blocks.

    Args:
        incident: Incident data
        analysis: Optional AI analysis result

    Returns:
        List of Block Kit blocks
    """
    severity_emoji = SEVERITY_EMOJI.get(incident.severity.lower(), ":grey_question:")
    status_emoji = STATUS_EMOJI.get(incident.status.lower(), ":grey_question:")

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f":rotating_light: {incident.title}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Service:*\n{incident.service or 'Unknown'}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Severity:*\n{severity_emoji} {incident.severity.upper()}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Status:*\n{status_emoji} {incident.status.capitalize()}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Alerts:*\n{incident.alert_count}",
                },
            ],
        },
    ]

    # Add namespace if available
    if incident.namespace:
        blocks.append({
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Namespace:*\n`{incident.namespace}`",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Incident ID:*\n`{incident.id}`",
                },
            ],
        })

    # Add description
    if incident.description:
        blocks.extend([
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Description:*\n{incident.description[:500]}",
                },
            },
        ])

    # Add AI analysis if available
    if analysis:
        blocks.extend([
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*:robot_face: AI Analysis:*\n{analysis.summary}",
                },
            },
        ])

        if analysis.recommendation:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*:wrench: Recommended Action:*\n{analysis.recommendation}",
                },
            })

    # Add action buttons
    blocks.append({
        "type": "actions",
        "block_id": f"incident_actions_{incident.id}",
        "elements": [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":white_check_mark: Acknowledge", "emoji": True},
                "action_id": "action_acknowledge",
                "value": incident.id,
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":arrows_counterclockwise: Restart Pod", "emoji": True},
                "action_id": "action_restart_pod",
                "value": incident.id,
                "style": "primary",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":arrow_up: Escalate", "emoji": True},
                "action_id": "action_escalate",
                "value": incident.id,
                "style": "danger",
            },
        ],
    })

    # Add secondary actions
    blocks.append({
        "type": "actions",
        "block_id": f"incident_actions_secondary_{incident.id}",
        "elements": [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":page_facing_up: View Logs", "emoji": True},
                "action_id": "action_view_logs",
                "value": incident.id,
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":memo: Add Note", "emoji": True},
                "action_id": "action_add_note",
                "value": incident.id,
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":white_check_mark: Resolve", "emoji": True},
                "action_id": "action_resolve",
                "value": incident.id,
            },
        ],
    })

    # Add timestamp footer
    timestamp = incident.created_at or datetime.now(timezone.utc)
    blocks.append({
        "type": "context",
        "elements": [
            {
                "type": "mrkdwn",
                "text": f"Created at <!date^{int(timestamp.timestamp())}^{{date_short}} {{time}}|{timestamp.isoformat()}>",
            },
        ],
    })

    return blocks


def format_status_response(
    status: dict[str, Any],
    namespace: str | None = None,
) -> list[dict[str, Any]]:
    """Format cluster status response as Block Kit blocks.

    Args:
        status: Cluster status data
        namespace: Optional namespace filter

    Returns:
        List of Block Kit blocks
    """
    title = f"Cluster Status - {namespace}" if namespace else "Cluster Status"
    health_emoji = ":large_green_circle:" if status.get("healthy", False) else ":red_circle:"

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f":kubernetes: {title}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Health:*\n{health_emoji} {status.get('health_status', 'Unknown')}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Open Incidents:*\n{status.get('open_incidents', 0)}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Active Alerts:*\n{status.get('active_alerts', 0)}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Services Affected:*\n{status.get('affected_services', 0)}",
                },
            ],
        },
    ]

    # Add resource usage if available
    if "resources" in status:
        resources = status["resources"]
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*Resource Usage:*\n"
                    f":chart_with_upwards_trend: CPU: {resources.get('cpu_percent', 0):.1f}%\n"
                    f":floppy_disk: Memory: {resources.get('memory_percent', 0):.1f}%\n"
                    f":file_folder: Storage: {resources.get('storage_percent', 0):.1f}%"
                ),
            },
        })

    # Add recent incidents
    if "recent_incidents" in status and status["recent_incidents"]:
        incident_lines = []
        for inc in status["recent_incidents"][:5]:
            severity_emoji = SEVERITY_EMOJI.get(inc.get("severity", "").lower(), "")
            incident_lines.append(
                f"{severity_emoji} `{inc['id']}` - {inc['title'][:50]}"
            )
        blocks.extend([
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Recent Incidents:*\n" + "\n".join(incident_lines),
                },
            },
        ])

    # Add timestamp
    blocks.append({
        "type": "context",
        "elements": [
            {
                "type": "mrkdwn",
                "text": f"Last updated: <!date^{int(datetime.now(timezone.utc).timestamp())}^{{date_short}} {{time}}|now>",
            },
        ],
    })

    return blocks


def format_diagnosis_result(
    service: str,
    analysis: AnalysisResult,
) -> list[dict[str, Any]]:
    """Format AI diagnosis result as Block Kit blocks.

    Args:
        service: Service name
        analysis: AI analysis result

    Returns:
        List of Block Kit blocks
    """
    confidence_bar = _build_confidence_bar(analysis.confidence)

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f":mag: Diagnosis: {service}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*:robot_face: AI Analysis Summary:*\n{analysis.summary}",
            },
        },
    ]

    # Add root cause if available
    if analysis.root_cause:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*:dart: Root Cause:*\n{analysis.root_cause}\n\n"
                    f"*Confidence:* {confidence_bar} {int(analysis.confidence * 100)}%"
                ),
            },
        })

    # Add recommendation
    if analysis.recommendation:
        blocks.extend([
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*:wrench: Recommended Action:*\n{analysis.recommendation}",
                },
            },
        ])

    # Add evidence if available
    if analysis.evidence:
        evidence_text = "\n".join([f"- {e}" for e in analysis.evidence[:5]])
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*:clipboard: Evidence:*\n{evidence_text}",
            },
        })

    # Add related incidents if available
    if analysis.related_incidents:
        related = ", ".join([f"`{i}`" for i in analysis.related_incidents[:3]])
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f":link: Related incidents: {related}",
                },
            ],
        })

    return blocks


def format_incident_list(
    incidents: list[IncidentNotification],
    title: str = "Active Incidents",
) -> list[dict[str, Any]]:
    """Format a list of incidents as Block Kit blocks.

    Args:
        incidents: List of incidents
        title: Section title

    Returns:
        List of Block Kit blocks
    """
    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f":rotating_light: {title}",
                "emoji": True,
            },
        },
    ]

    if not incidents:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": ":tada: No active incidents! All systems operational.",
            },
        })
        return blocks

    # Create table header
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": "*ID* | *Severity* | *Service* | *Status* | *Age*",
        },
    })

    # Add each incident
    for incident in incidents[:10]:  # Limit to 10
        severity_emoji = SEVERITY_EMOJI.get(incident.severity.lower(), "")
        status_emoji = STATUS_EMOJI.get(incident.status.lower(), "")

        # Calculate age
        if incident.created_at:
            age = datetime.now(timezone.utc) - incident.created_at
            if age.days > 0:
                age_str = f"{age.days}d"
            elif age.seconds >= 3600:
                age_str = f"{age.seconds // 3600}h"
            else:
                age_str = f"{age.seconds // 60}m"
        else:
            age_str = "?"

        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"`{incident.id}` | {severity_emoji} {incident.severity} | "
                    f"{incident.service or 'N/A'} | {status_emoji} {incident.status} | {age_str}"
                ),
            },
            "accessory": {
                "type": "button",
                "text": {"type": "plain_text", "text": "Details", "emoji": True},
                "action_id": "action_view_incident",
                "value": incident.id,
            },
        })

    # Add summary footer
    total = len(incidents)
    if total > 10:
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Showing 10 of {total} incidents. Use `/kubeai incidents <id>` for details.",
                },
            ],
        })

    return blocks


def format_incident_details(
    incident: IncidentNotification,
    timeline: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Format detailed incident view as Block Kit blocks.

    Args:
        incident: Incident data
        timeline: Optional timeline events

    Returns:
        List of Block Kit blocks
    """
    severity_emoji = SEVERITY_EMOJI.get(incident.severity.lower(), "")
    status_emoji = STATUS_EMOJI.get(incident.status.lower(), "")

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"Incident: {incident.id}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*{incident.title}*",
            },
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Severity:*\n{severity_emoji} {incident.severity.upper()}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Status:*\n{status_emoji} {incident.status.capitalize()}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Service:*\n{incident.service or 'Unknown'}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Namespace:*\n{incident.namespace or 'N/A'}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Alert Count:*\n{incident.alert_count}",
                },
            ],
        },
    ]

    # Add description
    if incident.description:
        blocks.extend([
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Description:*\n{incident.description}",
                },
            },
        ])

    # Add root cause if available
    if incident.root_cause:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Root Cause:*\n{incident.root_cause}",
            },
        })

    # Add recommended action if available
    if incident.recommended_action:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Recommended Action:*\n{incident.recommended_action}",
            },
        })

    # Add affected services
    if incident.affected_services:
        services = ", ".join([f"`{s}`" for s in incident.affected_services[:5]])
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Affected Services:*\n{services}",
            },
        })

    # Add timeline if available
    if timeline:
        blocks.extend([
            {"type": "divider"},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*Timeline:*",
                },
            },
        ])
        for event in timeline[:5]:
            timestamp = event.get("timestamp", "")
            if isinstance(timestamp, datetime):
                timestamp = timestamp.strftime("%H:%M:%S")
            blocks.append({
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"`{timestamp}` - {event.get('description', '')}",
                    },
                ],
            })

    # Add action buttons
    blocks.append({
        "type": "actions",
        "elements": [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":white_check_mark: Acknowledge", "emoji": True},
                "action_id": "action_acknowledge",
                "value": incident.id,
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":page_facing_up: View Logs", "emoji": True},
                "action_id": "action_view_logs",
                "value": incident.id,
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": ":white_check_mark: Resolve", "emoji": True},
                "action_id": "action_resolve",
                "value": incident.id,
                "style": "primary",
            },
        ],
    })

    return blocks


def format_remediation_result(
    incident: IncidentNotification,
    result: RemediationResult,
) -> list[dict[str, Any]]:
    """Format remediation result as Block Kit blocks.

    Args:
        incident: Related incident
        result: Remediation result

    Returns:
        List of Block Kit blocks
    """
    emoji = ":white_check_mark:" if result.success else ":x:"
    status = "Successful" if result.success else "Failed"

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{emoji} Remediation {status}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Action:*\n{result.action}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Incident:*\n`{incident.id}`",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Duration:*\n{result.duration_seconds:.2f}s",
                },
            ],
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Result:*\n{result.message}",
            },
        },
    ]

    # Add details if available
    if result.details:
        details_text = "\n".join([f"- {k}: {v}" for k, v in list(result.details.items())[:5]])
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Details:*\n{details_text}",
            },
        })

    return blocks


def format_help() -> list[dict[str, Any]]:
    """Format help message as Block Kit blocks.

    Returns:
        List of Block Kit blocks
    """
    return [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": ":robot_face: KubeAI-Ops Commands",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "*Available Commands:*",
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    "`/kubeai status` - Show cluster health summary\n"
                    "`/kubeai status <namespace>` - Show namespace health\n"
                    "`/kubeai incidents` - List active incidents\n"
                    "`/kubeai incidents <id>` - Show incident details\n"
                    "`/kubeai diagnose <service>` - Run AI diagnosis on service\n"
                    "`/kubeai runbooks` - List available runbooks\n"
                    "`/kubeai help` - Show this help message"
                ),
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "*Interactive Actions:*",
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    "- Click *Acknowledge* to take ownership of an incident\n"
                    "- Click *Restart Pod* to restart the affected pod\n"
                    "- Click *Escalate* to page on-call engineer\n"
                    "- Click *View Logs* to see recent logs\n"
                    "- Click *Add Note* to add context to an incident\n"
                    "- Click *Resolve* to mark an incident resolved"
                ),
            },
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": ":bulb: For more information, visit the documentation or mention <@kubeai> in any channel.",
                },
            ],
        },
    ]


def format_runbooks_list(
    runbooks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Format runbooks list as Block Kit blocks.

    Args:
        runbooks: List of runbook data

    Returns:
        List of Block Kit blocks
    """
    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": ":blue_book: Available Runbooks",
                "emoji": True,
            },
        },
    ]

    if not runbooks:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "No runbooks available.",
            },
        })
        return blocks

    for runbook in runbooks[:10]:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*{runbook.get('name', 'Unnamed')}*\n"
                    f"{runbook.get('description', 'No description')}"
                ),
            },
            "accessory": {
                "type": "button",
                "text": {"type": "plain_text", "text": "View", "emoji": True},
                "url": runbook.get("url", "#"),
                "action_id": "action_view_runbook",
            },
        })

    return blocks


def format_error(
    message: str,
    suggestion: str | None = None,
) -> list[dict[str, Any]]:
    """Format an error message as Block Kit blocks.

    Args:
        message: Error message
        suggestion: Optional suggestion for fixing the error

    Returns:
        List of Block Kit blocks
    """
    blocks: list[dict[str, Any]] = [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f":x: *Error:* {message}",
            },
        },
    ]

    if suggestion:
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f":bulb: {suggestion}",
                },
            ],
        })

    return blocks


def _build_confidence_bar(confidence: float) -> str:
    """Build a visual confidence bar.

    Args:
        confidence: Confidence value (0.0 to 1.0)

    Returns:
        Emoji-based confidence bar
    """
    filled = int(confidence * 5)
    empty = 5 - filled
    return ":large_green_square:" * filled + ":white_large_square:" * empty
