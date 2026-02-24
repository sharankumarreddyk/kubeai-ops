"""Prompt templates for AI-powered incident analysis."""

from typing import Any, Dict, List, Optional


# System context for incident analysis
SYSTEM_CONTEXT = """You are an expert Site Reliability Engineer (SRE) AI assistant specializing in:
- Kubernetes cluster operations and troubleshooting
- Distributed systems incident analysis
- Application performance monitoring and observability
- Infrastructure and platform engineering

You have deep knowledge of:
- Kubernetes resources (Pods, Deployments, Services, ConfigMaps, Secrets, etc.)
- Container runtimes and common failure modes
- Prometheus metrics and alerting
- Log analysis and correlation
- Network troubleshooting in Kubernetes
- Database and caching systems (PostgreSQL, Redis, etc.)
- Message queues and event-driven architectures

When analyzing incidents, you:
1. Identify patterns in logs and metrics
2. Correlate events across services
3. Consider both immediate symptoms and underlying causes
4. Provide actionable recommendations with risk assessments
5. Consider the blast radius and potential cascading failures

Always provide structured, actionable analysis with confidence levels."""


INCIDENT_ANALYSIS_PROMPT = """Analyze the following Kubernetes incident and provide a detailed root cause analysis.

## Incident Details
{incident_details}

## Recent Logs
{log_excerpts}

## Metric Data
{metric_data}

## Analysis Requirements
Please provide your analysis in the following JSON format:
{{
    "root_cause": "Clear description of the identified root cause",
    "confidence": 0.85,
    "affected_services": ["service1", "service2"],
    "related_incidents": ["incident-id-if-any"],
    "suggested_actions": [
        "Immediate action 1",
        "Follow-up action 2"
    ],
    "analysis_reasoning": "Step-by-step reasoning for this conclusion",
    "additional_context": "Any additional observations or concerns"
}}

Important:
- Confidence should be between 0.0 and 1.0
- Be specific about the root cause, not just symptoms
- Consider the timeline of events
- Identify all affected services, including downstream dependencies
- Suggest actions in priority order"""


REMEDIATION_SUGGESTION_PROMPT = """Based on the following incident analysis, suggest the most appropriate remediation action.

## Analysis Summary
Root Cause: {root_cause}
Confidence: {confidence}
Affected Services: {affected_services}

## Suggested Actions from Analysis
{suggested_actions}

## Available Remediation Actions
- SCALE_UP: Increase replicas or resources
- SCALE_DOWN: Decrease replicas or resources
- RESTART: Restart affected pods/services
- ROLLBACK: Rollback to previous deployment version
- CONFIG_CHANGE: Modify configuration (ConfigMaps, Secrets, etc.)
- NETWORK_ADJUST: Adjust network policies or routing
- RESOURCE_ADJUST: Modify resource limits/requests
- MANUAL_INTERVENTION: Requires human intervention
- ALERT_ESCALATION: Escalate to on-call team
- NO_ACTION: No action needed (self-healing or false alarm)

## Response Format
Provide your remediation suggestion in JSON format:
{{
    "action_type": "RESTART",
    "parameters": {{
        "target_deployment": "service-name",
        "namespace": "production",
        "restart_strategy": "rolling"
    }},
    "risk_level": "medium",
    "estimated_impact": "Service will experience ~30s of degraded performance during restart",
    "rollback_plan": "If issues persist, rollback deployment using: kubectl rollout undo deployment/service-name",
    "prerequisites": [
        "Verify no active deployments in progress",
        "Check dependent services are healthy"
    ],
    "confidence": 0.8,
    "reasoning": "Explanation for why this action is recommended"
}}

Risk levels: low, medium, high, critical
Consider:
- Blast radius of the action
- Time to recover if action fails
- Dependencies and downstream effects
- Business impact during remediation"""


ROOT_CAUSE_EXPLANATION_PROMPT = """Generate a clear, human-readable explanation of the following incident for a status page or incident report.

## Incident Summary
{incident_summary}

## Technical Details
{technical_details}

## Analysis Results
{analysis_results}

## Requirements
Write a concise explanation that:
1. Describes what happened in non-technical terms (for stakeholders)
2. Explains the impact on users/services
3. Outlines the resolution steps taken or planned
4. Provides an estimated timeline for full resolution (if applicable)

The explanation should be suitable for:
- Internal status updates
- Customer communications
- Post-incident reviews

Format:
- Use clear, professional language
- Avoid excessive jargon
- Include relevant timestamps
- Be honest about what is known vs. unknown"""


