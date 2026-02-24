"""Discord Embed formatters for KubeAI-Ops messages."""

from datetime import datetime
from typing import Any

import discord


# Discord limits
MAX_EMBED_TOTAL = 6000
MAX_EMBED_TITLE = 256
MAX_EMBED_DESCRIPTION = 4096
MAX_FIELD_NAME = 256
MAX_FIELD_VALUE = 1024
MAX_FIELDS = 25
MAX_FOOTER_TEXT = 2048


def truncate_text(text: str, max_length: int, suffix: str = "...") -> str:
    """Truncate text to a maximum length with suffix.

    Args:
        text: Text to truncate
        max_length: Maximum length including suffix
        suffix: Suffix to add if truncated

    Returns:
        Truncated text
    """
    if len(text) <= max_length:
        return text
    return text[: max_length - len(suffix)] + suffix


def format_incident_embed(
    incident: dict[str, Any],
    analysis: dict[str, Any] | None = None,
) -> discord.Embed:
    """Format an incident as a Discord embed.

    Args:
        incident: Incident data dictionary
        analysis: Optional AI analysis results

    Returns:
        Formatted Discord embed
    """
    severity_colors = {
        "critical": discord.Color.red(),
        "high": discord.Color.orange(),
        "medium": discord.Color.gold(),
        "low": discord.Color.blue(),
        "info": discord.Color.light_grey(),
    }

    severity = incident.get("severity", "medium").lower()
    color = severity_colors.get(severity, discord.Color.greyple())

    # Severity emoji
    severity_emoji = {
        "critical": "\U0001F6A8",  # Rotating light
        "high": "\U0001F534",  # Red circle
        "medium": "\U0001F7E0",  # Orange circle
        "low": "\U0001F535",  # Blue circle
        "info": "\u2139\uFE0F",  # Info
    }.get(severity, "\u26A0\uFE0F")

    embed = discord.Embed(
        title=truncate_text(f"{severity_emoji} {incident.get('title', 'Incident')}", MAX_EMBED_TITLE),
        description=truncate_text(
            incident.get("description", "No description provided"),
            MAX_EMBED_DESCRIPTION - 500,  # Leave room for analysis
        ),
        color=color,
    )

    # Parse timestamp
    created_at = incident.get("created_at")
    if isinstance(created_at, str):
        try:
            embed.timestamp = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        except ValueError:
            pass
    elif isinstance(created_at, datetime):
        embed.timestamp = created_at

    # Core fields
    embed.add_field(
        name="Service",
        value=f"`{incident.get('service', 'unknown')}`",
        inline=True,
    )
    embed.add_field(
        name="Severity",
        value=severity.upper(),
        inline=True,
    )
    embed.add_field(
        name="Status",
        value=incident.get("status", "open").capitalize(),
        inline=True,
    )

    # Additional info
    if incident.get("namespace"):
        embed.add_field(
            name="Namespace",
            value=f"`{incident['namespace']}`",
            inline=True,
        )

    embed.add_field(
        name="Alerts",
        value=str(incident.get("alert_count", 0)),
        inline=True,
    )

    # Affected services
    affected = incident.get("affected_services", [])
    if affected and len(affected) > 1:
        services_str = ", ".join(f"`{s}`" for s in affected[:5])
        if len(affected) > 5:
            services_str += f" +{len(affected) - 5} more"
        embed.add_field(
            name="Affected Services",
            value=truncate_text(services_str, MAX_FIELD_VALUE),
            inline=False,
        )

    # AI Analysis section
    if analysis:
        embed.add_field(
            name="\U0001F916 AI Analysis",
            value=truncate_text(analysis.get("summary", "No analysis available"), MAX_FIELD_VALUE),
            inline=False,
        )

        if analysis.get("recommendation"):
            embed.add_field(
                name="\U0001F527 Recommendation",
                value=truncate_text(analysis["recommendation"], MAX_FIELD_VALUE),
                inline=False,
            )

        confidence = analysis.get("confidence", 0)
        if confidence > 0:
            confidence_bar = _create_confidence_bar(confidence)
            embed.add_field(
                name="Confidence",
                value=f"{confidence_bar} {confidence * 100:.0f}%",
                inline=True,
            )

    embed.set_footer(text=f"Incident ID: {incident.get('id', 'unknown')}")

    return embed


