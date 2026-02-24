"""Message formatting utilities for Microsoft Teams integration.

This module provides functions to format text messages for Teams,
used for simple responses and error messages.
"""

from typing import Any, Optional
from datetime import datetime

import structlog

logger = structlog.get_logger(__name__)


# Severity emoji mapping
SEVERITY_EMOJIS = {
    "critical": "🔴",
    "high": "🟠",
    "medium": "🟡",
    "low": "🟢",
}

# Status emoji mapping
STATUS_EMOJIS = {
    "open": "🔴",
    "acknowledged": "🟡",
    "investigating": "🔵",
    "resolved": "🟢",
    "closed": "⚫",
}


def format_incident_notification(
    incident_id: str,
    title: str,
    severity: str,
    status: str,
    service: Optional[str] = None,
    description: Optional[str] = None,
    alert_count: int = 0,
) -> str:
    """Format an incident notification as plain text.

    Args:
        incident_id: Incident ID
        title: Incident title
        severity: Incident severity
        status: Incident status
        service: Optional affected service
        description: Optional description
        alert_count: Number of alerts

    Returns:
        Formatted notification string
    """
    severity_emoji = SEVERITY_EMOJIS.get(severity.lower(), "⚪")
    status_emoji = STATUS_EMOJIS.get(status.lower(), "⚪")

    lines = [
        f"🚨 **Incident Alert** | {incident_id}",
        f"",
        f"**{title}**",
        f"",
        f"Severity: {severity_emoji} {severity.upper()}",
        f"Status: {status_emoji} {status}",
    ]

    if service:
        lines.append(f"Service: {service}")

    if alert_count > 0:
        lines.append(f"Alerts: {alert_count}")

    if description:
        lines.append(f"")
        lines.append(f"_{description}_")

    return "\n".join(lines)


def format_status_message(
    healthy: bool,
    node_count: int = 0,
    pod_count: int = 0,
    services: Optional[list[dict[str, Any]]] = None,
) -> str:
    """Format cluster status as plain text.

    Args:
        healthy: Overall cluster health
        node_count: Number of nodes
        pod_count: Number of pods
        services: Optional list of service statuses

    Returns:
        Formatted status string
    """
    status_icon = "✅" if healthy else "⚠️"
    status_text = "Healthy" if healthy else "Degraded"

    lines = [
        f"📊 **Cluster Status**",
        f"",
        f"Overall: {status_icon} {status_text}",
        f"Nodes: {node_count}",
        f"Pods: {pod_count}",
    ]

    if services:
        lines.append(f"")
        lines.append("**Services:**")
        for service in services:
            name = service.get("name", "unknown")
            healthy = service.get("healthy", True)
            degraded = service.get("degraded", False)
            ready = service.get("ready_pods", 0)
            total = service.get("total_pods", 0)

            if healthy:
                emoji = "✅"
            elif degraded:
                emoji = "⚠️"
            else:
                emoji = "❌"

            lines.append(f"  {emoji} {name} ({ready}/{total})")

    return "\n".join(lines)


def format_diagnosis_message(
    service: str,
    status: str,
    health_score: int,
    summary: str,
    issues: Optional[list[str]] = None,
    recommendations: Optional[list[str]] = None,
    confidence: float = 0.0,
) -> str:
    """Format diagnosis result as plain text.

    Args:
        service: Service name
        status: Service status
        health_score: Health score (0-100)
        summary: Analysis summary
        issues: Optional list of issues
        recommendations: Optional list of recommendations
        confidence: AI confidence score (0-1)

    Returns:
        Formatted diagnosis string
    """
    # Determine health emoji
    if health_score >= 90:
        health_emoji = "🟢"
    elif health_score >= 70:
        health_emoji = "🟡"
    elif health_score >= 50:
        health_emoji = "🟠"
    else:
        health_emoji = "🔴"

    lines = [
        f"🔍 **Diagnosis: {service}**",
        f"",
        f"Status: {status}",
        f"Health: {health_emoji} {health_score}%",
        f"Confidence: {confidence * 100:.0f}%",
        f"",
        f"**Summary:**",
        f"_{summary}_",
    ]

    if issues:
        lines.append(f"")
        lines.append("**Issues:**")
        for issue in issues:
            lines.append(f"  • {issue}")

    if recommendations:
        lines.append(f"")
        lines.append("**Recommendations:**")
        for rec in recommendations:
            lines.append(f"  • {rec}")

    return "\n".join(lines)