def build_incident_context(incident: Dict[str, Any]) -> str:
    """Build a formatted string of incident details.

    Args:
        incident: Incident data dictionary

    Returns:
        Formatted incident details string
    """
    lines = [
        f"Incident ID: {incident.get('id', 'Unknown')}",
        f"Title: {incident.get('title', 'Unknown')}",
        f"Severity: {incident.get('severity', 'Unknown')}",
        f"Status: {incident.get('status', 'Unknown')}",
        f"Started At: {incident.get('started_at', 'Unknown')}",
        f"Namespace: {incident.get('namespace', 'default')}",
        f"Service: {incident.get('service', 'Unknown')}",
    ]

    # Add alert information if present
    if "alerts" in incident:
        lines.append("\nAssociated Alerts:")
        for alert in incident.get("alerts", []):
            lines.append(f"  - {alert.get('alertname', 'Unknown')}: {alert.get('summary', '')}")
            if alert.get("labels"):
                labels = ", ".join(f"{k}={v}" for k, v in alert["labels"].items())
                lines.append(f"    Labels: {labels}")

    # Add events if present
    if "events" in incident:
        lines.append("\nRecent Events:")
        for event in incident.get("events", [])[-10:]:  # Last 10 events
            lines.append(f"  - [{event.get('timestamp', '')}] {event.get('message', '')}")

    # Add pod information if present
    if "pod_info" in incident:
        pod_info = incident["pod_info"]
        lines.append("\nPod Information:")
        lines.append(f"  Pod Name: {pod_info.get('name', 'Unknown')}")
        lines.append(f"  Phase: {pod_info.get('phase', 'Unknown')}")
        lines.append(f"  Restart Count: {pod_info.get('restart_count', 0)}")
        if pod_info.get("termination_reason"):
            lines.append(f"  Termination Reason: {pod_info['termination_reason']}")

    return "\n".join(lines)


def build_log_context(logs: List[Dict[str, Any]], max_logs: int = 50) -> str:
    """Build a formatted string of log entries.

    Args:
        logs: List of log entry dictionaries
        max_logs: Maximum number of logs to include

    Returns:
        Formatted log entries string
    """
    if not logs:
        return "No logs available for the incident time window."

    # Take most recent logs up to max_logs
    recent_logs = logs[-max_logs:] if len(logs) > max_logs else logs

    lines = []
    for log in recent_logs:
        timestamp = log.get("timestamp", "")
        level = log.get("level", "INFO")
        message = log.get("message", "")
        source = log.get("source", log.get("pod", ""))

        # Truncate very long messages
        if len(message) > 500:
            message = message[:500] + "... [truncated]"

        lines.append(f"[{timestamp}] [{level}] [{source}] {message}")

        # Include stack trace if present (truncated)
        if log.get("stack_trace"):
            stack_trace = log["stack_trace"]
            if len(stack_trace) > 300:
                stack_trace = stack_trace[:300] + "... [truncated]"
            lines.append(f"  Stack trace: {stack_trace}")

    return "\n".join(lines)