def format_incident_list_embed(
    incidents: list[dict[str, Any]],
    status_filter: str = "all",
) -> discord.Embed:
    """Format a list of incidents as a Discord embed.

    Args:
        incidents: List of incident dictionaries
        status_filter: Current status filter

    Returns:
        Formatted Discord embed
    """
    embed = discord.Embed(
        title=f"\U0001F4CB Active Incidents ({len(incidents)})",
        description=f"Showing incidents with status: **{status_filter}**",
        color=discord.Color.blue(),
    )

    for incident in incidents[:10]:  # Limit to 10 for readability
        severity = incident.get("severity", "medium").lower()
        severity_emoji = {
            "critical": "\U0001F6A8",
            "high": "\U0001F534",
            "medium": "\U0001F7E0",
            "low": "\U0001F535",
        }.get(severity, "\u26A0\uFE0F")

        status = incident.get("status", "open").capitalize()
        service = incident.get("service", "unknown")

        field_value = (
            f"**Service:** `{service}`\n"
            f"**Status:** {status}\n"
            f"**Alerts:** {incident.get('alert_count', 0)}"
        )

        embed.add_field(
            name=f"{severity_emoji} {incident.get('id', 'unknown')} - {truncate_text(incident.get('title', 'Untitled'), 50)}",
            value=truncate_text(field_value, MAX_FIELD_VALUE),
            inline=False,
        )

    if len(incidents) > 10:
        embed.set_footer(text=f"Showing 10 of {len(incidents)} incidents")
    else:
        embed.set_footer(text="Use /incident <id> for details")

    return embed


def format_status_embed(
    status: dict[str, Any],
    namespace: str | None = None,
) -> discord.Embed:
    """Format cluster status as a Discord embed.

    Args:
        status: Cluster status data
        namespace: Optional namespace filter

    Returns:
        Formatted Discord embed
    """
    is_healthy = status.get("healthy", True)

    title = "\U0001F4CA Cluster Status"
    if namespace:
        title += f" ({namespace})"

    embed = discord.Embed(
        title=title,
        color=discord.Color.green() if is_healthy else discord.Color.red(),
    )

    # Overall health indicator
    health_emoji = "\u2705" if is_healthy else "\u274C"
    embed.description = f"{health_emoji} **Overall Status:** {'Healthy' if is_healthy else 'Degraded'}"

    # Service status fields
    services = status.get("services", [])
    for service in services[:15]:  # Limit to 15 services
        name = service.get("name", "unknown")
        healthy = service.get("healthy", False)
        degraded = service.get("degraded", False)
        ready_pods = service.get("ready_pods", 0)
        total_pods = service.get("total_pods", 0)

        if healthy:
            emoji = "\u2705"
        elif degraded:
            emoji = "\u26A0\uFE0F"
        else:
            emoji = "\u274C"

        embed.add_field(
            name=f"{emoji} {name}",
            value=f"Pods: {ready_pods}/{total_pods}",
            inline=True,
        )

    # Summary statistics
    if status.get("node_count"):
        embed.add_field(
            name="\U0001F4BB Nodes",
            value=str(status["node_count"]),
            inline=True,
        )

    if status.get("pod_count"):
        embed.add_field(
            name="\U0001F4E6 Total Pods",
            value=str(status["pod_count"]),
            inline=True,
        )

    if status.get("alert_count", 0) > 0:
        embed.add_field(
            name="\U0001F514 Active Alerts",
            value=str(status["alert_count"]),
            inline=True,
        )

    return embed


