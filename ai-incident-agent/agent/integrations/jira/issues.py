"""Jira issue management for KubeAI-Ops integration.

This module provides functionality to create issues, add comments,
transition status, and link incidents with Jira issues.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import structlog

from .client import (
    JiraClient,
    JiraConfig,
    JiraResponse,
    JiraClientError,
    JiraNotFoundError,
    JiraValidationError,
)
from .templates import (
    IssueTemplate,
    PostMortemTemplate,
    BugTemplate,
    FollowUpTaskTemplate,
    IssuePriority,
    create_post_mortem_template,
    create_bug_template,
    create_follow_up_task_template,
    format_ai_comment,
)

logger = structlog.get_logger(__name__)


class LinkType(str, Enum):
    """Types of issue links in Jira."""

    BLOCKS = "Blocks"
    IS_BLOCKED_BY = "is blocked by"
    CLONES = "Clones"
    IS_CLONED_BY = "is cloned by"
    DUPLICATES = "Duplicates"
    IS_DUPLICATED_BY = "is duplicated by"
    RELATES_TO = "Relates"
    CAUSES = "Causes"
    IS_CAUSED_BY = "is caused by"
    # Custom link types for incidents
    INCIDENT = "Incident"
    POST_MORTEM = "Post-Mortem"


@dataclass
class JiraIssue:
    """Represents a Jira issue.

    Attributes:
        key: Issue key (e.g., PROJ-123)
        id: Issue ID
        self_url: URL to the issue
        summary: Issue summary
        description: Issue description
        status: Current status
        priority: Issue priority
        issue_type: Type of issue
        assignee: Assigned user
        reporter: Reporter user
        created: Creation timestamp
        updated: Last update timestamp
        labels: Issue labels
        components: Issue components
        custom_fields: Custom field values
        raw_data: Raw API response data
    """

    key: str
    id: str
    self_url: str
    summary: str
    description: str = ""
    status: str = ""
    priority: str = ""
    issue_type: str = ""
    assignee: str | None = None
    reporter: str | None = None
    created: datetime | None = None
    updated: datetime | None = None
    labels: list[str] = field(default_factory=list)
    components: list[str] = field(default_factory=list)
    custom_fields: dict[str, Any] = field(default_factory=dict)
    raw_data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "JiraIssue":
        """Create JiraIssue from API response data.

        Args:
            data: API response data

        Returns:
            JiraIssue instance
        """
        fields = data.get("fields", {})

        # Parse timestamps
        created = None
        updated = None
        if fields.get("created"):
            try:
                created = datetime.fromisoformat(
                    fields["created"].replace("Z", "+00:00")
                )
            except (ValueError, TypeError):
                pass
        if fields.get("updated"):
            try:
                updated = datetime.fromisoformat(
                    fields["updated"].replace("Z", "+00:00")
                )
            except (ValueError, TypeError):
                pass

        # Extract user info
        assignee = None
        if fields.get("assignee"):
            assignee = fields["assignee"].get("displayName") or fields["assignee"].get("name")

        reporter = None
        if fields.get("reporter"):
            reporter = fields["reporter"].get("displayName") or fields["reporter"].get("name")

        # Extract components
        components = [c.get("name", "") for c in fields.get("components", [])]

        return cls(
            key=data.get("key", ""),
            id=data.get("id", ""),
            self_url=data.get("self", ""),
            summary=fields.get("summary", ""),
            description=fields.get("description", ""),
            status=fields.get("status", {}).get("name", ""),
            priority=fields.get("priority", {}).get("name", ""),
            issue_type=fields.get("issuetype", {}).get("name", ""),
            assignee=assignee,
            reporter=reporter,
            created=created,
            updated=updated,
            labels=fields.get("labels", []),
            components=components,
            raw_data=data,
        )

    def get_browse_url(self, base_url: str) -> str:
        """Get the browse URL for this issue.

        Args:
            base_url: Jira base URL

        Returns:
            Full URL to view the issue
        """
        return f"{base_url.rstrip('/')}/browse/{self.key}"


@dataclass
class JiraComment:
    """Represents a Jira comment.

    Attributes:
        id: Comment ID
        body: Comment body
        author: Comment author
        created: Creation timestamp
        updated: Last update timestamp
    """

    id: str
    body: str
    author: str | None = None
    created: datetime | None = None
    updated: datetime | None = None

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "JiraComment":
        """Create JiraComment from API response data."""
        created = None
        updated = None
        if data.get("created"):
            try:
                created = datetime.fromisoformat(
                    data["created"].replace("Z", "+00:00")
                )
            except (ValueError, TypeError):
                pass
        if data.get("updated"):
            try:
                updated = datetime.fromisoformat(
                    data["updated"].replace("Z", "+00:00")
                )
            except (ValueError, TypeError):
                pass

        author = None
        if data.get("author"):
            author = data["author"].get("displayName") or data["author"].get("name")

        return cls(
            id=data.get("id", ""),
            body=data.get("body", ""),
            author=author,
            created=created,
            updated=updated,
        )


class JiraIssueManager:
    """Manager for Jira issue operations.

    This class provides high-level operations for creating and managing
    Jira issues from KubeAI-Ops incidents.
    """

    def __init__(
        self,
        client: JiraClient,
        default_project: str | None = None,
        incident_dashboard_url: str | None = None,
        custom_field_mappings: dict[str, str] | None = None,
    ) -> None:
        """Initialize the issue manager.

        Args:
            client: Jira client instance
            default_project: Default project key for issue creation
            incident_dashboard_url: Base URL for incident dashboard links
            custom_field_mappings: Mapping of logical field names to Jira field IDs
        """
        self.client = client
        self.default_project = default_project or client.config.default_project
        self.incident_dashboard_url = incident_dashboard_url
        self.custom_field_mappings = custom_field_mappings or {}
        self._logger = logger.bind(component="jira_issue_manager")

        # Cache for issue type IDs
        self._issue_type_cache: dict[str, dict[str, str]] = {}
        self._transition_cache: dict[str, dict[str, str]] = {}

    def _get_incident_url(self, incident_id: str) -> str | None:
        """Get the URL for an incident dashboard link.

        Args:
            incident_id: Incident ID

        Returns:
            Full URL or None
        """
        if self.incident_dashboard_url:
            return f"{self.incident_dashboard_url.rstrip('/')}/incidents/{incident_id}"
        return None

    async def _get_issue_type_id(
        self,
        project_key: str,
        issue_type_name: str,
    ) -> str | None:
        """Get the issue type ID for a project.

        Args:
            project_key: Project key
            issue_type_name: Issue type name

        Returns:
            Issue type ID or None
        """
        cache_key = project_key
        if cache_key not in self._issue_type_cache:
            response = await self.client.get_issue_types(project_key)
            if response.success and response.data:
                self._issue_type_cache[cache_key] = {
                    t["name"]: t["id"] for t in response.data
                }

        return self._issue_type_cache.get(cache_key, {}).get(issue_type_name)

    async def create_issue(
        self,
        template: IssueTemplate,
    ) -> JiraIssue:
        """Create an issue from a template.

        Args:
            template: Issue template

        Returns:
            Created JiraIssue

        Raises:
            JiraClientError: If creation fails
        """
        payload = template.to_jira_payload()

        # Apply custom field mappings
        for logical_name, field_id in self.custom_field_mappings.items():
            if logical_name in payload.get("fields", {}):
                value = payload["fields"].pop(logical_name)
                payload["fields"][field_id] = value

        self._logger.info(
            "Creating Jira issue",
            project=template.project_key,
            issue_type=template.issue_type,
            summary=template.summary[:50],
        )

        response = await self.client.post("/issue", data=payload)

        if not response.success:
            raise JiraClientError(
                f"Failed to create issue: {response.error}",
                response=response,
            )

        # Fetch the created issue to get full details
        issue_key = response.data.get("key")
        if issue_key:
            return await self.get_issue(issue_key)

        # Fallback to minimal data
        return JiraIssue(
            key=response.data.get("key", ""),
            id=response.data.get("id", ""),
            self_url=response.data.get("self", ""),
            summary=template.summary,
        )

    async def get_issue(self, issue_key: str) -> JiraIssue:
        """Get an issue by key.

        Args:
            issue_key: Issue key (e.g., PROJ-123)

        Returns:
            JiraIssue

        Raises:
            JiraNotFoundError: If issue doesn't exist
        """
        response = await self.client.get(f"/issue/{issue_key}")

        if not response.success:
            raise JiraNotFoundError(
                f"Issue {issue_key} not found",
                response=response,
            )

        return JiraIssue.from_api_response(response.data)

    async def update_issue(
        self,
        issue_key: str,
        fields: dict[str, Any],
    ) -> JiraIssue:
        """Update an issue.

        Args:
            issue_key: Issue key
            fields: Fields to update

        Returns:
            Updated JiraIssue

        Raises:
            JiraClientError: If update fails
        """
        payload = {"fields": fields}

        response = await self.client.put(f"/issue/{issue_key}", data=payload)

        if not response.success:
            raise JiraClientError(
                f"Failed to update issue {issue_key}: {response.error}",
                response=response,
            )

        return await self.get_issue(issue_key)

    async def add_comment(
        self,
        issue_key: str,
        body: str,
    ) -> JiraComment:
        """Add a comment to an issue.

        Args:
            issue_key: Issue key
            body: Comment body (supports Jira wiki markup)

        Returns:
            Created JiraComment

        Raises:
            JiraClientError: If comment fails
        """
        # Handle Cloud vs Server format
        if self.client.config.deployment_type.value == "cloud":
            # Cloud uses Atlassian Document Format (ADF)
            payload = {
                "body": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": body}],
                        }
                    ],
                }
            }
        else:
            # Server uses plain text/wiki markup
            payload = {"body": body}

        response = await self.client.post(f"/issue/{issue_key}/comment", data=payload)

        if not response.success:
            raise JiraClientError(
                f"Failed to add comment to {issue_key}: {response.error}",
                response=response,
            )

        return JiraComment.from_api_response(response.data)

    async def add_ai_analysis_comment(
        self,
        issue_key: str,
        analysis_text: str,
        analysis_type: str = "analysis",
        confidence: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> JiraComment:
        """Add an AI analysis as a formatted comment.

        Args:
            issue_key: Issue key
            analysis_text: AI analysis text
            analysis_type: Type of analysis
            confidence: Confidence score
            metadata: Additional metadata

        Returns:
            Created JiraComment
        """
        formatted_body = format_ai_comment(
            analysis_text=analysis_text,
            analysis_type=analysis_type,
            confidence=confidence,
            metadata=metadata,
        )

        return await self.add_comment(issue_key, formatted_body)

    async def get_transitions(self, issue_key: str) -> list[dict[str, str]]:
        """Get available transitions for an issue.

        Args:
            issue_key: Issue key

        Returns:
            List of transitions with id and name
        """
        response = await self.client.get_transitions(issue_key)

        if not response.success:
            return []

        transitions = response.data.get("transitions", [])
        return [{"id": t["id"], "name": t["name"]} for t in transitions]

    async def transition_issue(
        self,
        issue_key: str,
        transition_name: str | None = None,
        transition_id: str | None = None,
        fields: dict[str, Any] | None = None,
        comment: str | None = None,
    ) -> bool:
        """Transition an issue to a new status.

        Args:
            issue_key: Issue key
            transition_name: Name of the transition (e.g., "Done", "In Progress")
            transition_id: ID of the transition (takes precedence over name)
            fields: Additional fields required for the transition
            comment: Optional comment to add with the transition

        Returns:
            True if successful

        Raises:
            JiraValidationError: If transition is not available
        """
        # Get transition ID if not provided
        if not transition_id:
            transitions = await self.get_transitions(issue_key)
            for t in transitions:
                if t["name"].lower() == transition_name.lower():
                    transition_id = t["id"]
                    break

            if not transition_id:
                available = ", ".join(t["name"] for t in transitions)
                raise JiraValidationError(
                    f"Transition '{transition_name}' not available. "
                    f"Available transitions: {available}"
                )

        payload: dict[str, Any] = {
            "transition": {"id": transition_id}
        }

        if fields:
            payload["fields"] = fields

        if comment:
            payload["update"] = {
                "comment": [{"add": {"body": comment}}]
            }

        self._logger.info(
            "Transitioning issue",
            issue_key=issue_key,
            transition_id=transition_id,
            transition_name=transition_name,
        )

        response = await self.client.post(
            f"/issue/{issue_key}/transitions",
            data=payload,
        )

        return response.success

    async def link_issues(
        self,
        source_key: str,
        target_key: str,
        link_type: str | LinkType = LinkType.RELATES_TO,
        comment: str | None = None,
    ) -> bool:
        """Create a link between two issues.

        Args:
            source_key: Source issue key
            target_key: Target issue key
            link_type: Type of link
            comment: Optional comment for the link

        Returns:
            True if successful
        """
        if isinstance(link_type, LinkType):
            link_type = link_type.value

        payload: dict[str, Any] = {
            "type": {"name": link_type},
            "inwardIssue": {"key": target_key},
            "outwardIssue": {"key": source_key},
        }

        if comment:
            payload["comment"] = {"body": comment}

        response = await self.client.post("/issueLink", data=payload)

        if response.success:
            self._logger.info(
                "Linked issues",
                source=source_key,
                target=target_key,
                link_type=link_type,
            )

        return response.success

    async def add_labels(
        self,
        issue_key: str,
        labels: list[str],
    ) -> JiraIssue:
        """Add labels to an issue.

        Args:
            issue_key: Issue key
            labels: Labels to add

        Returns:
            Updated JiraIssue
        """
        payload = {
            "update": {
                "labels": [{"add": label} for label in labels]
            }
        }

        response = await self.client.put(f"/issue/{issue_key}", data=payload)

        if not response.success:
            raise JiraClientError(
                f"Failed to add labels to {issue_key}: {response.error}",
                response=response,
            )

        return await self.get_issue(issue_key)

    async def search_issues(
        self,
        jql: str,
        max_results: int = 50,
        fields: list[str] | None = None,
    ) -> list[JiraIssue]:
        """Search for issues using JQL.

        Args:
            jql: JQL query string
            max_results: Maximum results to return
            fields: Specific fields to return

        Returns:
            List of matching JiraIssue objects
        """
        payload = {
            "jql": jql,
            "maxResults": max_results,
        }
        if fields:
            payload["fields"] = fields

        response = await self.client.post("/search", data=payload)

        if not response.success:
            return []

        issues = []
        for issue_data in response.data.get("issues", []):
            issues.append(JiraIssue.from_api_response(issue_data))

        return issues

    async def find_incident_issues(
        self,
        incident_id: str,
        project_key: str | None = None,
    ) -> list[JiraIssue]:
        """Find Jira issues linked to an incident.

        Args:
            incident_id: KubeAI-Ops incident ID
            project_key: Optional project key to filter

        Returns:
            List of linked issues
        """
        project = project_key or self.default_project

        jql_parts = [f'labels = "incident-{incident_id}"']
        if project:
            jql_parts.insert(0, f'project = "{project}"')

        jql = " AND ".join(jql_parts)
        return await self.search_issues(jql)

    # High-level incident integration methods

    async def create_post_mortem(
        self,
        incident_id: str,
        incident_title: str,
        incident_severity: str,
        project_key: str | None = None,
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
        link_to_incident: bool = True,
        custom_fields: dict[str, Any] | None = None,
    ) -> JiraIssue:
        """Create a post-mortem issue for a resolved incident.

        Args:
            incident_id: KubeAI-Ops incident ID
            incident_title: Incident title
            incident_severity: Severity level (P1, P2, etc.)
            project_key: Jira project key
            incident_start: When the incident started
            incident_end: When resolved
            affected_services: List of affected services
            root_cause: Identified root cause
            root_cause_confidence: Confidence score
            timeline: Incident timeline events
            action_items: Action items from post-mortem
            lessons_learned: Lessons learned
            customer_impact: Customer impact description
            ai_analysis: AI-generated analysis
            link_to_incident: Whether to add incident link label
            custom_fields: Additional custom fields

        Returns:
            Created JiraIssue
        """
        project = project_key or self.default_project
        if not project:
            raise ValueError("Project key is required")

        incident_url = self._get_incident_url(incident_id)

        template = create_post_mortem_template(
            project_key=project,
            incident_id=incident_id,
            incident_title=incident_title,
            incident_severity=incident_severity,
            incident_start=incident_start,
            incident_end=incident_end,
            affected_services=affected_services,
            root_cause=root_cause,
            root_cause_confidence=root_cause_confidence,
            timeline=timeline,
            action_items=action_items,
            lessons_learned=lessons_learned,
            customer_impact=customer_impact,
            ai_analysis=ai_analysis,
            incident_url=incident_url,
            custom_fields=custom_fields,
        )

        # Add incident link label
        if link_to_incident:
            template.labels.append(f"incident-{incident_id}")

        issue = await self.create_issue(template)

        self._logger.info(
            "Created post-mortem issue",
            issue_key=issue.key,
            incident_id=incident_id,
        )

        return issue

    async def create_bug_from_incident(
        self,
        summary: str,
        incident_id: str | None = None,
        project_key: str | None = None,
        steps_to_reproduce: list[str] | None = None,
        expected_behavior: str = "",
        actual_behavior: str = "",
        environment: str = "",
        logs_excerpt: str = "",
        stack_trace: str = "",
        workaround: str = "",
        priority: IssuePriority = IssuePriority.MEDIUM,
        labels: list[str] | None = None,
        components: list[str] | None = None,
        custom_fields: dict[str, Any] | None = None,
    ) -> JiraIssue:
        """Create a bug report from incident analysis.

        Args:
            summary: Bug summary
            incident_id: Related incident ID
            project_key: Jira project key
            steps_to_reproduce: Steps to reproduce
            expected_behavior: Expected behavior
            actual_behavior: Actual behavior
            environment: Environment description
            logs_excerpt: Relevant logs
            stack_trace: Error stack trace
            workaround: Known workaround
            priority: Bug priority
            labels: Additional labels
            components: Jira components
            custom_fields: Additional custom fields

        Returns:
            Created JiraIssue
        """
        project = project_key or self.default_project
        if not project:
            raise ValueError("Project key is required")

        incident_url = self._get_incident_url(incident_id) if incident_id else None

        template = create_bug_template(
            project_key=project,
            summary=summary,
            incident_id=incident_id,
            incident_url=incident_url,
            steps_to_reproduce=steps_to_reproduce,
            expected_behavior=expected_behavior,
            actual_behavior=actual_behavior,
            environment=environment,
            logs_excerpt=logs_excerpt,
            stack_trace=stack_trace,
            workaround=workaround,
            priority=priority,
            labels=labels,
            components=components,
            custom_fields=custom_fields,
        )

        # Add incident link label
        if incident_id:
            template.labels.append(f"incident-{incident_id}")

        issue = await self.create_issue(template)

        self._logger.info(
            "Created bug from incident",
            issue_key=issue.key,
            incident_id=incident_id,
        )

        return issue

    async def create_follow_up_task(
        self,
        summary: str,
        incident_id: str | None = None,
        project_key: str | None = None,
        acceptance_criteria: list[str] | None = None,
        technical_details: str = "",
        runbook_id: str | None = None,
        runbook_name: str | None = None,
        source_recommendation: str = "",
        estimated_effort: str = "",
        dependencies: list[str] | None = None,
        due_date: datetime | None = None,
        assignee: str | None = None,
        priority: IssuePriority = IssuePriority.MEDIUM,
        labels: list[str] | None = None,
        components: list[str] | None = None,
        custom_fields: dict[str, Any] | None = None,
    ) -> JiraIssue:
        """Create a follow-up task from runbook recommendations.

        Args:
            summary: Task summary
            incident_id: Related incident ID
            project_key: Jira project key
            acceptance_criteria: List of acceptance criteria
            technical_details: Technical implementation details
            runbook_id: Source runbook ID
            runbook_name: Source runbook name
            source_recommendation: Original AI recommendation
            estimated_effort: Effort estimate
            dependencies: List of dependencies
            due_date: Task due date
            assignee: Jira username to assign
            priority: Task priority
            labels: Additional labels
            components: Jira components
            custom_fields: Additional custom fields

        Returns:
            Created JiraIssue
        """
        project = project_key or self.default_project
        if not project:
            raise ValueError("Project key is required")

        incident_url = self._get_incident_url(incident_id) if incident_id else None

        template = create_follow_up_task_template(
            project_key=project,
            summary=summary,
            incident_id=incident_id,
            incident_url=incident_url,
            acceptance_criteria=acceptance_criteria,
            technical_details=technical_details,
            runbook_id=runbook_id,
            runbook_name=runbook_name,
            source_recommendation=source_recommendation,
            estimated_effort=estimated_effort,
            dependencies=dependencies,
            due_date=due_date,
            assignee=assignee,
            priority=priority,
            labels=labels,
            components=components,
            custom_fields=custom_fields,
        )

        # Add labels
        if incident_id:
            template.labels.append(f"incident-{incident_id}")
        if runbook_id:
            template.labels.append(f"runbook-{runbook_id}")

        issue = await self.create_issue(template)

        self._logger.info(
            "Created follow-up task",
            issue_key=issue.key,
            incident_id=incident_id,
            runbook_id=runbook_id,
        )

        return issue

    async def create_follow_up_tasks_from_runbook(
        self,
        incident_id: str,
        runbook_id: str,
        runbook_name: str,
        recommendations: list[dict[str, Any]],
        project_key: str | None = None,
        labels: list[str] | None = None,
    ) -> list[JiraIssue]:
        """Create multiple follow-up tasks from runbook recommendations.

        Args:
            incident_id: Related incident ID
            runbook_id: Source runbook ID
            runbook_name: Source runbook name
            recommendations: List of recommendations with title, description, etc.
            project_key: Jira project key
            labels: Additional labels for all tasks

        Returns:
            List of created JiraIssues
        """
        created_issues = []
        base_labels = labels or []

        for i, rec in enumerate(recommendations):
            summary = rec.get("title", f"Follow-up task {i + 1}")
            if not summary.startswith("["):
                summary = f"[Follow-up] {summary}"

            acceptance_criteria = rec.get("acceptance_criteria", [])
            if isinstance(rec.get("steps"), list):
                acceptance_criteria = rec["steps"]

            try:
                issue = await self.create_follow_up_task(
                    summary=summary,
                    incident_id=incident_id,
                    project_key=project_key,
                    acceptance_criteria=acceptance_criteria,
                    technical_details=rec.get("technical_details", ""),
                    runbook_id=runbook_id,
                    runbook_name=runbook_name,
                    source_recommendation=rec.get("description", ""),
                    estimated_effort=rec.get("effort", ""),
                    priority=IssuePriority(rec.get("priority", "Medium")),
                    labels=base_labels.copy(),
                )
                created_issues.append(issue)
            except Exception as e:
                self._logger.error(
                    "Failed to create follow-up task",
                    recommendation=rec.get("title"),
                    error=str(e),
                )

        # Link tasks together
        if len(created_issues) > 1:
            for i, issue in enumerate(created_issues[1:], 1):
                try:
                    await self.link_issues(
                        source_key=created_issues[0].key,
                        target_key=issue.key,
                        link_type=LinkType.RELATES_TO,
                    )
                except Exception as e:
                    self._logger.warning(
                        "Failed to link follow-up tasks",
                        error=str(e),
                    )

        return created_issues

    async def link_incident_to_jira(
        self,
        incident_id: str,
        jira_key: str,
        bidirectional: bool = True,
    ) -> bool:
        """Link a KubeAI-Ops incident to a Jira issue.

        This creates a bidirectional link by:
        1. Adding an incident label to the Jira issue
        2. Adding a comment with incident details

        Args:
            incident_id: KubeAI-Ops incident ID
            jira_key: Jira issue key
            bidirectional: Whether to add comment with link back

        Returns:
            True if successful
        """
        try:
            # Add incident label
            await self.add_labels(jira_key, [f"incident-{incident_id}"])

            # Add comment with incident link
            if bidirectional:
                incident_url = self._get_incident_url(incident_id)
                comment = f"h4. Linked to KubeAI-Ops Incident\n\n"
                comment += f"*Incident ID:* {incident_id}\n"
                if incident_url:
                    comment += f"*Dashboard:* [{incident_id}|{incident_url}]\n"
                comment += f"\n_Linked at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}_"

                await self.add_comment(jira_key, comment)

            self._logger.info(
                "Linked incident to Jira",
                incident_id=incident_id,
                jira_key=jira_key,
            )

            return True

        except Exception as e:
            self._logger.error(
                "Failed to link incident to Jira",
                incident_id=incident_id,
                jira_key=jira_key,
                error=str(e),
            )
            return False

    async def sync_incident_status(
        self,
        incident_id: str,
        incident_status: str,
        jira_key: str | None = None,
        comment: str | None = None,
    ) -> bool:
        """Sync incident status to linked Jira issues.

        Args:
            incident_id: KubeAI-Ops incident ID
            incident_status: New incident status
            jira_key: Specific Jira key (or find all linked issues)
            comment: Optional status update comment

        Returns:
            True if any issues were updated
        """
        # Map incident status to Jira transition
        status_map = {
            "open": "To Do",
            "investigating": "In Progress",
            "mitigating": "In Progress",
            "resolved": "Done",
        }

        target_status = status_map.get(incident_status.lower())
        if not target_status:
            return False

        # Find linked issues
        if jira_key:
            issues = [await self.get_issue(jira_key)]
        else:
            issues = await self.find_incident_issues(incident_id)

        if not issues:
            return False

        updated_count = 0
        for issue in issues:
            try:
                success = await self.transition_issue(
                    issue_key=issue.key,
                    transition_name=target_status,
                    comment=comment,
                )
                if success:
                    updated_count += 1
            except JiraValidationError:
                # Transition not available (might already be in target status)
                pass
            except Exception as e:
                self._logger.warning(
                    "Failed to sync status to Jira issue",
                    issue_key=issue.key,
                    error=str(e),
                )

        return updated_count > 0


async def create_jira_issue_manager(
    client: JiraClient | None = None,
    default_project: str | None = None,
    incident_dashboard_url: str | None = None,
    custom_field_mappings: dict[str, str] | None = None,
) -> JiraIssueManager:
    """Factory function to create a Jira issue manager.

    Args:
        client: Jira client (created from env if not provided)
        default_project: Default project key
        incident_dashboard_url: Base URL for incident dashboard
        custom_field_mappings: Custom field ID mappings

    Returns:
        Configured JiraIssueManager
    """
    if client is None:
        from .client import create_jira_client
        client = await create_jira_client()

    return JiraIssueManager(
        client=client,
        default_project=default_project or client.config.default_project,
        incident_dashboard_url=incident_dashboard_url,
        custom_field_mappings=custom_field_mappings,
    )