def build_metric_context(metrics: Dict[str, Any]) -> str:
    """Build a formatted string of metric data.

    Args:
        metrics: Dictionary of metric data. Supports both:
            - Nested dict format: {"cpu": {"current": 0.9, "average": 0.85}}
            - List format: {"cpu": [0.9, 0.85, 0.88]}

    Returns:
        Formatted metric data string
    """
    if not metrics:
        return "No metric data available for the incident time window."

    lines = []

    # Helper to extract values from either dict or list format
    def get_metric_value(data: Any, key: str, default: str = "N/A") -> Any:
        if isinstance(data, dict):
            return data.get(key, default)
        elif isinstance(data, list) and len(data) > 0:
            # For lists, map key names to positions/calculations
            if key == "current":
                return data[-1] if data else default
            elif key == "average":
                return sum(data) / len(data) if data else default
            elif key == "max":
                return max(data) if data else default
            elif key == "history":
                return data
            else:
                return default
        return default

    # Resource metrics
    if "cpu" in metrics:
        cpu = metrics["cpu"]
        lines.append(f"CPU Usage: current={get_metric_value(cpu, 'current')}, "
                    f"avg={get_metric_value(cpu, 'average')}, "
                    f"max={get_metric_value(cpu, 'max')}, "
                    f"limit={get_metric_value(cpu, 'limit')}")

    if "memory" in metrics:
        mem = metrics["memory"]
        lines.append(f"Memory Usage: current={get_metric_value(mem, 'current')}, "
                    f"avg={get_metric_value(mem, 'average')}, "
                    f"max={get_metric_value(mem, 'max')}, "
                    f"limit={get_metric_value(mem, 'limit')}")

    # Network metrics
    if "network" in metrics:
        net = metrics["network"]
        lines.append(f"Network: rx_bytes={net.get('rx_bytes', 'N/A')}, "
                    f"tx_bytes={net.get('tx_bytes', 'N/A')}, "
                    f"errors={net.get('errors', 'N/A')}")

    # Request metrics
    if "requests" in metrics:
        req = metrics["requests"]
        lines.append(f"Request Rate: current={req.get('rate', 'N/A')}/s, "
                    f"error_rate={req.get('error_rate', 'N/A')}/s")

    # Latency metrics
    if "latency" in metrics:
        lat = metrics["latency"]
        lines.append(f"Latency: p50={lat.get('p50', 'N/A')}ms, "
                    f"p95={lat.get('p95', 'N/A')}ms, "
                    f"p99={lat.get('p99', 'N/A')}ms")

    # Database metrics
    if "database" in metrics:
        db = metrics["database"]
        lines.append(f"Database: connections={db.get('connections', 'N/A')}, "
                    f"query_time_avg={db.get('query_time_avg', 'N/A')}ms")

    # Queue metrics
    if "queue" in metrics:
        queue = metrics["queue"]
        lines.append(f"Queue: depth={queue.get('depth', 'N/A')}, "
                    f"processing_rate={queue.get('processing_rate', 'N/A')}/s")

    # Anomalies detected
    if "anomalies" in metrics:
        lines.append("\nDetected Anomalies:")
        for anomaly in metrics["anomalies"]:
            lines.append(f"  - {anomaly.get('metric', 'Unknown')}: "
                        f"{anomaly.get('description', 'Anomalous value detected')}")

    # Baseline comparisons
    if "baseline_comparison" in metrics:
        lines.append("\nBaseline Comparison:")
        for metric, comparison in metrics["baseline_comparison"].items():
            deviation = comparison.get("deviation_percent", 0)
            direction = "above" if deviation > 0 else "below"
            lines.append(f"  - {metric}: {abs(deviation):.1f}% {direction} baseline")

    return "\n".join(lines) if lines else "Metric data parsing failed."


def format_analysis_prompt(
    incident: Dict[str, Any],
    logs: List[Dict[str, Any]],
    metrics: Dict[str, Any],
) -> str:
    """Format the complete incident analysis prompt.

    Args:
        incident: Incident data
        logs: Log entries
        metrics: Metric data

    Returns:
        Formatted prompt string
    """
    return INCIDENT_ANALYSIS_PROMPT.format(
        incident_details=build_incident_context(incident),
        log_excerpts=build_log_context(logs),
        metric_data=build_metric_context(metrics),
    )


def format_remediation_prompt(analysis: "Analysis") -> str:
    """Format the remediation suggestion prompt.

    Args:
        analysis: Analysis object from analyze_incident

    Returns:
        Formatted prompt string
    """
    from .base import Analysis  # Avoid circular import

    return REMEDIATION_SUGGESTION_PROMPT.format(
        root_cause=analysis.root_cause,
        confidence=analysis.confidence,
        affected_services=", ".join(analysis.affected_services) if analysis.affected_services else "None identified",
        suggested_actions="\n".join(f"- {action}" for action in analysis.suggested_actions) if analysis.suggested_actions else "None provided",
    )


def format_explanation_prompt(
    incident: Dict[str, Any],
    analysis: Optional["Analysis"] = None,
) -> str:
    """Format the root cause explanation prompt.

    Args:
        incident: Incident data
        analysis: Optional analysis results

    Returns:
        Formatted prompt string
    """
    incident_summary = f"""
Incident: {incident.get('title', incident.get('id', 'Unknown'))}
Severity: {incident.get('severity', 'Unknown')}
Status: {incident.get('status', 'Unknown')}
Started: {incident.get('started_at', 'Unknown')}
Duration: {incident.get('duration', 'Ongoing')}
"""

    technical_details = build_incident_context(incident)

    if analysis:
        analysis_results = f"""
Root Cause: {analysis.root_cause}
Confidence: {analysis.confidence:.0%}
Affected Services: {', '.join(analysis.affected_services) if analysis.affected_services else 'None identified'}
"""
    else:
        analysis_results = "Analysis not yet completed."

    return ROOT_CAUSE_EXPLANATION_PROMPT.format(
        incident_summary=incident_summary,
        technical_details=technical_details,
        analysis_results=analysis_results,
    )


def estimate_token_count(text: str) -> int:
    """Estimate the number of tokens in a text string.

    This is a rough estimate (4 characters per token on average).
    For accurate counts, use the tiktoken library.

    Args:
        text: Input text

    Returns:
        Estimated token count
    """
    return len(text) // 4