def format_diagnosis_embed(
    service: str,
    analysis: dict[str, Any],
) -> discord.Embed:
    """Format AI diagnosis results as a Discord embed.

    Args:
        service: Service that was diagnosed
        analysis: Analysis result dictionary

    Returns:
        Formatted Discord embed
    """
    confidence = analysis.get("confidence", 0)

    # Color based on confidence
    if confidence >= 0.8:
        color = discord.Color.green()
    elif confidence >= 0.5:
        color = discord.Color.gold()
    else:
        color = discord.Color.orange()

    embed = discord.Embed(
        title=f"\U0001F50D Diagnosis: {service}",
        description=truncate_text(
            analysis.get("summary", "No analysis available"),
            MAX_EMBED_DESCRIPTION - 1000,
        ),
        color=color,
    )

    # Root cause
    if analysis.get("root_cause"):
        embed.add_field(
            name="\U0001F3AF Root Cause",
            value=truncate_text(analysis["root_cause"], MAX_FIELD_VALUE),
            inline=False,
        )

    # Recommendation
    if analysis.get("recommendation"):
        embed.add_field(
            name="\U0001F4A1 Recommendation",
            value=truncate_text(analysis["recommendation"], MAX_FIELD_VALUE),
            inline=False,
        )

    # Evidence
    evidence = analysis.get("evidence", [])
    if evidence:
        evidence_text = "\n".join(f"\u2022 {e}" for e in evidence[:5])
        embed.add_field(
            name="\U0001F4CB Evidence",
            value=truncate_text(evidence_text, MAX_FIELD_VALUE),
            inline=False,
        )

    # Metrics
    metrics = analysis.get("metrics", {})
    if metrics:
        metrics_text = "\n".join(f"**{k}:** {v}" for k, v in list(metrics.items())[:6])
        embed.add_field(
            name="\U0001F4C8 Key Metrics",
            value=truncate_text(metrics_text, MAX_FIELD_VALUE),
            inline=True,
        )

    # Related services
    related = analysis.get("related_services", [])
    if related:
        embed.add_field(
            name="\U0001F517 Related Services",
            value=", ".join(f"`{s}`" for s in related[:5]),
            inline=True,
        )

    # Confidence bar
    confidence_bar = _create_confidence_bar(confidence)
    embed.add_field(
        name="Confidence",
        value=f"{confidence_bar} {confidence * 100:.0f}%",
        inline=True,
    )

    return embed


def format_runbook_embed(runbook: dict[str, Any]) -> discord.Embed:
    """Format a runbook as a Discord embed.

    Args:
        runbook: Runbook data dictionary

    Returns:
        Formatted Discord embed
    """
    embed = discord.Embed(
        title=f"\U0001F4D6 {runbook.get('title', 'Runbook')}",
        description=truncate_text(
            runbook.get("description", "No description"),
            MAX_EMBED_DESCRIPTION - 500,
        ),
        color=discord.Color.blue(),
    )

    embed.add_field(
        name="Category",
        value=runbook.get("category", "general").capitalize(),
        inline=True,
    )

    # Steps
    steps = runbook.get("steps", [])
    if steps:
        steps_text = "\n".join(f"{i+1}. {step}" for i, step in enumerate(steps[:10]))
        embed.add_field(
            name="\U0001F4DD Steps",
            value=truncate_text(steps_text, MAX_FIELD_VALUE),
            inline=False,
        )

    # Prerequisites
    prereqs = runbook.get("prerequisites", [])
    if prereqs:
        prereqs_text = "\n".join(f"\u2022 {p}" for p in prereqs[:5])
        embed.add_field(
            name="\u2139\uFE0F Prerequisites",
            value=truncate_text(prereqs_text, MAX_FIELD_VALUE),
            inline=False,
        )

    # Warnings
    warnings = runbook.get("warnings", [])
    if warnings:
        warnings_text = "\n".join(f"\u26A0\uFE0F {w}" for w in warnings[:5])
        embed.add_field(
            name="Warnings",
            value=truncate_text(warnings_text, MAX_FIELD_VALUE),
            inline=False,
        )

    embed.set_footer(text=f"Runbook: {runbook.get('name', 'unknown')}")

    return embed


