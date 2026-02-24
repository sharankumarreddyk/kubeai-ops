"""GitHub Issues integration for KubeAI-Ops incident management.

This module provides functionality for creating and managing GitHub issues
from incidents, adding AI analysis comments, and linking to related PRs/commits.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import structlog

from .client import (
    GitHubClient,
    GitHubClientConfig,
    GitHubAPIError,
    NotFoundError,
    ValidationError,
)
from .templates import (
    IncidentReportData,
    PostMortemData,
    BugReportData,
    TimelineEntry,
    ActionItem,
    TemplateRenderer,
    IssueType,
)

logger = structlog.get_logger(__name__)


class IssueState(str, Enum):
    """GitHub issue state."""

    OPEN = "open"
    CLOSED = "closed"


class IssueStateReason(str, Enum):
    """Reason for closing an issue."""

    COMPLETED = "completed"
    NOT_PLANNED = "not_planned"
    REOPENED = "reopened"


@dataclass
class GitHubLabel:
    """GitHub label representation."""

    name: str
    color: str | None = None
    description: str | None = None


@dataclass
class GitHubIssue:
    """GitHub issue representation."""

    number: int
    title: str
    body: str
    state: IssueState
    html_url: str
    labels: list[str] = field(default_factory=list)
    assignees: list[str] = field(default_factory=list)
    milestone: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    closed_at: datetime | None = None
    comments_count: int = 0
    node_id: str | None = None

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "GitHubIssue":
        """Create GitHubIssue from API response.

        Args:
            data: API response data

        Returns:
            GitHubIssue instance
        """
        labels = [label["name"] for label in data.get("labels", [])]
        assignees = [user["login"] for user in data.get("assignees", [])]

        created_at = None
        if data.get("created_at"):
            created_at = datetime.fromisoformat(
                data["created_at"].replace("Z", "+00:00")
            )

        updated_at = None
        if data.get("updated_at"):
            updated_at = datetime.fromisoformat(
                data["updated_at"].replace("Z", "+00:00")
            )

        closed_at = None
        if data.get("closed_at"):
            closed_at = datetime.fromisoformat(
                data["closed_at"].replace("Z", "+00:00")
            )

        milestone = None
        if data.get("milestone"):
            milestone = data["milestone"].get("title")

        return cls(
            number=data["number"],
            title=data["title"],
            body=data.get("body", ""),
            state=IssueState(data["state"]),
            html_url=data["html_url"],
            labels=labels,
            assignees=assignees,
            milestone=milestone,
            created_at=created_at,
            updated_at=updated_at,
            closed_at=closed_at,
            comments_count=data.get("comments", 0),
            node_id=data.get("node_id"),
        )


@dataclass
class GitHubComment:
    """GitHub issue comment representation."""

    id: int
    body: str
    html_url: str
    author: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    node_id: str | None = None

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> "GitHubComment":
        """Create GitHubComment from API response.

        Args:
            data: API response data

        Returns:
            GitHubComment instance
        """
        created_at = None
        if data.get("created_at"):
            created_at = datetime.fromisoformat(
                data["created_at"].replace("Z", "+00:00")
            )

        updated_at = None
        if data.get("updated_at"):
            updated_at = datetime.fromisoformat(
                data["updated_at"].replace("Z", "+00:00")
            )

        return cls(
            id=data["id"],
            body=data.get("body", ""),
            html_url=data["html_url"],
            author=data["user"]["login"],
            created_at=created_at,
            updated_at=updated_at,
            node_id=data.get("node_id"),
        )


# Default labels for incidents
DEFAULT_LABELS: dict[str, GitHubLabel] = {
    "incident": GitHubLabel(
        name="incident",
        color="d73a4a",
        description="Production incident",
    ),
    "post-mortem": GitHubLabel(
        name="post-mortem",
        color="0052cc",
        description="Post-mortem analysis",
    ),
    "bug": GitHubLabel(
        name="bug",
        color="d73a4a",
        description="Something isn't working",
    ),
    "incident-related": GitHubLabel(
        name="incident-related",
        color="fbca04",
        description="Related to a production incident",
    ),
    "severity:critical": GitHubLabel(
        name="severity:critical",
        color="b60205",
        description="Critical severity - immediate response required",
    ),
    "severity:high": GitHubLabel(
        name="severity:high",
        color="d93f0b",
        description="High severity",
    ),
    "severity:warning": GitHubLabel(
        name="severity:warning",
        color="fbca04",
        description="Warning severity",
    ),
    "severity:medium": GitHubLabel(
        name="severity:medium",
        color="fbca04",
        description="Medium severity",
    ),
    "severity:low": GitHubLabel(
        name="severity:low",
        color="0e8a16",
        description="Low severity",
    ),
    "severity:info": GitHubLabel(
        name="severity:info",
        color="c5def5",
        description="Informational",
    ),
    "status:open": GitHubLabel(
        name="status:open",
        color="d73a4a",
        description="Incident is open",
    ),
    "status:investigating": GitHubLabel(
        name="status:investigating",
        color="fbca04",
        description="Under investigation",
    ),
    "status:mitigating": GitHubLabel(
        name="status:mitigating",
        color="1d76db",
        description="Mitigation in progress",
    ),
    "status:resolved": GitHubLabel(
        name="status:resolved",
        color="0e8a16",
        description="Incident resolved",
    ),
    "ai-generated": GitHubLabel(
        name="ai-generated",
        color="7057ff",
        description="Created or analyzed by AI",
    ),
}


class GitHubIssuesManager:
    """Manager for GitHub Issues integration with KubeAI-Ops.

    This class provides methods for creating issues from incidents,
    adding AI analysis comments, managing labels, and linking to PRs/commits.
    """

    def __init__(
        self,
        client: GitHubClient,
        owner: str | None = None,
        repo: str | None = None,
    ) -> None:
        """Initialize the issues manager.

        Args:
            client: GitHub API client
            owner: Repository owner (defaults to client config)
            repo: Repository name (defaults to client config)
        """
        self.client = client
        self.owner = owner or client.config.default_owner
        self.repo = repo or client.config.default_repo
        self.logger = logger.bind(component="github_issues")

        # Cache for label existence
        self._label_cache: set[str] = set()

    def _repo_path(self, path: str = "") -> str:
        """Build repository API path.

        Args:
            path: Additional path segment

        Returns:
            Full API path
        """
        if not self.owner or not self.repo:
            raise ValueError("Repository owner and name are required")
        base = f"/repos/{self.owner}/{self.repo}"
        return f"{base}{path}" if path else base

    async def ensure_labels_exist(self, labels: list[str]) -> None:
        """Ensure all required labels exist in the repository.

        Creates missing labels with default colors and descriptions.

        Args:
            labels: List of label names to ensure exist
        """
        for label_name in labels:
            if label_name in self._label_cache:
                continue

            try:
                await self.client.get(
                    self._repo_path(f"/labels/{label_name}")
                )
                self._label_cache.add(label_name)
            except NotFoundError:
                # Label doesn't exist, create it
                label_def = DEFAULT_LABELS.get(label_name)
                if label_def:
                    await self._create_label(label_def)
                else:
                    # Create with default color
                    await self._create_label(
                        GitHubLabel(
                            name=label_name,
                            color="ededed",
                            description=f"Auto-generated label: {label_name}",
                        )
                    )
                self._label_cache.add(label_name)
            except GitHubAPIError as e:
                self.logger.warning(
                    "Failed to check/create label",
                    label=label_name,
                    error=str(e),
                )

    async def _create_label(self, label: GitHubLabel) -> dict[str, Any]:
        """Create a label in the repository.

        Args:
            label: Label definition

        Returns:
            API response
        """
        data: dict[str, Any] = {"name": label.name}
        if label.color:
            data["color"] = label.color.lstrip("#")
        if label.description:
            data["description"] = label.description

        self.logger.info("Creating label", label=label.name)
        return await self.client.post(self._repo_path("/labels"), data=data)

    async def create_issue(
        self,
        title: str,
        body: str,
        labels: list[str] | None = None,
        assignees: list[str] | None = None,
        milestone: int | None = None,
    ) -> GitHubIssue:
        """Create a new issue.

        Args:
            title: Issue title
            body: Issue body (markdown)
            labels: List of label names
            assignees: List of assignee usernames
            milestone: Milestone number

        Returns:
            Created issue

        Raises:
            GitHubAPIError: On API errors
        """
        labels = labels or []

        # Add AI-generated label
        if "ai-generated" not in labels:
            labels.append("ai-generated")

        # Ensure labels exist
        await self.ensure_labels_exist(labels)

        data: dict[str, Any] = {
            "title": title,
            "body": body,
        }

        if labels:
            data["labels"] = labels
        if assignees:
            data["assignees"] = assignees
        if milestone:
            data["milestone"] = milestone

        self.logger.info(
            "Creating issue",
            title=title,
            labels=labels,
        )

        response = await self.client.post(self._repo_path("/issues"), data=data)
        issue = GitHubIssue.from_api_response(response)

        self.logger.info(
            "Issue created",
            issue_number=issue.number,
            url=issue.html_url,
        )

        return issue

    async def create_incident_issue(
        self,
        data: IncidentReportData,
        assignees: list[str] | None = None,
    ) -> GitHubIssue:
        """Create an incident report issue.

        Args:
            data: Incident report data
            assignees: List of assignee usernames

        Returns:
            Created issue
        """
        title, body, labels = TemplateRenderer.render_incident(data)
        return await self.create_issue(
            title=title,
            body=body,
            labels=labels,
            assignees=assignees,
        )

    async def create_post_mortem_issue(
        self,
        data: PostMortemData,
        linked_incident_issue: int | None = None,
        assignees: list[str] | None = None,
    ) -> GitHubIssue:
        """Create a post-mortem issue.

        Args:
            data: Post-mortem data
            linked_incident_issue: Issue number to link to
            assignees: List of assignee usernames

        Returns:
            Created issue
        """
        title, body, labels = TemplateRenderer.render_post_mortem(data)

        # Add reference to linked incident
        if linked_incident_issue:
            body += f"\n\n---\n**Related Incident:** #{linked_incident_issue}"

        issue = await self.create_issue(
            title=title,
            body=body,
            labels=labels,
            assignees=assignees,
        )

        # Add cross-reference comment to incident issue
        if linked_incident_issue:
            await self.add_comment(
                linked_incident_issue,
                f"Post-mortem created: #{issue.number}",
            )

        return issue

    async def create_bug_report_issue(
        self,
        data: BugReportData,
        linked_incident_issue: int | None = None,
        assignees: list[str] | None = None,
    ) -> GitHubIssue:
        """Create a bug report issue.

        Args:
            data: Bug report data
            linked_incident_issue: Issue number to link to
            assignees: List of assignee usernames

        Returns:
            Created issue
        """
        title, body, labels = TemplateRenderer.render_bug_report(data)

        # Add reference to linked incident
        if linked_incident_issue:
            body += f"\n\n---\n**From Incident:** #{linked_incident_issue}"

        issue = await self.create_issue(
            title=title,
            body=body,
            labels=labels,
            assignees=assignees,
        )

        # Add cross-reference comment to incident issue
        if linked_incident_issue:
            await self.add_comment(
                linked_incident_issue,
                f"Bug report created: #{issue.number}",
            )

        return issue

    async def get_issue(self, issue_number: int) -> GitHubIssue:
        """Get an issue by number.

        Args:
            issue_number: Issue number

        Returns:
            Issue details
        """
        response = await self.client.get(
            self._repo_path(f"/issues/{issue_number}")
        )
        return GitHubIssue.from_api_response(response)

    async def update_issue(
        self,
        issue_number: int,
        title: str | None = None,
        body: str | None = None,
        state: IssueState | None = None,
        state_reason: IssueStateReason | None = None,
        labels: list[str] | None = None,
        assignees: list[str] | None = None,
        milestone: int | None = None,
    ) -> GitHubIssue:
        """Update an existing issue.

        Args:
            issue_number: Issue number
            title: New title (optional)
            body: New body (optional)
            state: New state (optional)
            state_reason: Reason for state change (optional)
            labels: New labels (replaces existing, optional)
            assignees: New assignees (replaces existing, optional)
            milestone: New milestone (optional)

        Returns:
            Updated issue
        """
        data: dict[str, Any] = {}

        if title is not None:
            data["title"] = title
        if body is not None:
            data["body"] = body
        if state is not None:
            data["state"] = state.value
        if state_reason is not None:
            data["state_reason"] = state_reason.value
        if labels is not None:
            await self.ensure_labels_exist(labels)
            data["labels"] = labels
        if assignees is not None:
            data["assignees"] = assignees
        if milestone is not None:
            data["milestone"] = milestone

        if not data:
            # Nothing to update, just get current state
            return await self.get_issue(issue_number)

        self.logger.info(
            "Updating issue",
            issue_number=issue_number,
            updates=list(data.keys()),
        )

        response = await self.client.patch(
            self._repo_path(f"/issues/{issue_number}"),
            data=data,
        )
        return GitHubIssue.from_api_response(response)

    async def close_issue(
        self,
        issue_number: int,
        reason: IssueStateReason = IssueStateReason.COMPLETED,
        comment: str | None = None,
    ) -> GitHubIssue:
        """Close an issue.

        Args:
            issue_number: Issue number
            reason: Reason for closing
            comment: Optional closing comment

        Returns:
            Updated issue
        """
        if comment:
            await self.add_comment(issue_number, comment)

        return await self.update_issue(
            issue_number,
            state=IssueState.CLOSED,
            state_reason=reason,
        )

    async def reopen_issue(
        self,
        issue_number: int,
        comment: str | None = None,
    ) -> GitHubIssue:
        """Reopen a closed issue.

        Args:
            issue_number: Issue number
            comment: Optional reopen comment

        Returns:
            Updated issue
        """
        if comment:
            await self.add_comment(issue_number, comment)

        return await self.update_issue(
            issue_number,
            state=IssueState.OPEN,
            state_reason=IssueStateReason.REOPENED,
        )

    async def add_labels(
        self,
        issue_number: int,
        labels: list[str],
    ) -> list[str]:
        """Add labels to an issue.

        Args:
            issue_number: Issue number
            labels: Labels to add

        Returns:
            All labels on the issue
        """
        await self.ensure_labels_exist(labels)

        response = await self.client.post(
            self._repo_path(f"/issues/{issue_number}/labels"),
            data={"labels": labels},
        )

        return [label["name"] for label in response]

    async def remove_label(
        self,
        issue_number: int,
        label: str,
    ) -> None:
        """Remove a label from an issue.

        Args:
            issue_number: Issue number
            label: Label to remove
        """
        try:
            await self.client.delete(
                self._repo_path(f"/issues/{issue_number}/labels/{label}")
            )
        except NotFoundError:
            # Label wasn't on the issue, that's fine
            pass

    async def set_labels(
        self,
        issue_number: int,
        labels: list[str],
    ) -> list[str]:
        """Set labels on an issue (replaces existing).

        Args:
            issue_number: Issue number
            labels: Labels to set

        Returns:
            All labels on the issue
        """
        await self.ensure_labels_exist(labels)

        response = await self.client.request(
            "PUT",
            self._repo_path(f"/issues/{issue_number}/labels"),
            json_data={"labels": labels},
        )

        return [label["name"] for label in response]

    async def add_comment(
        self,
        issue_number: int,
        body: str,
    ) -> GitHubComment:
        """Add a comment to an issue.

        Args:
            issue_number: Issue number
            body: Comment body (markdown)

        Returns:
            Created comment
        """
        self.logger.info(
            "Adding comment",
            issue_number=issue_number,
        )

        response = await self.client.post(
            self._repo_path(f"/issues/{issue_number}/comments"),
            data={"body": body},
        )

        return GitHubComment.from_api_response(response)

    async def add_ai_analysis_comment(
        self,
        issue_number: int,
        analysis_type: str,
        content: str,
        confidence: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> GitHubComment:
        """Add an AI analysis comment to an issue.

        Args:
            issue_number: Issue number
            analysis_type: Type of analysis (e.g., "Root Cause", "Impact")
            content: Analysis content
            confidence: Confidence score (0.0-1.0)
            metadata: Additional metadata

        Returns:
            Created comment
        """
        body = TemplateRenderer.render_ai_comment(
            analysis_type=analysis_type,
            content=content,
            confidence=confidence,
            metadata=metadata,
        )

        return await self.add_comment(issue_number, body)

    async def get_comments(
        self,
        issue_number: int,
        per_page: int = 30,
        page: int = 1,
    ) -> list[GitHubComment]:
        """Get comments on an issue.

        Args:
            issue_number: Issue number
            per_page: Number of comments per page
            page: Page number

        Returns:
            List of comments
        """
        response = await self.client.get(
            self._repo_path(f"/issues/{issue_number}/comments"),
            params={"per_page": per_page, "page": page},
        )

        return [GitHubComment.from_api_response(c) for c in response]

    async def update_comment(
        self,
        comment_id: int,
        body: str,
    ) -> GitHubComment:
        """Update a comment.

        Args:
            comment_id: Comment ID
            body: New comment body

        Returns:
            Updated comment
        """
        response = await self.client.patch(
            self._repo_path(f"/issues/comments/{comment_id}"),
            data={"body": body},
        )

        return GitHubComment.from_api_response(response)

    async def delete_comment(self, comment_id: int) -> None:
        """Delete a comment.

        Args:
            comment_id: Comment ID
        """
        await self.client.delete(
            self._repo_path(f"/issues/comments/{comment_id}")
        )

    async def link_to_commit(
        self,
        issue_number: int,
        commit_sha: str,
        description: str | None = None,
    ) -> GitHubComment:
        """Link an issue to a commit.

        Args:
            issue_number: Issue number
            commit_sha: Commit SHA
            description: Optional description

        Returns:
            Created comment with link
        """
        desc = f": {description}" if description else ""
        body = f"Linked to commit {commit_sha}{desc}"

        return await self.add_comment(issue_number, body)

    async def link_to_pr(
        self,
        issue_number: int,
        pr_number: int,
        description: str | None = None,
    ) -> GitHubComment:
        """Link an issue to a pull request.

        Args:
            issue_number: Issue number
            pr_number: Pull request number
            description: Optional description

        Returns:
            Created comment with link
        """
        desc = f": {description}" if description else ""
        body = f"Linked to pull request #{pr_number}{desc}"

        return await self.add_comment(issue_number, body)

    async def find_deployment_commits(
        self,
        since: datetime,
        until: datetime | None = None,
        path: str | None = None,
    ) -> list[dict[str, Any]]:
        """Find commits in a time range.

        Args:
            since: Start time
            until: End time (defaults to now)
            path: Filter to specific path

        Returns:
            List of commits
        """
        params: dict[str, Any] = {
            "since": since.isoformat(),
        }

        if until:
            params["until"] = until.isoformat()
        if path:
            params["path"] = path

        response = await self.client.get(
            self._repo_path("/commits"),
            params=params,
        )

        return response if isinstance(response, list) else []

    async def find_related_prs(
        self,
        since: datetime,
        state: str = "all",
        base: str | None = None,
    ) -> list[dict[str, Any]]:
        """Find pull requests in a time range.

        Args:
            since: Start time
            state: PR state filter (open, closed, all)
            base: Filter by base branch

        Returns:
            List of pull requests
        """
        params: dict[str, Any] = {
            "state": state,
            "sort": "updated",
            "direction": "desc",
        }

        if base:
            params["base"] = base

        response = await self.client.get(
            self._repo_path("/pulls"),
            params=params,
        )

        prs = response if isinstance(response, list) else []

        # Filter by time
        filtered_prs = []
        for pr in prs:
            updated_at = datetime.fromisoformat(
                pr["updated_at"].replace("Z", "+00:00")
            )
            if updated_at >= since:
                filtered_prs.append(pr)

        return filtered_prs

    async def update_incident_status(
        self,
        issue_number: int,
        new_status: str,
    ) -> GitHubIssue:
        """Update incident status labels.

        Args:
            issue_number: Issue number
            new_status: New status (open, investigating, mitigating, resolved)

        Returns:
            Updated issue
        """
        # Get current labels
        issue = await self.get_issue(issue_number)

        # Remove old status labels
        new_labels = [
            label for label in issue.labels
            if not label.startswith("status:")
        ]

        # Add new status label
        new_labels.append(f"status:{new_status.lower()}")

        # Handle resolved state
        if new_status.lower() == "resolved":
            return await self.close_issue(
                issue_number,
                reason=IssueStateReason.COMPLETED,
            )

        return await self.set_labels(issue_number, new_labels)


async def create_incident_issue_from_model(
    client: GitHubClient,
    owner: str,
    repo: str,
    incident: Any,  # Incident model
    ai_analysis: dict[str, Any] | None = None,
) -> GitHubIssue:
    """Create a GitHub issue from an Incident model.

    This is a convenience function that extracts data from the
    incident model and creates a properly formatted issue.

    Args:
        client: GitHub API client
        owner: Repository owner
        repo: Repository name
        incident: Incident model instance
        ai_analysis: Optional AI analysis data

    Returns:
        Created GitHub issue
    """
    manager = GitHubIssuesManager(client, owner, repo)

    # Build timeline entries
    timeline = []
    for event in getattr(incident, "timeline", []):
        timeline.append(
            TimelineEntry(
                timestamp=event.timestamp,
                event=event.description,
                actor=event.actor,
                details=event.details.get("detail") if event.details else None,
            )
        )

    # Build related alerts
    related_alerts = []
    for alert in getattr(incident, "alerts", []):
        related_alerts.append({
            "name": alert.name,
            "severity": alert.severity.value,
            "status": alert.status.value,
        })

    # Determine confidence from AI analysis
    confidence = None
    if ai_analysis:
        confidence = ai_analysis.get("confidence")

    data = IncidentReportData(
        incident_id=incident.id,
        title=incident.title,
        severity=getattr(incident, "priority", "P3").value if hasattr(getattr(incident, "priority", None), "value") else str(getattr(incident, "priority", "P3")),
        priority=getattr(incident, "priority", "P3").value if hasattr(getattr(incident, "priority", None), "value") else str(getattr(incident, "priority", "P3")),
        status=incident.status.value if hasattr(incident.status, "value") else str(incident.status),
        description=incident.description or "No description provided",
        affected_services=list(getattr(incident, "affected_services", [])),
        affected_namespaces=list(getattr(incident, "affected_namespaces", [])),
        root_cause=incident.root_cause,
        root_cause_confidence=confidence,
        remediation_action=incident.remediation_action,
        timeline=timeline,
        log_findings=getattr(incident, "log_findings", []),
        related_alerts=related_alerts,
        created_at=incident.created_at,
    )

    issue = await manager.create_incident_issue(data)

    # Add AI analysis comment if provided
    if ai_analysis and ai_analysis.get("root_cause"):
        await manager.add_ai_analysis_comment(
            issue.number,
            analysis_type="Root Cause Analysis",
            content=ai_analysis["root_cause"],
            confidence=ai_analysis.get("confidence"),
            metadata={
                "Affected Services": ", ".join(ai_analysis.get("affected_services", [])),
                "Suggested Actions": ", ".join(ai_analysis.get("suggested_actions", [])),
            },
        )

    return issue
