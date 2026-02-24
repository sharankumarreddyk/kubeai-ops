"""Adaptive Card builders for Microsoft Teams integration.

This module provides functions to build Adaptive Cards for various
incident management notifications and interactions.
"""

from typing import Any, Optional
from dataclasses import dataclass, field
from datetime import datetime

import structlog

logger = structlog.get_logger(__name__)


# Severity to color mapping for Adaptive Cards
SEVERITY_COLORS = {
    "critical": "attention",
    "high": "warning",
    "medium": "accent",
    "low": "good",
}

# Status emoji mapping
STATUS_EMOJIS = {
    "open": "🔴",
    "acknowledged": "🟡",
    "resolved": "🟢",
    "closed": "⚫",
}


@dataclass
class Incident:
    """Incident data structure for card building."""

    id: str
    title: str
    severity: str
    status: str
    service: str = ""
    namespace: str = ""
    description: str = ""
    alert_count: int = 0
    created_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    labels: dict[str, str] = field(default_factory=dict)


@dataclass
class Analysis:
    """AI analysis result structure."""

    summary: str
    root_cause: Optional[str] = None
    recommendation: Optional[str] = None
    confidence: float = 0.0
    evidence: list[str] = field(default_factory=list)


@dataclass
class ServiceStatus:
    """Service status structure."""

    name: str
    healthy: bool = True
    degraded: bool = False
    ready_pods: int = 0
    total_pods: int = 0


@dataclass
class ClusterStatus:
    """Cluster status structure."""

    healthy: bool = True
    services: list[ServiceStatus] = field(default_factory=list)
    node_count: int = 0
    pod_count: int = 0
    namespace_count: int = 0


@dataclass
class DiagnosisResult:
    """Diagnosis result structure."""

    status: str
    health_score: int
    confidence: float
    summary: str
    issues: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


def build_incident_card(incident: Incident, analysis: Optional[Analysis] = None) -> dict:
    """Build Adaptive Card for incident notification.

    Args:
        incident: Incident data
        analysis: Optional AI analysis result

    Returns:
        Adaptive Card JSON dictionary
    """
    severity_color = SEVERITY_COLORS.get(incident.severity.lower(), "default")
    status_emoji = STATUS_EMOJIS.get(incident.status.lower(), "⚪")

    # Build body elements
    body: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": f"🚨 {incident.title}",
            "weight": "bolder",
            "size": "large",
            "wrap": True,
        },
        {
            "type": "ColumnSet",
            "columns": [
                {
                    "type": "Column",
                    "width": "auto",
                    "items": [
                        {"type": "TextBlock", "text": "Service:", "weight": "bolder"},
                        {"type": "TextBlock", "text": "Severity:", "weight": "bolder"},
                        {"type": "TextBlock", "text": "Status:", "weight": "bolder"},
                        {"type": "TextBlock", "text": "Alerts:", "weight": "bolder"},
                    ],
                },
                {
                    "type": "Column",
                    "width": "stretch",
                    "items": [
                        {"type": "TextBlock", "text": incident.service or "N/A"},
                        {
                            "type": "TextBlock",
                            "text": incident.severity.upper(),
                            "color": severity_color,
                        },
                        {
                            "type": "TextBlock",
                            "text": f"{status_emoji} {incident.status}",
                        },
                        {"type": "TextBlock", "text": str(incident.alert_count)},
                    ],
                },
            ],
        },
    ]

    # Add description if available
    if incident.description:
        body.append(
            {
                "type": "TextBlock",
                "text": incident.description,
                "wrap": True,
                "isSubtle": True,
            }
        )

    # Add AI analysis if available
    if analysis:
        body.extend(_build_analysis_section(analysis))

    # Build actions
    actions: list[dict[str, Any]] = [
        {
            "type": "Action.Execute",
            "title": "Acknowledge",
            "verb": "acknowledge",
            "data": {"incident_id": incident.id},
        },
        {
            "type": "Action.Execute",
            "title": "Restart Pod",
            "verb": "restart_pod",
            "data": {"incident_id": incident.id},
        },
        {
            "type": "Action.Execute",
            "title": "Escalate",
            "verb": "escalate",
            "data": {"incident_id": incident.id},
        },
        {
            "type": "Action.Execute",
            "title": "View Details",
            "verb": "view_details",
            "data": {"incident_id": incident.id},
        },
    ]

    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
        "actions": actions,
    }

    return card