def format_error_message(error: str) -> str:
    """Format an error message.

    Args:
        error: Error message

    Returns:
        Formatted error string
    """
    return f"❌ **Error:** {error}"


def format_success_message(message: str) -> str:
    """Format a success message.

    Args:
        message: Success message

    Returns:
        Formatted success string
    """
    return f"✅ {message}"


def format_warning_message(message: str) -> str:
    """Format a warning message.

    Args:
        message: Warning message

    Returns:
        Formatted warning string
    """
    return f"⚠️ **Warning:** {message}"


def format_info_message(message: str) -> str:
    """Format an info message.

    Args:
        message: Info message

    Returns:
        Formatted info string
    """
    return f"ℹ️ {message}"


def format_help_message() -> str:
    """Format the help message.

    Returns:
        Formatted help string
    """
    lines = [
        "🤖 **KubeAI-Ops Bot**",
        "",
        "AI-powered incident management for Kubernetes",
        "",
        "**Available Commands:**",
        "",
        "• `status` - Show cluster status overview",
        "• `incidents` - List active incidents",
        "• `incidents --status open` - Filter incidents by status",
        "• `diagnose <service>` - AI diagnosis for a service",
        "• `acknowledge <id>` - Acknowledge an incident",
        "• `escalate <id>` - Escalate an incident",
        "• `help` - Show this help message",
        "",
        "_Tip: Use the action buttons on cards for quick actions._",
    ]
    return "\n".join(lines)


def format_incidents_list(incidents: list[dict[str, Any]]) -> str:
    """Format incidents list as plain text.

    Args:
        incidents: List of incident dictionaries

    Returns:
        Formatted incidents list string
    """
    if not incidents:
        return "✅ No active incidents. All systems operational!"

    lines = [
        f"📋 **Active Incidents** ({len(incidents)})",
        "",
    ]

    for incident in incidents:
        incident_id = incident.get("id", "unknown")
        title = incident.get("title", "Unknown")
        severity = incident.get("severity", "unknown")
        status = incident.get("status", "unknown")
        service = incident.get("service", "N/A")

        severity_emoji = SEVERITY_EMOJIS.get(severity.lower(), "⚪")
        status_emoji = STATUS_EMOJIS.get(status.lower(), "⚪")

        lines.append(f"**{incident_id}** | {severity_emoji} {severity.upper()}")
        lines.append(f"  {title}")
        lines.append(f"  Service: {service} | {status_emoji} {status}")
        lines.append("")

    return "\n".join(lines)


def format_remediation_result(
    action: str,
    success: bool,
    message: str,
    incident_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> str:
    """Format remediation result as plain text.

    Args:
        action: Remediation action name
        success: Whether action was successful
        message: Result message
        incident_id: Optional incident ID
        details: Optional additional details

    Returns:
        Formatted remediation result string
    """
    status_icon = "✅" if success else "❌"
    status_text = "Success" if success else "Failed"

    lines = [
        f"{status_icon} **Remediation: {action}**",
        f"",
        f"Status: {status_text}",
    ]

    if incident_id:
        lines.append(f"Incident: {incident_id}")

    lines.append(f"")
    lines.append(message)

    if details:
        lines.append(f"")
        lines.append("**Details:**")
        for key, value in details.items():
            lines.append(f"  • {key}: {value}")

    return "\n".join(lines)


def format_timestamp(dt: Optional[datetime] = None) -> str:
    """Format a datetime for display.

    Args:
        dt: Datetime to format (default: now)

    Returns:
        Formatted timestamp string
    """
    if dt is None:
        dt = datetime.utcnow()

    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")


def truncate_text(text: str, max_length: int = 100) -> str:
    """Truncate text to a maximum length.

    Args:
        text: Text to truncate
        max_length: Maximum length

    Returns:
        Truncated text with ellipsis if needed
    """
    if len(text) <= max_length:
        return text
    return text[: max_length - 3] + "..."
