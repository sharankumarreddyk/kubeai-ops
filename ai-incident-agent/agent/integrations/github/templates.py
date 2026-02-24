"""GitHub issue templates for incident management.

This module provides structured templates for creating GitHub issues
from KubeAI-Ops incidents, post-mortems, and bug reports.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class IssueType(str, Enum):
    """Type of GitHub issue to create."""

    INCIDENT = "incident"
    POST_MORTEM = "post_mortem"
    BUG_REPORT = "bug_report"
    FOLLOW_UP = "follow_up"


@dataclass
class TimelineEntry:
    """Entry in an incident timeline."""

    timestamp: datetime
    event: str
    actor: str = "system"
    details: str | None = None

    def to_markdown(self) -> str:
        """Convert timeline entry to markdown format."""
        time_str = self.timestamp.strftime("%Y-%m-%d %H:%M:%S UTC")
        actor_str = f" ({self.actor})" if self.actor != "system" else ""
        details_str = f"\n  - {self.details}" if self.details else ""
        return f"- **{time_str}**{actor_str}: {self.event}{details_str}"


@dataclass
class ActionItem:
    """Action item for post-mortem follow-up."""

    description: str
    owner: str | None = None
    priority: str = "medium"  # high, medium, low
    due_date: str | None = None
    status: str = "open"  # open, in_progress, completed

    def to_markdown(self) -> str:
        """Convert action item to markdown checkbox format."""
        checkbox = "- [x]" if self.status == "completed" else "- [ ]"
        priority_badge = f"**[{self.priority.upper()}]**"
        owner_str = f" @{self.owner}" if self.owner else ""
        due_str = f" (Due: {self.due_date})" if self.due_date else ""
        return f"{checkbox} {priority_badge} {self.description}{owner_str}{due_str}"


@dataclass
class IncidentReportData:
    """Data for incident report issue template."""

    incident_id: str
    title: str
    severity: str
    priority: str
    status: str
    description: str
    affected_services: list[str] = field(default_factory=list)
    affected_namespaces: list[str] = field(default_factory=list)
    root_cause: str | None = None
    root_cause_confidence: float | None = None
    remediation_action: str | None = None
    timeline: list[TimelineEntry] = field(default_factory=list)
    log_findings: list[str] = field(default_factory=list)
    related_alerts: list[dict[str, Any]] = field(default_factory=list)
    metrics_snapshot: dict[str, Any] = field(default_factory=dict)
    dashboard_url: str | None = None
    runbook_url: str | None = None
    environment: str = "production"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    labels: dict[str, str] = field(default_factory=dict)


@dataclass
class PostMortemData:
    """Data for post-mortem issue template."""

    incident_id: str
    title: str
    severity: str
    summary: str
    impact_summary: str
    duration_minutes: int
    affected_services: list[str] = field(default_factory=list)
    affected_users: int | None = None
    timeline: list[TimelineEntry] = field(default_factory=list)
    root_cause_analysis: str | None = None
    contributing_factors: list[str] = field(default_factory=list)
    what_went_well: list[str] = field(default_factory=list)
    what_went_wrong: list[str] = field(default_factory=list)
    action_items: list[ActionItem] = field(default_factory=list)
    lessons_learned: list[str] = field(default_factory=list)
    detection_time_minutes: int | None = None
    mitigation_time_minutes: int | None = None
    resolution_time_minutes: int | None = None
    incident_commander: str | None = None
    participants: list[str] = field(default_factory=list)
    related_incidents: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)


@dataclass
class BugReportData:
    """Data for bug report issue template."""

    title: str
    description: str
    incident_id: str | None = None
    severity: str = "medium"
    service: str | None = None
    namespace: str | None = None
    steps_to_reproduce: list[str] = field(default_factory=list)
    expected_behavior: str | None = None
    actual_behavior: str | None = None
    environment: str = "production"
    logs_excerpt: str | None = None
    stack_trace: str | None = None
    metrics_context: dict[str, Any] = field(default_factory=dict)
    related_commits: list[str] = field(default_factory=list)
    related_prs: list[str] = field(default_factory=list)


class IncidentReportTemplate:
    """Template for creating incident report GitHub issues."""

    @staticmethod
    def render(data: IncidentReportData) -> str:
        """Render the incident report template.

        Args:
            data: Incident report data

        Returns:
            Formatted markdown string for the issue body
        """
        severity_emoji = {
            "critical": "P1",
            "high": "P2",
            "warning": "P2",
            "medium": "P3",
            "low": "P4",
            "info": "P4",
        }

        priority_display = severity_emoji.get(data.severity.lower(), data.priority)

        sections = []

        # Header section
        sections.append(f"""## Incident Report