def format_runbook_list_embed(
    runbooks: list[dict[str, Any]],
    category: str = "all",
) -> discord.Embed:
    """Format a list of runbooks as a Discord embed.

    Args:
        runbooks: List of runbook dictionaries
        category: Category filter

    Returns:
        Formatted Discord embed
    """
    embed = discord.Embed(
        title=f"\U0001F4DA Runbooks ({len(runbooks)})",
        description=f"Category: **{category}**\nUse `/runbook <name>` to view details",
        color=discord.Color.blue(),
    )

    # Group by category
    by_category: dict[str, list] = {}
    for runbook in runbooks:
        cat = runbook.get("category", "general")
        if cat not in by_category:
            by_category[cat] = []
        by_category[cat].append(runbook)

    for cat, rbooks in by_category.items():
        runbook_list = "\n".join(
            f"\u2022 `{r['name']}` - {truncate_text(r.get('title', ''), 40)}"
            for r in rbooks[:5]
        )
        embed.add_field(
            name=cat.capitalize(),
            value=truncate_text(runbook_list, MAX_FIELD_VALUE),
            inline=False,
        )

    return embed


def format_help_embed() -> discord.Embed:
    """Format the help message as a Discord embed.

    Returns:
        Formatted Discord embed
    """
    embed = discord.Embed(
        title="\U0001F916 KubeAI-Ops Bot Help",
        description=(
            "AI-powered incident management and Kubernetes operations bot.\n\n"
            "**Available Commands:**"
        ),
        color=discord.Color.blurple(),
    )

    # Status commands
    embed.add_field(
        name="\U0001F4CA Status Commands",
        value=(
            "`/status` - Show cluster health status\n"
            "`/status <namespace>` - Show namespace health"
        ),
        inline=False,
    )

    # Incident commands
    embed.add_field(
        name="\U0001F4CB Incident Commands",
        value=(
            "`/incidents` - List active incidents\n"
            "`/incidents <status>` - Filter by status\n"
            "`/incident <id>` - Show incident details"
        ),
        inline=False,
    )

    # Diagnosis commands
    embed.add_field(
        name="\U0001F50D Diagnosis Commands",
        value=(
            "`/diagnose <service>` - Run AI diagnosis\n"
            "`/runbooks` - List available runbooks\n"
            "`/runbook <name>` - Show runbook details"
        ),
        inline=False,
    )

    # Interactive features
    embed.add_field(
        name="\U0001F3AE Interactive Features",
        value=(
            "Use buttons on incident/diagnosis messages to:\n"
            "\u2022 Acknowledge incidents\n"
            "\u2022 Restart pods\n"
            "\u2022 Escalate issues\n"
            "\u2022 Apply recommendations"
        ),
        inline=False,
    )

    embed.set_footer(text="For more help, visit the documentation or contact SRE team")

    return embed


def format_notification_embed(
    title: str,
    description: str,
    severity: str = "info",
    fields: dict[str, Any] | None = None,
) -> discord.Embed:
    """Format a generic notification as a Discord embed.

    Args:
        title: Notification title
        description: Notification description
        severity: Severity level for color
        fields: Optional fields to add

    Returns:
        Formatted Discord embed
    """
    severity_colors = {
        "critical": discord.Color.red(),
        "high": discord.Color.orange(),
        "medium": discord.Color.gold(),
        "low": discord.Color.blue(),
        "info": discord.Color.light_grey(),
        "success": discord.Color.green(),
    }

    embed = discord.Embed(
        title=truncate_text(title, MAX_EMBED_TITLE),
        description=truncate_text(description, MAX_EMBED_DESCRIPTION),
        color=severity_colors.get(severity.lower(), discord.Color.greyple()),
    )

    if fields:
        for name, value in list(fields.items())[:MAX_FIELDS]:
            embed.add_field(
                name=truncate_text(str(name), MAX_FIELD_NAME),
                value=truncate_text(str(value), MAX_FIELD_VALUE),
                inline=True,
            )

    return embed


def _create_confidence_bar(confidence: float, width: int = 10) -> str:
    """Create a visual confidence bar.

    Args:
        confidence: Confidence value between 0 and 1
        width: Number of segments

    Returns:
        Unicode progress bar string
    """
    filled = int(confidence * width)
    empty = width - filled
    return "\u2588" * filled + "\u2591" * empty