def _build_analysis_section(analysis: Analysis) -> list[dict[str, Any]]:
    """Build the AI analysis section for an Adaptive Card.

    Args:
        analysis: AI analysis result

    Returns:
        List of card body elements
    """
    section: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": "────────────────────────────────────────",
            "wrap": True,
            "isSubtle": True,
        },
        {
            "type": "TextBlock",
            "text": "🤖 AI Analysis",
            "weight": "bolder",
            "size": "medium",
        },
        {
            "type": "TextBlock",
            "text": analysis.summary,
            "wrap": True,
        },
    ]

    if analysis.root_cause:
        section.extend(
            [
                {
                    "type": "TextBlock",
                    "text": "🔍 Root Cause",
                    "weight": "bolder",
                },
                {
                    "type": "TextBlock",
                    "text": analysis.root_cause,
                    "wrap": True,
                },
            ]
        )

    if analysis.recommendation:
        section.extend(
            [
                {
                    "type": "TextBlock",
                    "text": "🔧 Recommendation",
                    "weight": "bolder",
                },
                {
                    "type": "TextBlock",
                    "text": analysis.recommendation,
                    "wrap": True,
                },
            ]
        )

    section.append(
        {
            "type": "FactSet",
            "facts": [
                {"title": "Confidence", "value": f"{analysis.confidence * 100:.0f}%"},
            ],
        }
    )

    return section


def build_status_card(status: ClusterStatus) -> dict:
    """Build Adaptive Card for cluster status.

    Args:
        status: Cluster status data

    Returns:
        Adaptive Card JSON dictionary
    """
    # Build service status items
    services_items: list[dict[str, Any]] = []
    for service in status.services:
        if service.healthy:
            emoji = "✅"
        elif service.degraded:
            emoji = "⚠️"
        else:
            emoji = "❌"

        services_items.append(
            {
                "type": "ColumnSet",
                "columns": [
                    {
                        "type": "Column",
                        "width": "auto",
                        "items": [{"type": "TextBlock", "text": emoji}],
                    },
                    {
                        "type": "Column",
                        "width": "stretch",
                        "items": [{"type": "TextBlock", "text": service.name}],
                    },
                    {
                        "type": "Column",
                        "width": "auto",
                        "items": [
                            {
                                "type": "TextBlock",
                                "text": f"{service.ready_pods}/{service.total_pods}",
                            }
                        ],
                    },
                ],
            }
        )

    # Overall status
    overall_status = "✅ Healthy" if status.healthy else "⚠️ Degraded"
    overall_color = "good" if status.healthy else "warning"

    body: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": "📊 Cluster Status",
            "weight": "bolder",
            "size": "large",
        },
        {
            "type": "TextBlock",
            "text": f"Overall: {overall_status}",
            "color": overall_color,
        },
        {
            "type": "FactSet",
            "facts": [
                {"title": "Nodes", "value": str(status.node_count)},
                {"title": "Pods", "value": str(status.pod_count)},
                {"title": "Namespaces", "value": str(status.namespace_count)},
            ],
        },
        {
            "type": "TextBlock",
            "text": "────────────────────────────────────────",
            "wrap": True,
            "isSubtle": True,
        },
        {
            "type": "TextBlock",
            "text": "Services",
            "weight": "bolder",
            "size": "medium",
        },
    ]

    body.extend(services_items)

    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
        "actions": [
            {
                "type": "Action.Execute",
                "title": "🔄 Refresh",
                "verb": "refresh_status",
            }
        ],
    }

    return card