| Field | Value |
|-------|-------|
| **Incident ID** | `{data.incident_id}` |
| **Severity** | {data.severity.upper()} |
| **Priority** | {priority_display} |
| **Status** | {data.status} |
| **Environment** | {data.environment} |
| **Created** | {data.created_at.strftime('%Y-%m-%d %H:%M:%S UTC')} |
""")

        # Description
        sections.append(f"""## Description

{data.description}
""")

        # Affected Services
        if data.affected_services:
            services_list = "\n".join(f"- `{svc}`" for svc in data.affected_services)
            sections.append(f"""## Affected Services

{services_list}
""")

        # Affected Namespaces
        if data.affected_namespaces:
            namespaces_list = "\n".join(f"- `{ns}`" for ns in data.affected_namespaces)
            sections.append(f"""## Affected Namespaces

{namespaces_list}
""")

        # Root Cause Analysis
        if data.root_cause:
            confidence_str = ""
            if data.root_cause_confidence is not None:
                confidence_pct = int(data.root_cause_confidence * 100)
                confidence_str = f"\n\n**AI Confidence:** {confidence_pct}%"
            sections.append(f"""## Root Cause Analysis

{data.root_cause}{confidence_str}
""")

        # Remediation Action
        if data.remediation_action:
            sections.append(f"""## Remediation Action

{data.remediation_action}
""")

        # Timeline
        if data.timeline:
            timeline_entries = "\n".join(entry.to_markdown() for entry in data.timeline)
            sections.append(f"""## Timeline

{timeline_entries}
""")

        # Log Findings
        if data.log_findings:
            findings_list = "\n".join(f"- {finding}" for finding in data.log_findings)
            sections.append(f"""## Key Log Findings

{findings_list}
""")

        # Related Alerts
        if data.related_alerts:
            alerts_table = "| Alert | Severity | Status |\n|-------|----------|--------|\n"
            for alert in data.related_alerts[:10]:  # Limit to 10 alerts
                name = alert.get("name", "Unknown")
                sev = alert.get("severity", "info")
                status = alert.get("status", "unknown")
                alerts_table += f"| {name} | {sev} | {status} |\n"
            sections.append(f"""## Related Alerts

{alerts_table}
""")

        # Links
        links = []
        if data.dashboard_url:
            links.append(f"- [Dashboard]({data.dashboard_url})")
        if data.runbook_url:
            links.append(f"- [Runbook]({data.runbook_url})")

        if links:
            links_list = "\n".join(links)
            sections.append(f"""## Links

{links_list}
""")

        # Footer
        sections.append("""---
*This issue was automatically created by KubeAI-Ops AI Incident Agent*
""")

        return "\n".join(sections)

    @staticmethod
    def get_labels(data: IncidentReportData) -> list[str]:
        """Get labels for the incident report issue.

        Args:
            data: Incident report data

        Returns:
            List of label names
        """
        labels = ["incident", f"severity:{data.severity.lower()}"]

        # Add priority label
        if data.priority:
            labels.append(f"priority:{data.priority.lower()}")

        # Add service labels
        for service in data.affected_services[:3]:  # Limit to 3 services
            labels.append(f"service:{service}")

        # Add environment label
        if data.environment:
            labels.append(f"env:{data.environment}")

        # Add status label
        labels.append(f"status:{data.status.lower()}")

        return labels


class PostMortemTemplate:
    """Template for creating post-mortem GitHub issues."""

    @staticmethod
    def render(data: PostMortemData) -> str:
        """Render the post-mortem template.

        Args:
            data: Post-mortem data

        Returns:
            Formatted markdown string for the issue body
        """
        sections = []

        # Header
        sections.append(f"""## Post-Mortem: {data.title}

| Field | Value |
|-------|-------|
| **Incident ID** | `{data.incident_id}` |
| **Severity** | {data.severity.upper()} |
| **Duration** | {data.duration_minutes} minutes |
| **Affected Users** | {data.affected_users if data.affected_users else 'Unknown'} |
""")

        # Summary
        sections.append(f"""## Summary

{data.summary}
""")

        # Impact Summary
        sections.append(f"""## Impact

{data.impact_summary}
""")

        # Affected Services
        if data.affected_services:
            services_list = "\n".join(f"- `{svc}`" for svc in data.affected_services)
            sections.append(f"""## Affected Services

{services_list}
""")

        # Metrics
        metrics_section = """## Incident Metrics

