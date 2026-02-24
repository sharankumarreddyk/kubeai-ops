"""External service integrations for KubeAI-Ops AI Incident Agent.

This package provides integrations with external incident management,
notification, and on-call scheduling services.

Available integrations:
- pagerduty: PagerDuty incident management and on-call integration
- opsgenie: OpsGenie alert and schedule management
- jira: Jira issue tracking integration
- github: GitHub Issues integration
- datadog: Datadog metrics and events integration
"""

from . import pagerduty
from . import opsgenie
from . import jira
from . import github
from . import datadog

__all__ = ["pagerduty", "opsgenie", "jira", "github", "datadog"]
