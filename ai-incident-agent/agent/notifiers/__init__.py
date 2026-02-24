"""Notifiers module for sending incident notifications.

This module provides notification adapters for various channels including
Slack, PagerDuty, and generic webhooks.
"""

from .base import (
    AffectedService,
    BaseNotifier,
    NotificationPayload,
    NotificationResult,
    NotificationStatus,
    NotifierRegistry,
    RemediationAction,
    RootCause,
    Severity,
)
from .pagerduty import PagerDutyNotifier
from .slack import SlackNotifier
from .slack_notifier import (
    MessageType as SlackMessageType,
    Severity as SlackSeverity,
    SlackNotificationPayload,
    SlackNotificationResult,
    SlackNotifier as SlackWebhookNotifier,
    create_slack_notifier,
)
from .webhook import BatchWebhookNotifier, WebhookNotifier

__all__ = [
    # Base types
    "BaseNotifier",
    "NotificationPayload",
    "NotificationResult",
    "NotificationStatus",
    "NotifierRegistry",
    "Severity",
    "AffectedService",
    "RemediationAction",
    "RootCause",
    # Notifier implementations
    "SlackNotifier",
    "SlackWebhookNotifier",
    "SlackNotificationPayload",
    "SlackNotificationResult",
    "SlackMessageType",
    "SlackSeverity",
    "create_slack_notifier",
    "PagerDutyNotifier",
    "WebhookNotifier",
    "BatchWebhookNotifier",
]