| Metric | Value |
|--------|-------|
"""
        if data.detection_time_minutes is not None:
            metrics_section += f"| Time to Detect | {data.detection_time_minutes} min |\n"
        if data.mitigation_time_minutes is not None:
            metrics_section += f"| Time to Mitigate | {data.mitigation_time_minutes} min |\n"
        if data.resolution_time_minutes is not None:
            metrics_section += f"| Time to Resolve | {data.resolution_time_minutes} min |\n"
        metrics_section += f"| Total Duration | {data.duration_minutes} min |\n"

        sections.append(metrics_section)

        # Timeline
        if data.timeline:
            timeline_entries = "\n".join(entry.to_markdown() for entry in data.timeline)
            sections.append(f"""## Timeline

{timeline_entries}
""")

        # Root Cause Analysis
        if data.root_cause_analysis:
            sections.append(f"""## Root Cause Analysis

{data.root_cause_analysis}
""")

        # Contributing Factors
        if data.contributing_factors:
            factors_list = "\n".join(f"- {factor}" for factor in data.contributing_factors)
            sections.append(f"""## Contributing Factors

{factors_list}
""")

        # What Went Well
        if data.what_went_well:
            well_list = "\n".join(f"- {item}" for item in data.what_went_well)
            sections.append(f"""## What Went Well

{well_list}
""")

        # What Went Wrong
        if data.what_went_wrong:
            wrong_list = "\n".join(f"- {item}" for item in data.what_went_wrong)
            sections.append(f"""## What Went Wrong

{wrong_list}
""")

        # Action Items
        if data.action_items:
            action_items_list = "\n".join(item.to_markdown() for item in data.action_items)
            sections.append(f"""## Action Items

{action_items_list}
""")

        # Lessons Learned
        if data.lessons_learned:
            lessons_list = "\n".join(f"- {lesson}" for lesson in data.lessons_learned)
            sections.append(f"""## Lessons Learned

{lessons_list}
""")

        # Participants
        if data.participants or data.incident_commander:
            participants_section = "## Participants\n\n"
            if data.incident_commander:
                participants_section += f"**Incident Commander:** @{data.incident_commander}\n\n"
            if data.participants:
                participants_list = ", ".join(f"@{p}" for p in data.participants)
                participants_section += f"**Team:** {participants_list}\n"
            sections.append(participants_section)

        # Related Incidents
        if data.related_incidents:
            related_list = "\n".join(f"- #{inc}" for inc in data.related_incidents)
            sections.append(f"""## Related Incidents

{related_list}
""")

        # References
        if data.references:
            refs_list = "\n".join(f"- {ref}" for ref in data.references)
            sections.append(f"""## References

{refs_list}
""")

        # Footer
        sections.append("""---
*This post-mortem was generated by KubeAI-Ops AI Incident Agent*
""")

        return "\n".join(sections)

    @staticmethod
    def get_labels(data: PostMortemData) -> list[str]:
        """Get labels for the post-mortem issue.

        Args:
            data: Post-mortem data

        Returns:
            List of label names
        """
        labels = ["post-mortem", f"severity:{data.severity.lower()}"]

        # Add service labels
        for service in data.affected_services[:3]:
            labels.append(f"service:{service}")

        return labels


class BugReportTemplate:
    """Template for creating bug report GitHub issues."""

    @staticmethod
    def render(data: BugReportData) -> str:
        """Render the bug report template.

        Args:
            data: Bug report data

        Returns:
            Formatted markdown string for the issue body
        """
        sections = []

        # Header
        header = """## Bug Report

| Field | Value |
|-------|-------|
"""
        if data.incident_id:
            header += f"| **Related Incident** | `{data.incident_id}` |\n"
        header += f"| **Severity** | {data.severity.upper()} |\n"
        if data.service:
            header += f"| **Service** | `{data.service}` |\n"
        if data.namespace:
            header += f"| **Namespace** | `{data.namespace}` |\n"
        header += f"| **Environment** | {data.environment} |\n"

        sections.append(header)

        # Description
        sections.append(f"""## Description

{data.description}
""")

        # Steps to Reproduce
        if data.steps_to_reproduce:
            steps_list = "\n".join(
                f"{i+1}. {step}" for i, step in enumerate(data.steps_to_reproduce)
            )
            sections.append(f"""## Steps to Reproduce

{steps_list}
""")

        # Expected vs Actual Behavior
        if data.expected_behavior or data.actual_behavior:
            behavior_section = "## Behavior\n\n"
            if data.expected_behavior:
                behavior_section += f"**Expected:** {data.expected_behavior}\n\n"
            if data.actual_behavior:
                behavior_section += f"**Actual:** {data.actual_behavior}\n"
            sections.append(behavior_section)

        # Logs
        if data.logs_excerpt:
            sections.append(f"""## Relevant Logs

```
{data.logs_excerpt}
```
""")

        # Stack Trace
        if data.stack_trace:
            sections.append(f"""## Stack Trace

