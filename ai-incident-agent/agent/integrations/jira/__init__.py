"""Jira integration for KubeAI-Ops AI incident agent.

This module provides comprehensive Jira integration for the AI incident agent,
supporting both Jira Cloud and Jira Server/Data Center installations.

Features:
- Auto-create post-mortem tickets after incident resolution
- Link KubeAI-Ops incidents to Jira issues bidirectionally
- Add AI analysis as formatted comments with code blocks
- Create follow-up tasks from runbook recommendations
- Support custom fields and issue types
- Template system for different issue types (Post-Mortem, Bug, Task)

Configuration via environment variables:
    JIRA_URL: Jira instance URL (required)
    JIRA_EMAIL: User email for Cloud authentication
    JIRA_API_TOKEN: API token for authentication
    JIRA_USERNAME: Username for Server/DC authentication
    JIRA_PASSWORD: Password for Server/DC authentication
    JIRA_PAT: Personal Access Token for Server/DC
    JIRA_DEFAULT_PROJECT: Default project key
    JIRA_DEPLOYMENT_TYPE: Deployment type (cloud, server, data_center)

Example usage:
    ```python
    from agent.integrations.jira import (
        JiraClient,
        JiraConfig,
        JiraIssueManager,
        create_jira_client,
        create_jira_issue_manager,
    )

    # Using environment variables
    client = await create_jira_client()
    manager = JiraIssueManager(client, default_project="INCIDENTS")

    # Create a post-mortem issue
    issue = await manager.create_post_mortem(
        incident_id="inc-12345678",
        incident_title="API Gateway Outage",
        incident_severity="P1",
        affected_services=["api-gateway", "auth-service"],
        root_cause="Memory leak in connection pooling",
        ai_analysis="Analysis from KubeAI-Ops...",
    )

    # Add AI analysis comment
    await manager.add_ai_analysis_comment(
        issue_key=issue.key,
        analysis_text="Further analysis...",
        confidence=0.85,
    )

    # Create follow-up tasks from runbook
    tasks = await manager.create_follow_up_tasks_from_runbook(
        incident_id="inc-12345678",
        runbook_id="rb-memory-leak",
        runbook_name="Memory Leak Remediation",
        recommendations=[
            {
                "title": "Add memory limits to pods",
                "description": "Configure resource limits...",
                "priority": "High",
            },
        ],
    )

    # Clean up
    await client.close()
    ```
"""

from .client import (
    JiraClient,
    JiraConfig,
    JiraDeploymentType,
    JiraAuthType,
    JiraResponse,
    JiraClientError,
    JiraAuthenticationError,
    JiraRateLimitError,
    JiraNotFoundError,
    JiraValidationError,
    create_jira_client,
)

from .issues import (
    JiraIssue,
    JiraComment,
    JiraIssueManager,
    LinkType,
    create_jira_issue_manager,
)

from .templates import (
    IssueTemplate,
    IssueTemplateType,
    IssuePriority,
    PostMortemTemplate,
    BugTemplate,
    FollowUpTaskTemplate,
    TimelineEntry,
    ActionItem,
    create_post_mortem_template,
    create_bug_template,
    create_follow_up_task_template,
    format_ai_comment,
)

__all__ = [
    # Client
    "JiraClient",
    "JiraConfig",
    "JiraDeploymentType",
    "JiraAuthType",
    "JiraResponse",
    "JiraClientError",
    "JiraAuthenticationError",
    "JiraRateLimitError",
    "JiraNotFoundError",
    "JiraValidationError",
    "create_jira_client",
    # Issues
    "JiraIssue",
    "JiraComment",
    "JiraIssueManager",
    "LinkType",
    "create_jira_issue_manager",
    # Templates
    "IssueTemplate",
    "IssueTemplateType",
    "IssuePriority",
    "PostMortemTemplate",
    "BugTemplate",
    "FollowUpTaskTemplate",
    "TimelineEntry",
    "ActionItem",
    "create_post_mortem_template",
    "create_bug_template",
    "create_follow_up_task_template",
    "format_ai_comment",
]
