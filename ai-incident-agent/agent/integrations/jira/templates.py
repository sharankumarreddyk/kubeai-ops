"""Issue templates for Jira integration.

This module provides template definitions for creating different types of Jira issues
from KubeAI-Ops incidents, including post-mortems, bug reports, and follow-up tasks.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class IssueTemplateType(str, Enum):
    """Types of issue templates available."""

    POST_MORTEM = "post_mortem"
    BUG = "bug"
    FOLLOW_UP_TASK = "follow_up_task"
    INCIDENT = "incident"
    IMPROVEMENT = "improvement"


class IssuePriority(str, Enum):
    """Jira issue priority levels."""

    HIGHEST = "Highest"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    LOWEST = "Lowest"


@dataclass
class TimelineEntry:
    """Entry in an incident timeline for post-mortem documentation."""

    timestamp: datetime
    event: str
    actor: str = "system"
    details: str = ""

    def to_jira_format(self) -> str:
        """Format the timeline entry for Jira description."""
        time_str = self.timestamp.strftime("%Y-%m-%d %H:%M:%S UTC")
        entry = f"| {time_str} | {self.event} | {self.actor} |"
        if self.details:
            entry += f"\n|| Details || {self.details} ||"
        return entry


@dataclass
class ActionItem:
    """Action item for post-mortem or follow-up."""

    title: str
    description: str
    assignee: str | None = None
    due_date: datetime | None = None
    priority: IssuePriority = IssuePriority.MEDIUM
    labels: list[str] = field(default_factory=list)

    def to_jira_format(self) -> str:
        """Format action item for Jira description."""
        lines = [f"* *{self.title}*"]
        lines.append(f"  ** Description: {self.description}")
        if self.assignee:
            lines.append(f"  ** Assignee: [~{self.assignee}]")
        if self.due_date:
            lines.append(f"  ** Due: {self.due_date.strftime('%Y-%m-%d')}")
        lines.append(f"  ** Priority: {self.priority.value}")
        return "\n".join(lines)


class IssueTemplate(BaseModel):
    """Base template for Jira issues."""

    template_type: IssueTemplateType
    project_key: str
    issue_type: str
    summary: str
    description: str
    priority: IssuePriority = IssuePriority.MEDIUM
    labels: list[str] = Field(default_factory=list)
    components: list[str] = Field(default_factory=list)
    custom_fields: dict[str, Any] = Field(default_factory=dict)

    # KubeAI-Ops linkage
    incident_id: str | None = None
    incident_url: str | None = None

    def to_jira_payload(self) -> dict[str, Any]:
        """Convert template to Jira API payload.

        Returns:
            Dictionary suitable for Jira issue creation API
        """
        payload: dict[str, Any] = {
            "fields": {
                "project": {"key": self.project_key},
                "issuetype": {"name": self.issue_type},
                "summary": self.summary,
                "description": self.description,
                "priority": {"name": self.priority.value},
            }
        }

        if self.labels:
            payload["fields"]["labels"] = self.labels

        if self.components:
            payload["fields"]["components"] = [
                {"name": comp} for comp in self.components
            ]

        # Add custom fields
        for field_key, value in self.custom_fields.items():
            payload["fields"][field_key] = value

        return payload


class PostMortemTemplate(IssueTemplate):
    """Template for post-mortem issues created after incident resolution.

    Post-mortems document the incident timeline, root cause analysis,
    impact assessment, and action items for preventing recurrence.
    """

    template_type: IssueTemplateType = IssueTemplateType.POST_MORTEM
    issue_type: str = "Task"  # Can be customized to "Post-Mortem" if issue type exists

    # Post-mortem specific fields
    incident_title: str = ""
    incident_severity: str = ""
    incident_start: datetime | None = None
    incident_end: datetime | None = None
    affected_services: list[str] = Field(default_factory=list)
    root_cause: str = ""
    root_cause_confidence: float = 0.0
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    action_items: list[dict[str, Any]] = Field(default_factory=list)
    lessons_learned: list[str] = Field(default_factory=list)
    detection_time_minutes: float = 0.0
    resolution_time_minutes: float = 0.0
    customer_impact: str = ""
    ai_analysis: str = ""

    def generate_description(self) -> str:
        """Generate formatted post-mortem description.

        Returns:
            Jira wiki markup formatted description
        """
        sections = []

        # Header
        sections.append("h1. Post-Mortem Report")
        sections.append("")
        sections.append(f"*Incident:* {self.incident_title}")
        sections.append(f"*Severity:* {self.incident_severity}")
        if self.incident_id:
            sections.append(f"*Incident ID:* {self.incident_id}")
        if self.incident_url:
            sections.append(f"*Dashboard:* [{self.incident_id}|{self.incident_url}]")
        sections.append("")

        # Summary section
        sections.append("h2. Summary")
        sections.append("")
        if self.incident_start:
            sections.append(f"* *Start Time:* {self.incident_start.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        if self.incident_end:
            sections.append(f"* *End Time:* {self.incident_end.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        sections.append(f"* *Time to Detection:* {self.detection_time_minutes:.1f} minutes")
        sections.append(f"* *Time to Resolution:* {self.resolution_time_minutes:.1f} minutes")
        if self.affected_services:
            sections.append(f"* *Affected Services:* {', '.join(self.affected_services)}")
        sections.append("")

        # Customer Impact
        sections.append("h2. Customer Impact")
        sections.append("")
        sections.append(self.customer_impact or "_No customer impact assessment available._")
        sections.append("")

        # Timeline section
        sections.append("h2. Timeline")
        sections.append("")
        if self.timeline:
            sections.append("|| Time || Event || Actor ||")
            for entry in self.timeline:
                timestamp = entry.get("timestamp", "")
                if isinstance(timestamp, datetime):
                    timestamp = timestamp.strftime("%Y-%m-%d %H:%M:%S UTC")
                event = entry.get("event", entry.get("description", ""))
                actor = entry.get("actor", "system")
                sections.append(f"| {timestamp} | {event} | {actor} |")
        else:
            sections.append("_No timeline entries available._")
        sections.append("")

        # Root Cause Analysis
        sections.append("h2. Root Cause Analysis")
        sections.append("")
        if self.root_cause:
            sections.append(f"*Root Cause:* {self.root_cause}")
            sections.append(f"*Confidence:* {self.root_cause_confidence * 100:.0f}%")
        else:
            sections.append("_Root cause not yet determined._")
        sections.append("")

        # AI Analysis
        if self.ai_analysis:
            sections.append("h2. AI Analysis")
            sections.append("")
            sections.append("{code:title=AI Analysis}")
            sections.append(self.ai_analysis)
            sections.append("{code}")
            sections.append("")

        # Action Items
        sections.append("h2. Action Items")
        sections.append("")
        if self.action_items:
            for i, item in enumerate(self.action_items, 1):
                title = item.get("title", f"Action Item {i}")
                description = item.get("description", "")
                assignee = item.get("assignee")
                priority = item.get("priority", "Medium")
                sections.append(f"# *{title}*")
                sections.append(f"#* Description: {description}")
                if assignee:
                    sections.append(f"#* Assignee: [~{assignee}]")
                sections.append(f"#* Priority: {priority}")
        else:
            sections.append("_No action items defined._")
        sections.append("")

        # Lessons Learned
        sections.append("h2. Lessons Learned")
        sections.append("")
        if self.lessons_learned:
            for lesson in self.lessons_learned:
                sections.append(f"* {lesson}")
        else:
            sections.append("_To be documented during post-mortem review._")
        sections.append("")

        # Footer
        sections.append("----")
        sections.append(f"_Generated by KubeAI-Ops at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}_")

        self.description = "\n".join(sections)
        return self.description

    def to_jira_payload(self) -> dict[str, Any]:
        """Convert post-mortem template to Jira API payload."""
        # Generate the description if not already done
        if not self.description or self.description == "":
            self.generate_description()

        # Generate summary if not provided
        if not self.summary:
            self.summary = f"[Post-Mortem] {self.incident_title}"

        # Add default labels
        if "post-mortem" not in self.labels:
            self.labels.append("post-mortem")
        if "kubeai-ops" not in self.labels:
            self.labels.append("kubeai-ops")
        if self.incident_severity and self.incident_severity.lower() not in self.labels:
            self.labels.append(self.incident_severity.lower())

        return super().to_jira_payload()


class BugTemplate(IssueTemplate):
    """Template for bug reports derived from incidents.

    Bug reports include steps to reproduce, expected vs actual behavior,
    and relevant logs/metrics from the incident.
    """

    template_type: IssueTemplateType = IssueTemplateType.BUG
    issue_type: str = "Bug"

    # Bug specific fields
    steps_to_reproduce: list[str] = Field(default_factory=list)
    expected_behavior: str = ""
    actual_behavior: str = ""
    environment: str = ""
    affected_version: str = ""
    logs_excerpt: str = ""
    metrics_snapshot: str = ""
    stack_trace: str = ""
    workaround: str = ""
    related_alerts: list[str] = Field(default_factory=list)

    def generate_description(self) -> str:
        """Generate formatted bug report description.

        Returns:
            Jira wiki markup formatted description
        """
        sections = []

        # Header
        sections.append("h1. Bug Report")
        sections.append("")
        if self.incident_id:
            sections.append(f"*Related Incident:* {self.incident_id}")
        if self.incident_url:
            sections.append(f"*Incident Dashboard:* [{self.incident_id}|{self.incident_url}]")
        sections.append("")

        # Environment
        sections.append("h2. Environment")
        sections.append("")
        sections.append(self.environment or "_Environment details not specified._")
        if self.affected_version:
            sections.append(f"*Affected Version:* {self.affected_version}")
        sections.append("")

        # Steps to Reproduce
        sections.append("h2. Steps to Reproduce")
        sections.append("")
        if self.steps_to_reproduce:
            for i, step in enumerate(self.steps_to_reproduce, 1):
                sections.append(f"# {step}")
        else:
            sections.append("_Steps to reproduce not documented._")
        sections.append("")

        # Expected vs Actual
        sections.append("h2. Expected Behavior")
        sections.append("")
        sections.append(self.expected_behavior or "_Expected behavior not specified._")
        sections.append("")

        sections.append("h2. Actual Behavior")
        sections.append("")
        sections.append(self.actual_behavior or "_Actual behavior not specified._")
        sections.append("")

        # Related Alerts
        if self.related_alerts:
            sections.append("h2. Related Alerts")
            sections.append("")
            for alert in self.related_alerts:
                sections.append(f"* {alert}")
            sections.append("")

        # Logs
        if self.logs_excerpt:
            sections.append("h2. Relevant Logs")
            sections.append("")
            sections.append("{code:title=Logs}")
            sections.append(self.logs_excerpt)
            sections.append("{code}")
            sections.append("")

        # Stack Trace
        if self.stack_trace:
            sections.append("h2. Stack Trace")
            sections.append("")
            sections.append("{code:title=Stack Trace}")
            sections.append(self.stack_trace)
            sections.append("{code}")
            sections.append("")

        # Metrics
        if self.metrics_snapshot:
            sections.append("h2. Metrics Snapshot")
            sections.append("")
            sections.append("{code:title=Metrics}")
            sections.append(self.metrics_snapshot)
            sections.append("{code}")
            sections.append("")

        # Workaround
        if self.workaround:
            sections.append("h2. Workaround")
            sections.append("")
            sections.append(self.workaround)
            sections.append("")

        # Footer
        sections.append("----")
        sections.append(f"_Generated by KubeAI-Ops at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}_")

        self.description = "\n".join(sections)
        return self.description

    def to_jira_payload(self) -> dict[str, Any]:
        """Convert bug template to Jira API payload."""
        if not self.description:
            self.generate_description()

        # Add default labels
        if "bug" not in self.labels:
            self.labels.append("bug")
        if "kubeai-ops" not in self.labels:
            self.labels.append("kubeai-ops")

        return super().to_jira_payload()


class FollowUpTaskTemplate(IssueTemplate):
    """Template for follow-up tasks from runbook recommendations.

    Follow-up tasks include acceptance criteria drawn from runbook
    steps and remediation recommendations.
    """

    template_type: IssueTemplateType = IssueTemplateType.FOLLOW_UP_TASK
    issue_type: str = "Task"

    # Task specific fields
    acceptance_criteria: list[str] = Field(default_factory=list)
    technical_details: str = ""
    runbook_id: str | None = None
    runbook_name: str | None = None
    runbook_step: str | None = None
    estimated_effort: str = ""
    dependencies: list[str] = Field(default_factory=list)
    due_date: datetime | None = None
    assignee: str | None = None
    source_recommendation: str = ""

    def generate_description(self) -> str:
        """Generate formatted follow-up task description.

        Returns:
            Jira wiki markup formatted description
        """
        sections = []

        # Header
        sections.append("h1. Follow-up Task")
        sections.append("")
        if self.incident_id:
            sections.append(f"*Related Incident:* {self.incident_id}")
        if self.incident_url:
            sections.append(f"*Incident Dashboard:* [{self.incident_id}|{self.incident_url}]")
        if self.runbook_id:
            sections.append(f"*Source Runbook:* {self.runbook_name or self.runbook_id}")
        if self.runbook_step:
            sections.append(f"*Runbook Step:* {self.runbook_step}")
        sections.append("")

        # Source Recommendation
        if self.source_recommendation:
            sections.append("h2. AI Recommendation")
            sections.append("")
            sections.append("{panel:title=Original Recommendation}")
            sections.append(self.source_recommendation)
            sections.append("{panel}")
            sections.append("")

        # Technical Details
        if self.technical_details:
            sections.append("h2. Technical Details")
            sections.append("")
            sections.append(self.technical_details)
            sections.append("")

        # Acceptance Criteria
        sections.append("h2. Acceptance Criteria")
        sections.append("")
        if self.acceptance_criteria:
            for criterion in self.acceptance_criteria:
                sections.append(f"* (/) {criterion}")
        else:
            sections.append("_Acceptance criteria not defined._")
        sections.append("")

        # Dependencies
        if self.dependencies:
            sections.append("h2. Dependencies")
            sections.append("")
            for dep in self.dependencies:
                sections.append(f"* {dep}")
            sections.append("")

        # Effort Estimate
        if self.estimated_effort:
            sections.append("h2. Estimated Effort")
            sections.append("")
            sections.append(self.estimated_effort)
            sections.append("")

        # Footer
        sections.append("----")
        sections.append(f"_Generated by KubeAI-Ops at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}_")

        self.description = "\n".join(sections)
        return self.description

    def to_jira_payload(self) -> dict[str, Any]:
        """Convert follow-up task template to Jira API payload."""
        if not self.description:
            self.generate_description()

        # Add default labels
        if "follow-up" not in self.labels:
            self.labels.append("follow-up")
        if "kubeai-ops" not in self.labels:
            self.labels.append("kubeai-ops")

        payload = super().to_jira_payload()

        # Add due date if specified
        if self.due_date:
            payload["fields"]["duedate"] = self.due_date.strftime("%Y-%m-%d")

        # Add assignee if specified
        if self.assignee:
            payload["fields"]["assignee"] = {"name": self.assignee}

        return payload


def create_post_mortem_template(
    project_key: str,
    incident_id: str,
    incident_title: str,
    incident_severity: str,
    incident_start: datetime | None = None,
    incident_end: datetime | None = None,
    affected_services: list[str] | None = None,
    root_cause: str = "",
    root_cause_confidence: float = 0.0,
    timeline: list[dict[str, Any]] | None = None,
    action_items: list[dict[str, Any]] | None = None,
    lessons_learned: list[str] | None = None,
    customer_impact: str = "",
    ai_analysis: str = "",
    incident_url: str | None = None,
    custom_fields: dict[str, Any] | None = None,
) -> PostMortemTemplate:
    """Factory function to create a post-mortem template.

    Args:
        project_key: Jira project key
        incident_id: KubeAI-Ops incident ID
        incident_title: Title of the incident
        incident_severity: Severity level (P1, P2, etc.)
        incident_start: When the incident started
        incident_end: When the incident was resolved
        affected_services: List of affected service names
        root_cause: Identified root cause
        root_cause_confidence: Confidence score for root cause (0-1)
        timeline: List of timeline entries
        action_items: List of action items
        lessons_learned: List of lessons learned
        customer_impact: Description of customer impact
        ai_analysis: AI-generated analysis text
        incident_url: URL to incident dashboard
        custom_fields: Additional Jira custom fields

    Returns:
        Configured PostMortemTemplate instance
    """
    # Map severity to priority
    priority_map = {
        "P1": IssuePriority.HIGHEST,
        "P2": IssuePriority.HIGH,
        "P3": IssuePriority.MEDIUM,
        "P4": IssuePriority.LOW,
        "critical": IssuePriority.HIGHEST,
        "high": IssuePriority.HIGH,
        "medium": IssuePriority.MEDIUM,
        "low": IssuePriority.LOW,
    }
    priority = priority_map.get(incident_severity.lower(), IssuePriority.MEDIUM)

    # Calculate resolution time
    detection_time = 0.0
    resolution_time = 0.0
    if incident_start and incident_end:
        resolution_time = (incident_end - incident_start).total_seconds() / 60

    template = PostMortemTemplate(
        project_key=project_key,
        summary=f"[Post-Mortem] {incident_title}",
        description="",
        priority=priority,
        incident_id=incident_id,
        incident_url=incident_url,
        incident_title=incident_title,
        incident_severity=incident_severity,
        incident_start=incident_start,
        incident_end=incident_end,
        affected_services=affected_services or [],
        root_cause=root_cause,
        root_cause_confidence=root_cause_confidence,
        timeline=timeline or [],
        action_items=action_items or [],
        lessons_learned=lessons_learned or [],
        detection_time_minutes=detection_time,
        resolution_time_minutes=resolution_time,
        customer_impact=customer_impact,
        ai_analysis=ai_analysis,
        custom_fields=custom_fields or {},
    )

    template.generate_description()
    return template


def create_bug_template(
    project_key: str,
    summary: str,
    incident_id: str | None = None,
    incident_url: str | None = None,
    steps_to_reproduce: list[str] | None = None,
    expected_behavior: str = "",
    actual_behavior: str = "",
    environment: str = "",
    affected_version: str = "",
    logs_excerpt: str = "",
    stack_trace: str = "",
    workaround: str = "",
    related_alerts: list[str] | None = None,
    priority: IssuePriority = IssuePriority.MEDIUM,
    labels: list[str] | None = None,
    components: list[str] | None = None,
    custom_fields: dict[str, Any] | None = None,
) -> BugTemplate:
    """Factory function to create a bug template.

    Args:
        project_key: Jira project key
        summary: Bug summary/title
        incident_id: Related KubeAI-Ops incident ID
        incident_url: URL to incident dashboard
        steps_to_reproduce: List of reproduction steps
        expected_behavior: What should happen
        actual_behavior: What actually happened
        environment: Environment description
        affected_version: Version affected
        logs_excerpt: Relevant log entries
        stack_trace: Error stack trace
        workaround: Known workaround
        related_alerts: List of related alert names
        priority: Issue priority
        labels: Additional labels
        components: Jira components
        custom_fields: Additional Jira custom fields

    Returns:
        Configured BugTemplate instance
    """
    template = BugTemplate(
        project_key=project_key,
        summary=summary,
        description="",
        priority=priority,
        labels=labels or [],
        components=components or [],
        incident_id=incident_id,
        incident_url=incident_url,
        steps_to_reproduce=steps_to_reproduce or [],
        expected_behavior=expected_behavior,
        actual_behavior=actual_behavior,
        environment=environment,
        affected_version=affected_version,
        logs_excerpt=logs_excerpt,
        stack_trace=stack_trace,
        workaround=workaround,
        related_alerts=related_alerts or [],
        custom_fields=custom_fields or {},
    )

    template.generate_description()
    return template


def create_follow_up_task_template(
    project_key: str,
    summary: str,
    incident_id: str | None = None,
    incident_url: str | None = None,
    acceptance_criteria: list[str] | None = None,
    technical_details: str = "",
    runbook_id: str | None = None,
    runbook_name: str | None = None,
    runbook_step: str | None = None,
    source_recommendation: str = "",
    estimated_effort: str = "",
    dependencies: list[str] | None = None,
    due_date: datetime | None = None,
    assignee: str | None = None,
    priority: IssuePriority = IssuePriority.MEDIUM,
    labels: list[str] | None = None,
    components: list[str] | None = None,
    custom_fields: dict[str, Any] | None = None,
) -> FollowUpTaskTemplate:
    """Factory function to create a follow-up task template.

    Args:
        project_key: Jira project key
        summary: Task summary/title
        incident_id: Related KubeAI-Ops incident ID
        incident_url: URL to incident dashboard
        acceptance_criteria: List of acceptance criteria
        technical_details: Technical implementation details
        runbook_id: Source runbook ID
        runbook_name: Source runbook name
        runbook_step: Specific runbook step reference
        source_recommendation: Original AI recommendation
        estimated_effort: Effort estimate string
        dependencies: List of dependency descriptions
        due_date: Task due date
        assignee: Jira username to assign
        priority: Issue priority
        labels: Additional labels
        components: Jira components
        custom_fields: Additional Jira custom fields

    Returns:
        Configured FollowUpTaskTemplate instance
    """
    template = FollowUpTaskTemplate(
        project_key=project_key,
        summary=summary,
        description="",
        priority=priority,
        labels=labels or [],
        components=components or [],
        incident_id=incident_id,
        incident_url=incident_url,
        acceptance_criteria=acceptance_criteria or [],
        technical_details=technical_details,
        runbook_id=runbook_id,
        runbook_name=runbook_name,
        runbook_step=runbook_step,
        source_recommendation=source_recommendation,
        estimated_effort=estimated_effort,
        dependencies=dependencies or [],
        due_date=due_date,
        assignee=assignee,
        custom_fields=custom_fields or {},
    )

    template.generate_description()
    return template


def format_ai_comment(
    analysis_text: str,
    analysis_type: str = "analysis",
    confidence: float | None = None,
    metadata: dict[str, Any] | None = None,
) -> str:
    """Format AI analysis as a Jira comment with code blocks.

    Args:
        analysis_text: The AI analysis text
        analysis_type: Type of analysis (analysis, recommendation, etc.)
        confidence: Confidence score if available
        metadata: Additional metadata to include

    Returns:
        Formatted Jira wiki markup comment
    """
    sections = []

    # Header
    sections.append(f"h3. AI {analysis_type.title()}")
    sections.append("")

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    sections.append(f"_Generated at {timestamp}_")

    if confidence is not None:
        confidence_pct = confidence * 100
        sections.append(f"*Confidence:* {confidence_pct:.0f}%")
    sections.append("")

    # Analysis content in code block
    sections.append("{code:title=AI Analysis|language=none}")
    sections.append(analysis_text)
    sections.append("{code}")
    sections.append("")

    # Metadata
    if metadata:
        sections.append("*Metadata:*")
        for key, value in metadata.items():
            sections.append(f"* {key}: {value}")
        sections.append("")

    # Footer
    sections.append("----")
    sections.append("_Powered by KubeAI-Ops_")

    return "\n".join(sections)