```
{data.stack_trace}
```
""")

        # Related Commits/PRs
        if data.related_commits or data.related_prs:
            related_section = "## Related Changes\n\n"
            if data.related_commits:
                commits_list = "\n".join(f"- {commit}" for commit in data.related_commits)
                related_section += f"**Commits:**\n{commits_list}\n\n"
            if data.related_prs:
                prs_list = "\n".join(f"- #{pr}" for pr in data.related_prs)
                related_section += f"**Pull Requests:**\n{prs_list}\n"
            sections.append(related_section)

        # Footer
        if data.incident_id:
            sections.append(f"""---
*This bug report was created from incident `{data.incident_id}` by KubeAI-Ops AI Incident Agent*
""")
        else:
            sections.append("""---
*This bug report was created by KubeAI-Ops AI Incident Agent*
""")

        return "\n".join(sections)

    @staticmethod
    def get_labels(data: BugReportData) -> list[str]:
        """Get labels for the bug report issue.

        Args:
            data: Bug report data

        Returns:
            List of label names
        """
        labels = ["bug", f"severity:{data.severity.lower()}"]

        if data.service:
            labels.append(f"service:{data.service}")

        if data.incident_id:
            labels.append("incident-related")

        return labels


class AIAnalysisCommentTemplate:
    """Template for AI analysis comments on issues."""

    @staticmethod
    def render(
        analysis_type: str,
        content: str,
        confidence: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Render an AI analysis comment.

        Args:
            analysis_type: Type of analysis (e.g., "Root Cause", "Impact Assessment")
            content: The analysis content
            confidence: Optional confidence score (0.0-1.0)
            metadata: Optional additional metadata

        Returns:
            Formatted markdown string for the comment
        """
        sections = []

        # Header with AI badge
        header = f"## AI Analysis: {analysis_type}\n"
        sections.append(header)

        # Confidence indicator
        if confidence is not None:
            confidence_pct = int(confidence * 100)
            confidence_bar = AIAnalysisCommentTemplate._build_confidence_bar(confidence)
            sections.append(f"**Confidence:** {confidence_bar} {confidence_pct}%\n")

        # Main content
        sections.append(f"\n{content}\n")

        # Metadata
        if metadata:
            metadata_items = []
            for key, value in metadata.items():
                if value is not None:
                    metadata_items.append(f"- **{key}:** {value}")
            if metadata_items:
                metadata_list = "\n".join(metadata_items)
                sections.append(f"""
### Additional Context

{metadata_list}
""")

        # Footer
        sections.append("""
---
*Analysis generated by KubeAI-Ops AI Agent*
""")

        return "\n".join(sections)

    @staticmethod
    def _build_confidence_bar(confidence: float) -> str:
        """Build a visual confidence bar using unicode characters.

        Args:
            confidence: Confidence score between 0.0 and 1.0

        Returns:
            Unicode progress bar string
        """
        filled = int(confidence * 10)
        empty = 10 - filled
        return "[" + "#" * filled + "-" * empty + "]"


class TemplateRenderer:
    """Unified template renderer for all issue types."""

    @staticmethod
    def render_incident(data: IncidentReportData) -> tuple[str, str, list[str]]:
        """Render an incident report.

        Args:
            data: Incident report data

        Returns:
            Tuple of (title, body, labels)
        """
        title = f"[Incident] [{data.severity.upper()}] {data.title}"
        body = IncidentReportTemplate.render(data)
        labels = IncidentReportTemplate.get_labels(data)
        return title, body, labels

    @staticmethod
    def render_post_mortem(data: PostMortemData) -> tuple[str, str, list[str]]:
        """Render a post-mortem.

        Args:
            data: Post-mortem data

        Returns:
            Tuple of (title, body, labels)
        """
        title = f"[Post-Mortem] {data.title}"
        body = PostMortemTemplate.render(data)
        labels = PostMortemTemplate.get_labels(data)
        return title, body, labels

    @staticmethod
    def render_bug_report(data: BugReportData) -> tuple[str, str, list[str]]:
        """Render a bug report.

        Args:
            data: Bug report data

        Returns:
            Tuple of (title, body, labels)
        """
        title = f"[Bug] {data.title}"
        body = BugReportTemplate.render(data)
        labels = BugReportTemplate.get_labels(data)
        return title, body, labels

    @staticmethod
    def render_ai_comment(
        analysis_type: str,
        content: str,
        confidence: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Render an AI analysis comment.

        Args:
            analysis_type: Type of analysis
            content: Analysis content
            confidence: Optional confidence score
            metadata: Optional metadata

        Returns:
            Formatted comment body
        """
        return AIAnalysisCommentTemplate.render(
            analysis_type, content, confidence, metadata
        )