def build_diagnosis_card(service: str, analysis: DiagnosisResult) -> dict:
    """Build Adaptive Card for AI diagnosis results.

    Args:
        service: Service name
        analysis: Diagnosis result

    Returns:
        Adaptive Card JSON dictionary
    """
    # Determine health color
    if analysis.health_score >= 90:
        health_color = "good"
    elif analysis.health_score >= 70:
        health_color = "accent"
    elif analysis.health_score >= 50:
        health_color = "warning"
    else:
        health_color = "attention"

    body: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": f"🔍 Diagnosis: {service}",
            "weight": "bolder",
            "size": "large",
        },
        {
            "type": "FactSet",
            "facts": [
                {"title": "Status", "value": analysis.status},
                {"title": "Health", "value": f"{analysis.health_score}%"},
                {"title": "Confidence", "value": f"{analysis.confidence * 100:.0f}%"},
            ],
        },
        {
            "type": "TextBlock",
            "text": "────────────────────────────────────────",
            "wrap": True,
            "isSubtle": True,
        },
        {
            "type": "TextBlock",
            "text": "📋 Findings",
            "weight": "bolder",
        },
        {
            "type": "TextBlock",
            "text": analysis.summary,
            "wrap": True,
        },
    ]

    # Add issues if any
    if analysis.issues:
        body.append(
            {
                "type": "TextBlock",
                "text": "⚠️ Issues Found",
                "weight": "bolder",
            }
        )
        for issue in analysis.issues:
            body.append(
                {
                    "type": "TextBlock",
                    "text": f"• {issue}",
                    "wrap": True,
                }
            )

    # Add recommendations if any
    if analysis.recommendations:
        body.append(
            {
                "type": "TextBlock",
                "text": "💡 Recommendations",
                "weight": "bolder",
            }
        )
        for rec in analysis.recommendations:
            body.append(
                {
                    "type": "TextBlock",
                    "text": f"• {rec}",
                    "wrap": True,
                }
            )

    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
        "actions": [
            {
                "type": "Action.Execute",
                "title": "🔄 Refresh Diagnosis",
                "verb": "refresh_diagnosis",
                "data": {"service": service},
            },
        ],
    }

    return card


def build_help_card() -> dict:
    """Build Adaptive Card for help message.

    Returns:
        Adaptive Card JSON dictionary
    """
    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            {
                "type": "TextBlock",
                "text": "🤖 KubeAI-Ops Bot",
                "weight": "bolder",
                "size": "large",
            },
            {
                "type": "TextBlock",
                "text": "AI-powered incident management for Kubernetes",
                "wrap": True,
                "isSubtle": True,
            },
            {
                "type": "TextBlock",
                "text": "────────────────────────────────────────",
                "wrap": True,
                "isSubtle": True,
            },
            {
                "type": "TextBlock",
                "text": "📝 Available Commands",
                "weight": "bolder",
                "size": "medium",
            },
            {
                "type": "FactSet",
                "facts": [
                    {
                        "title": "status",
                        "value": "Show cluster status overview",
                    },
                    {
                        "title": "incidents",
                        "value": "List active incidents",
                    },
                    {
                        "title": "incidents --status open",
                        "value": "Filter incidents by status",
                    },
                    {
                        "title": "diagnose <service>",
                        "value": "AI diagnosis for a service",
                    },
                    {
                        "title": "acknowledge <id>",
                        "value": "Acknowledge an incident",
                    },
                    {
                        "title": "escalate <id>",
                        "value": "Escalate an incident",
                    },
                    {
                        "title": "help",
                        "value": "Show this help message",
                    },
                ],
            },
            {
                "type": "TextBlock",
                "text": "────────────────────────────────────────",
                "wrap": True,
                "isSubtle": True,
            },
            {
                "type": "TextBlock",
                "text": "💡 Tip: You can also use the action buttons on incident cards for quick actions.",
                "wrap": True,
                "isSubtle": True,
            },
        ],
        "actions": [
            {
                "type": "Action.Execute",
                "title": "📊 Show Status",
                "verb": "show_status",
            },
            {
                "type": "Action.Execute",
                "title": "📋 List Incidents",
                "verb": "list_incidents",
            },
        ],
    }

    return card


