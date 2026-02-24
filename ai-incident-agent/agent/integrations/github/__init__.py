"""GitHub integration for KubeAI-Ops AI Incident Agent.

This module provides GitHub Issues integration for creating and managing
incident reports, post-mortems, and bug reports directly from KubeAI-Ops
incidents.

Features:
- Create GitHub issues from incidents
- Add AI analysis as formatted markdown comments
- Auto-apply labels based on severity, service, and incident type
- Link issues to related PRs/commits for deployment-related incidents
- Create post-mortem issues with structured templates
- Support for GitHub Enterprise (custom base URL)

Authentication:
- Personal Access Token (PAT): Set GITHUB_TOKEN environment variable
- GitHub App: Set GITHUB_APP_ID, GITHUB_PRIVATE_KEY, and GITHUB_INSTALLATION_ID

Example usage:

    from agent.integrations.github import (
        GitHubClient,
        GitHubClientConfig,
        GitHubIssuesManager,
        IncidentReportData,
        create_client_from_env,
    )

    # Using environment variables
    client = create_client_from_env()

    # Or with explicit configuration
    config = GitHubClientConfig(
        token="ghp_xxxx",
        default_owner="my-org",
        default_repo="my-repo",
    )
    client = GitHubClient(config)

    async with client:
        # Create issues manager
        manager = GitHubIssuesManager(client, owner="my-org", repo="my-repo")

        # Create an incident issue
        data = IncidentReportData(
            incident_id="inc-12345",
            title="High memory usage on order-service",
            severity="critical",
            priority="P1",
            status="investigating",
            description="Memory usage exceeded 90% threshold...",
            affected_services=["order-service"],
        )
        issue = await manager.create_incident_issue(data)
        print(f"Created issue: {issue.html_url}")

        # Add AI analysis comment
        await manager.add_ai_analysis_comment(
            issue.number,
            analysis_type="Root Cause Analysis",
            content="Memory leak in connection pool...",
            confidence=0.85,
        )

Environment Variables:
    GITHUB_TOKEN: Personal access token for authentication
    GITHUB_APP_ID: GitHub App ID for app authentication
    GITHUB_PRIVATE_KEY: GitHub App private key (PEM format)
    GITHUB_INSTALLATION_ID: GitHub App installation ID
    GITHUB_BASE_URL: Base URL for GitHub Enterprise (default: https://api.github.com)
    GITHUB_DEFAULT_OWNER: Default repository owner
    GITHUB_DEFAULT_REPO: Default repository name
"""

from .client import (
    AuthMethod,
    GitHubAPIError,
    GitHubClient,
    GitHubClientConfig,
    RateLimitError,
    RateLimitInfo,
    AuthenticationError,
    NotFoundError,
    ValidationError,
    create_client_from_env,
)

from .issues import (
    GitHubIssue,
    GitHubComment,
    GitHubLabel,
    GitHubIssuesManager,
    IssueState,
    IssueStateReason,
    DEFAULT_LABELS,
    create_incident_issue_from_model,
)

from .templates import (
    IssueType,
    TimelineEntry,
    ActionItem,
    IncidentReportData,
    PostMortemData,
    BugReportData,
    IncidentReportTemplate,
    PostMortemTemplate,
    BugReportTemplate,
    AIAnalysisCommentTemplate,
    TemplateRenderer,
)

__all__ = [
    # Client
    "AuthMethod",
    "GitHubAPIError",
    "GitHubClient",
    "GitHubClientConfig",
    "RateLimitError",
    "RateLimitInfo",
    "AuthenticationError",
    "NotFoundError",
    "ValidationError",
    "create_client_from_env",
    # Issues
    "GitHubIssue",
    "GitHubComment",
    "GitHubLabel",
    "GitHubIssuesManager",
    "IssueState",
    "IssueStateReason",
    "DEFAULT_LABELS",
    "create_incident_issue_from_model",
    # Templates
    "IssueType",
    "TimelineEntry",
    "ActionItem",
    "IncidentReportData",
    "PostMortemData",
    "BugReportData",
    "IncidentReportTemplate",
    "PostMortemTemplate",
    "BugReportTemplate",
    "AIAnalysisCommentTemplate",
    "TemplateRenderer",
]