def build_incidents_list_card(incidents: list[Incident]) -> dict:
    """Build Adaptive Card for incidents list.

    Args:
        incidents: List of incidents

    Returns:
        Adaptive Card JSON dictionary
    """
    body: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": "📋 Active Incidents",
            "weight": "bolder",
            "size": "large",
        },
    ]

    if not incidents:
        body.append(
            {
                "type": "TextBlock",
                "text": "✅ No active incidents. All systems operational!",
                "wrap": True,
                "color": "good",
            }
        )
    else:
        body.append(
            {
                "type": "TextBlock",
                "text": f"Found {len(incidents)} active incident(s)",
                "isSubtle": True,
            }
        )

        for incident in incidents:
            severity_color = SEVERITY_COLORS.get(incident.severity.lower(), "default")
            status_emoji = STATUS_EMOJIS.get(incident.status.lower(), "⚪")

            body.append(
                {
                    "type": "Container",
                    "style": "emphasis",
                    "items": [
                        {
                            "type": "ColumnSet",
                            "columns": [
                                {
                                    "type": "Column",
                                    "width": "stretch",
                                    "items": [
                                        {
                                            "type": "TextBlock",
                                            "text": incident.title,
                                            "weight": "bolder",
                                            "wrap": True,
                                        },
                                        {
                                            "type": "TextBlock",
                                            "text": f"Service: {incident.service or 'N/A'}",
                                            "isSubtle": True,
                                            "spacing": "none",
                                        },
                                    ],
                                },
                                {
                                    "type": "Column",
                                    "width": "auto",
                                    "items": [
                                        {
                                            "type": "TextBlock",
                                            "text": incident.severity.upper(),
                                            "color": severity_color,
                                            "weight": "bolder",
                                        },
                                        {
                                            "type": "TextBlock",
                                            "text": f"{status_emoji} {incident.status}",
                                            "spacing": "none",
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                    "selectAction": {
                        "type": "Action.Execute",
                        "verb": "view_incident",
                        "data": {"incident_id": incident.id},
                    },
                }
            )

    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
        "actions": [
            {
                "type": "Action.Execute",
                "title": "🔄 Refresh",
                "verb": "list_incidents",
            },
        ],
    }

    return card


def build_remediation_card(
    incident_id: str,
    action: str,
    success: bool,
    message: str,
    details: Optional[dict[str, Any]] = None,
) -> dict:
    """Build Adaptive Card for remediation result.

    Args:
        incident_id: Related incident ID
        action: Remediation action name
        success: Whether remediation was successful
        message: Result message
        details: Optional additional details

    Returns:
        Adaptive Card JSON dictionary
    """
    status_icon = "✅" if success else "❌"
    status_color = "good" if success else "attention"

    body: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": f"{status_icon} Remediation: {action}",
            "weight": "bolder",
            "size": "large",
            "color": status_color,
        },
        {
            "type": "FactSet",
            "facts": [
                {"title": "Incident", "value": incident_id},
                {"title": "Status", "value": "Success" if success else "Failed"},
            ],
        },
        {
            "type": "TextBlock",
            "text": message,
            "wrap": True,
        },
    ]

    if details:
        body.append(
            {
                "type": "TextBlock",
                "text": "Details",
                "weight": "bolder",
            }
        )
        facts = [{"title": k, "value": str(v)} for k, v in details.items()]
        body.append({"type": "FactSet", "facts": facts})

    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
        "actions": [
            {
                "type": "Action.Execute",
                "title": "View Incident",
                "verb": "view_incident",
                "data": {"incident_id": incident_id},
            },
        ],
    }

    return card
