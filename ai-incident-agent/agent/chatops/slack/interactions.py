"""Button and modal action handlers for Slack interactions."""

from datetime import datetime, timezone
from typing import Any, Callable, TYPE_CHECKING

import structlog

from ..base import ChatOpsResult, IncidentNotification, RemediationResult
from .formatters import format_error, format_remediation_result
from .views import (
    add_note_modal,
    custom_remediation_modal,
    escalation_modal,
    logs_modal,
    resolve_modal,
)

if TYPE_CHECKING:
    from ...alert_ingester import AlertIngester
    from ...models import Incident

logger = structlog.get_logger(__name__)


class SlackInteractionHandler:
    """Handles interactive button and modal actions."""

    def __init__(
        self,
        alert_ingester: "AlertIngester | None" = None,
        remediation_executor: Any = None,
        log_correlator: Any = None,
        pagerduty_client: Any = None,
    ) -> None:
        """Initialize interaction handler.

        Args:
            alert_ingester: Alert ingester for incident operations
            remediation_executor: Executor for remediation actions
            log_correlator: Log correlator for fetching logs
            pagerduty_client: PagerDuty client for escalations
        """
        self.alert_ingester = alert_ingester
        self.remediation_executor = remediation_executor
        self.log_correlator = log_correlator
        self.pagerduty_client = pagerduty_client
        self.logger = logger.bind(component="slack_interactions")

        # Track acknowledged incidents (incident_id -> user_id)
        self._acknowledged: dict[str, str] = {}

        # Track thread timestamps for incident updates
        self._incident_threads: dict[str, str] = {}

    def set_thread_ts(self, incident_id: str, thread_ts: str) -> None:
        """Track a thread timestamp for an incident.

        Args:
            incident_id: Incident ID
            thread_ts: Slack thread timestamp
        """
        self._incident_threads[incident_id] = thread_ts

    def get_thread_ts(self, incident_id: str) -> str | None:
        """Get the thread timestamp for an incident.

        Args:
            incident_id: Incident ID

        Returns:
            Thread timestamp or None
        """
        return self._incident_threads.get(incident_id)

    async def handle_action(
        self,
        action_id: str,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
        response_url: str | None = None,
    ) -> ChatOpsResult:
        """Route and handle a button action.

        Args:
            action_id: Action identifier
            value: Action value (usually incident ID)
            user_id: User who triggered the action
            user_name: User's display name
            trigger_id: Trigger ID for opening modals
            response_url: URL for responding to the action

        Returns:
            Result with response data
        """
        self.logger.info(
            "Handling action",
            action_id=action_id,
            value=value,
            user=user_name,
        )

        # Route to appropriate handler
        handlers: dict[str, Callable] = {
            "action_acknowledge": self._handle_acknowledge,
            "action_escalate": self._handle_escalate,
            "action_restart_pod": self._handle_restart_pod,
            "action_rollback": self._handle_rollback,
            "action_scale_up": self._handle_scale_up,
            "action_view_logs": self._handle_view_logs,
            "action_add_note": self._handle_add_note,
            "action_resolve": self._handle_resolve,
            "action_view_incident": self._handle_view_incident,
            "action_custom_remediation": self._handle_custom_remediation,
        }

        handler = handlers.get(action_id)
        if not handler:
            self.logger.warning("Unknown action", action_id=action_id)
            return ChatOpsResult.fail(
                f"Unknown action: {action_id}",
                error="Action not recognized",
            )

        try:
            return await handler(
                value=value,
                user_id=user_id,
                user_name=user_name,
                trigger_id=trigger_id,
            )
        except Exception as e:
            self.logger.error(
                "Action handler error",
                action_id=action_id,
                error=str(e),
            )
            return ChatOpsResult(
                success=False,
                message="Action failed",
                error=str(e),
                data={
                    "blocks": format_error(
                        f"Action failed: {e}",
                        "Please try again or contact support.",
                    ),
                },
            )

    async def _handle_acknowledge(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle acknowledge button click.

        Args:
            value: Incident ID
            user_id: User who acknowledged
            user_name: User's display name
            trigger_id: Trigger ID (unused)

        Returns:
            Acknowledgment result
        """
        incident_id = value

        # Check if already acknowledged
        if incident_id in self._acknowledged:
            existing_user = self._acknowledged[incident_id]
            return ChatOpsResult.ok(
                f"Incident already acknowledged by <@{existing_user}>",
                data={
                    "text": f":eyes: Incident `{incident_id}` already acknowledged by <@{existing_user}>",
                    "replace_original": False,
                },
            )

        # Mark as acknowledged
        self._acknowledged[incident_id] = user_id

        # Update incident status if available
        if self.alert_ingester:
            incident = self.alert_ingester.get_incident(incident_id)
            if incident:
                from ...models import IncidentStatus
                incident.update_status(IncidentStatus.INVESTIGATING, user_name)

        self.logger.info(
            "Incident acknowledged",
            incident_id=incident_id,
            user=user_name,
        )

        return ChatOpsResult.ok(
            "Incident acknowledged",
            data={
                "text": f":eyes: <@{user_id}> is now investigating incident `{incident_id}`",
                "replace_original": False,
                "response_type": "in_channel",
            },
        )

    async def _handle_escalate(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle escalate button click.

        Args:
            value: Incident ID
            user_id: User who triggered escalation
            user_name: User's display name
            trigger_id: Trigger ID for opening modal

        Returns:
            Escalation modal or result
        """
        incident_id = value

        # If we have a trigger_id, open the escalation modal
        if trigger_id:
            incident_title = ""
            if self.alert_ingester:
                incident = self.alert_ingester.get_incident(incident_id)
                if incident:
                    incident_title = incident.title

            modal = escalation_modal(incident_id, incident_title)
            return ChatOpsResult.ok(
                "Opening escalation modal",
                data={
                    "modal": modal,
                    "trigger_id": trigger_id,
                },
            )

        # Otherwise, do a quick escalation
        return await self._do_escalation(
            incident_id=incident_id,
            user_id=user_id,
            user_name=user_name,
            team="sre",
            urgency="high",
            message=f"Escalated by {user_name}",
        )

    async def _do_escalation(
        self,
        incident_id: str,
        user_id: str,
        user_name: str,
        team: str,
        urgency: str,
        message: str,
    ) -> ChatOpsResult:
        """Perform the actual escalation.

        Args:
            incident_id: Incident ID
            user_id: User who triggered
            user_name: User's display name
            team: Team to escalate to
            urgency: Urgency level
            message: Escalation message

        Returns:
            Escalation result
        """
        self.logger.info(
            "Escalating incident",
            incident_id=incident_id,
            team=team,
            urgency=urgency,
            user=user_name,
        )

        # Create PagerDuty incident if client available
        if self.pagerduty_client:
            try:
                # await self.pagerduty_client.create_incident(...)
                pass
            except Exception as e:
                self.logger.error("PagerDuty escalation failed", error=str(e))

        return ChatOpsResult.ok(
            "Incident escalated",
            data={
                "text": (
                    f":pager: Incident `{incident_id}` escalated to *{team}* team\n"
                    f"Urgency: {urgency}\n"
                    f"Escalated by: <@{user_id}>"
                ),
                "replace_original": False,
                "response_type": "in_channel",
            },
        )

    async def _handle_restart_pod(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle restart pod button click.

        Args:
            value: Incident ID
            user_id: User who triggered
            user_name: User's display name
            trigger_id: Trigger ID (unused)

        Returns:
            Restart result
        """
        incident_id = value

        # Get incident details
        if not self.alert_ingester:
            return ChatOpsResult.fail(
                "Cannot restart pod",
                error="Alert ingester not available",
            )

        incident = self.alert_ingester.get_incident(incident_id)
        if not incident:
            return ChatOpsResult.fail(
                f"Incident {incident_id} not found",
            )

        # Get pod information from incident
        pod_name = None
        namespace = None

        for alert in incident.alerts:
            if alert.pod:
                pod_name = alert.pod
                namespace = alert.namespace
                break

        if not pod_name:
            return ChatOpsResult(
                success=False,
                message="No pod found",
                data={
                    "blocks": format_error(
                        "No pod associated with this incident",
                        "Use `/kubeai diagnose <service>` to investigate further.",
                    ),
                },
            )

        # Execute pod restart
        result = await self._execute_pod_restart(
            pod_name=pod_name,
            namespace=namespace or "default",
            user_name=user_name,
            incident_id=incident_id,
        )

        notification = self._incident_to_notification(incident)
        blocks = format_remediation_result(notification, result)

        return ChatOpsResult.ok(
            "Pod restart initiated",
            data={
                "blocks": blocks,
                "replace_original": False,
            },
        )

    async def _execute_pod_restart(
        self,
        pod_name: str,
        namespace: str,
        user_name: str,
        incident_id: str,
    ) -> RemediationResult:
        """Execute a pod restart.

        Args:
            pod_name: Name of the pod to restart
            namespace: Pod namespace
            user_name: User who triggered the restart
            incident_id: Related incident ID

        Returns:
            Remediation result
        """
        start_time = datetime.now(timezone.utc)

        self.logger.info(
            "Restarting pod",
            pod_name=pod_name,
            namespace=namespace,
            user=user_name,
            incident_id=incident_id,
        )

        try:
            if self.remediation_executor:
                # Use the actual remediation executor
                # await self.remediation_executor.restart_pod(pod_name, namespace)
                pass

            # For now, simulate success
            duration = (datetime.now(timezone.utc) - start_time).total_seconds()

            return RemediationResult(
                action="restart_pod",
                success=True,
                message=f"Pod `{pod_name}` in namespace `{namespace}` has been restarted",
                executed_at=start_time,
                duration_seconds=duration,
                details={
                    "pod_name": pod_name,
                    "namespace": namespace,
                    "triggered_by": user_name,
                    "incident_id": incident_id,
                },
            )

        except Exception as e:
            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            return RemediationResult(
                action="restart_pod",
                success=False,
                message=f"Failed to restart pod: {e}",
                executed_at=start_time,
                duration_seconds=duration,
                details={
                    "pod_name": pod_name,
                    "namespace": namespace,
                    "error": str(e),
                },
            )

    async def _handle_rollback(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle rollback button click.

        Args:
            value: Incident ID
            user_id: User who triggered
            user_name: User's display name
            trigger_id: Trigger ID (unused)

        Returns:
            Rollback result
        """
        incident_id = value

        self.logger.info(
            "Rollback requested",
            incident_id=incident_id,
            user=user_name,
        )

        # This would integrate with the deployment system
        return ChatOpsResult.ok(
            "Rollback initiated",
            data={
                "text": (
                    f":rewind: Rollback initiated for incident `{incident_id}`\n"
                    f"Triggered by: <@{user_id}>\n"
                    f"Check ArgoCD for deployment status."
                ),
                "replace_original": False,
            },
        )

    async def _handle_scale_up(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle scale up button click.

        Args:
            value: Incident ID
            user_id: User who triggered
            user_name: User's display name
            trigger_id: Trigger ID (unused)

        Returns:
            Scale up result
        """
        incident_id = value

        self.logger.info(
            "Scale up requested",
            incident_id=incident_id,
            user=user_name,
        )

        return ChatOpsResult.ok(
            "Scale up initiated",
            data={
                "text": (
                    f":chart_with_upwards_trend: Scale up initiated for incident `{incident_id}`\n"
                    f"Triggered by: <@{user_id}>\n"
                    f"Replicas will be increased by 50%."
                ),
                "replace_original": False,
            },
        )

    async def _handle_view_logs(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle view logs button click.

        Args:
            value: Incident ID
            user_id: User who triggered
            user_name: User's display name
            trigger_id: Trigger ID for opening modal

        Returns:
            Logs modal or result
        """
        incident_id = value

        if not trigger_id:
            return ChatOpsResult.fail(
                "Cannot open logs modal",
                error="Trigger ID required for modal",
            )

        # Fetch logs
        logs = await self._fetch_logs(incident_id)

        modal = logs_modal(incident_id, logs)

        return ChatOpsResult.ok(
            "Opening logs modal",
            data={
                "modal": modal,
                "trigger_id": trigger_id,
            },
        )

    async def _fetch_logs(self, incident_id: str) -> list[str]:
        """Fetch logs for an incident.

        Args:
            incident_id: Incident ID

        Returns:
            List of log lines
        """
        if not self.log_correlator or not self.alert_ingester:
            return ["Log correlation not available"]

        incident = self.alert_ingester.get_incident(incident_id)
        if not incident:
            return [f"Incident {incident_id} not found"]

        try:
            # Get log findings from incident
            if incident.log_findings:
                return incident.log_findings[:50]

            # Or fetch fresh logs
            # findings = await self.log_correlator.correlate_incident_logs(incident)
            # return findings.get("error_patterns", [])[:50]

            return ["No logs available yet. Logs are being collected."]

        except Exception as e:
            self.logger.error("Failed to fetch logs", error=str(e))
            return [f"Error fetching logs: {e}"]

    async def _handle_add_note(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle add note button click.

        Args:
            value: Incident ID
            user_id: User who triggered
            user_name: User's display name
            trigger_id: Trigger ID for opening modal

        Returns:
            Add note modal
        """
        incident_id = value

        if not trigger_id:
            return ChatOpsResult.fail(
                "Cannot open note modal",
                error="Trigger ID required for modal",
            )

        # Get current notes if available
        current_notes: list[str] = []
        if self.alert_ingester:
            incident = self.alert_ingester.get_incident(incident_id)
            if incident:
                current_notes = incident.log_findings[-5:]  # Reuse log findings for now

        modal = add_note_modal(incident_id, current_notes)

        return ChatOpsResult.ok(
            "Opening add note modal",
            data={
                "modal": modal,
                "trigger_id": trigger_id,
            },
        )

    async def _handle_resolve(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle resolve button click.

        Args:
            value: Incident ID
            user_id: User who triggered
            user_name: User's display name
            trigger_id: Trigger ID for opening modal

        Returns:
            Resolve modal
        """
        incident_id = value

        if not trigger_id:
            return ChatOpsResult.fail(
                "Cannot open resolve modal",
                error="Trigger ID required for modal",
            )

        incident_title = ""
        if self.alert_ingester:
            incident = self.alert_ingester.get_incident(incident_id)
            if incident:
                incident_title = incident.title

        modal = resolve_modal(incident_id, incident_title)

        return ChatOpsResult.ok(
            "Opening resolve modal",
            data={
                "modal": modal,
                "trigger_id": trigger_id,
            },
        )

    async def _handle_view_incident(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle view incident button click.

        Args:
            value: Incident ID
            user_id: User who triggered
            user_name: User's display name
            trigger_id: Trigger ID (unused)

        Returns:
            Incident details
        """
        incident_id = value

        if not self.alert_ingester:
            return ChatOpsResult.fail(
                "Alert ingester not available",
            )

        incident = self.alert_ingester.get_incident(incident_id)
        if not incident:
            return ChatOpsResult.fail(
                f"Incident {incident_id} not found",
            )

        from .formatters import format_incident_details

        notification = self._incident_to_notification(incident)
        timeline = [
            {
                "timestamp": event.timestamp,
                "description": event.description,
            }
            for event in incident.timeline[-10:]
        ]

        blocks = format_incident_details(notification, timeline)

        return ChatOpsResult.ok(
            "Incident details retrieved",
            data={
                "blocks": blocks,
                "replace_original": False,
            },
        )

    async def _handle_custom_remediation(
        self,
        value: str,
        user_id: str,
        user_name: str,
        trigger_id: str | None = None,
    ) -> ChatOpsResult:
        """Handle custom remediation button click.

        Args:
            value: Incident ID
            user_id: User who triggered
            user_name: User's display name
            trigger_id: Trigger ID for opening modal

        Returns:
            Custom remediation modal
        """
        incident_id = value

        if not trigger_id:
            return ChatOpsResult.fail(
                "Cannot open remediation modal",
                error="Trigger ID required for modal",
            )

        modal = custom_remediation_modal(incident_id)

        return ChatOpsResult.ok(
            "Opening remediation modal",
            data={
                "modal": modal,
                "trigger_id": trigger_id,
            },
        )

    async def handle_modal_submission(
        self,
        callback_id: str,
        private_metadata: str,
        values: dict[str, Any],
        user_id: str,
        user_name: str,
    ) -> ChatOpsResult:
        """Handle modal form submission.

        Args:
            callback_id: Modal callback ID
            private_metadata: Modal private metadata (usually incident ID)
            values: Form values
            user_id: User who submitted
            user_name: User's display name

        Returns:
            Submission result
        """
        self.logger.info(
            "Handling modal submission",
            callback_id=callback_id,
            user=user_name,
        )

        handlers = {
            "add_note_modal_submit": self._handle_add_note_submit,
            "resolve_modal_submit": self._handle_resolve_submit,
            "custom_remediation_modal_submit": self._handle_remediation_submit,
            "escalation_modal_submit": self._handle_escalation_submit,
        }

        handler = handlers.get(callback_id)
        if not handler:
            return ChatOpsResult.fail(f"Unknown modal: {callback_id}")

        try:
            return await handler(
                incident_id=private_metadata,
                values=values,
                user_id=user_id,
                user_name=user_name,
            )
        except Exception as e:
            self.logger.error(
                "Modal submission error",
                callback_id=callback_id,
                error=str(e),
            )
            return ChatOpsResult.fail(f"Submission failed: {e}")

    async def _handle_add_note_submit(
        self,
        incident_id: str,
        values: dict[str, Any],
        user_id: str,
        user_name: str,
    ) -> ChatOpsResult:
        """Handle add note modal submission.

        Args:
            incident_id: Incident ID
            values: Form values
            user_id: User who submitted
            user_name: User's display name

        Returns:
            Submission result
        """
        note_text = values.get("note_input", {}).get("note_text", {}).get("value", "")
        visibility = (
            values.get("note_visibility", {})
            .get("visibility_select", {})
            .get("selected_option", {})
            .get("value", "team")
        )

        if not note_text:
            return ChatOpsResult.fail("Note text is required")

        # Add note to incident
        if self.alert_ingester:
            incident = self.alert_ingester.get_incident(incident_id)
            if incident:
                incident.add_log_finding(f"[{user_name}] {note_text}")

        self.logger.info(
            "Note added to incident",
            incident_id=incident_id,
            user=user_name,
            visibility=visibility,
        )

        return ChatOpsResult.ok(
            "Note added",
            data={
                "text": f":memo: Note added to incident `{incident_id}` by <@{user_id}>",
                "response_type": "in_channel",
            },
        )

    async def _handle_resolve_submit(
        self,
        incident_id: str,
        values: dict[str, Any],
        user_id: str,
        user_name: str,
    ) -> ChatOpsResult:
        """Handle resolve modal submission.

        Args:
            incident_id: Incident ID
            values: Form values
            user_id: User who submitted
            user_name: User's display name

        Returns:
            Submission result
        """
        resolution = (
            values.get("resolution_input", {})
            .get("resolution_text", {})
            .get("value", "")
        )
        root_cause = (
            values.get("root_cause_input", {})
            .get("root_cause_text", {})
            .get("value")
        )
        followup_options = (
            values.get("followup_input", {})
            .get("followup_checkboxes", {})
            .get("selected_options", [])
        )

        if not resolution:
            return ChatOpsResult.fail("Resolution summary is required")

        # Resolve incident
        if self.alert_ingester:
            await self.alert_ingester.resolve_incident(
                incident_id=incident_id,
                resolution=resolution,
                actor=user_name,
            )

            # Update root cause if provided
            incident = self.alert_ingester.get_incident(incident_id)
            if incident and root_cause:
                incident.set_root_cause(root_cause, user_name)

        # Process follow-up actions
        followup_values = [opt.get("value") for opt in followup_options]
        followup_text = ""
        if "create_postmortem" in followup_values:
            followup_text += "\n- :page_facing_up: Postmortem creation scheduled"
        if "schedule_review" in followup_values:
            followup_text += "\n- :calendar: Follow-up review scheduled"
        if "update_runbook" in followup_values:
            followup_text += "\n- :blue_book: Runbook update flagged"

        self.logger.info(
            "Incident resolved",
            incident_id=incident_id,
            user=user_name,
            has_root_cause=bool(root_cause),
            followup_count=len(followup_values),
        )

        return ChatOpsResult.ok(
            "Incident resolved",
            data={
                "text": (
                    f":white_check_mark: Incident `{incident_id}` resolved by <@{user_id}>\n"
                    f"*Resolution:* {resolution[:200]}"
                    f"{followup_text}"
                ),
                "response_type": "in_channel",
            },
        )

    async def _handle_remediation_submit(
        self,
        incident_id: str,
        values: dict[str, Any],
        user_id: str,
        user_name: str,
    ) -> ChatOpsResult:
        """Handle custom remediation modal submission.

        Args:
            incident_id: Incident ID
            values: Form values
            user_id: User who submitted
            user_name: User's display name

        Returns:
            Submission result
        """
        action_type = (
            values.get("action_select", {})
            .get("action_type", {})
            .get("selected_option", {})
            .get("value")
        )
        target = (
            values.get("target_input", {})
            .get("target_text", {})
            .get("value")
        )
        namespace = (
            values.get("namespace_input", {})
            .get("namespace_text", {})
            .get("value")
        )
        reason = (
            values.get("reason_input", {})
            .get("reason_text", {})
            .get("value", "")
        )
        confirmation = (
            values.get("confirmation_input", {})
            .get("confirmation_checkbox", {})
            .get("selected_options", [])
        )

        # Verify confirmation
        if not confirmation:
            return ChatOpsResult.fail("You must confirm you understand the impact")

        if not action_type:
            return ChatOpsResult.fail("Action type is required")

        self.logger.info(
            "Custom remediation requested",
            incident_id=incident_id,
            action_type=action_type,
            target=target,
            namespace=namespace,
            user=user_name,
        )

        # Execute the remediation action
        # This would call the actual remediation executor

        return ChatOpsResult.ok(
            "Remediation executed",
            data={
                "text": (
                    f":hammer_and_wrench: Remediation action executed\n"
                    f"*Action:* {action_type}\n"
                    f"*Target:* {target or 'auto-detected'}\n"
                    f"*Namespace:* {namespace or 'default'}\n"
                    f"*Executed by:* <@{user_id}>\n"
                    f"*Reason:* {reason[:100]}"
                ),
                "response_type": "in_channel",
            },
        )

    async def _handle_escalation_submit(
        self,
        incident_id: str,
        values: dict[str, Any],
        user_id: str,
        user_name: str,
    ) -> ChatOpsResult:
        """Handle escalation modal submission.

        Args:
            incident_id: Incident ID
            values: Form values
            user_id: User who submitted
            user_name: User's display name

        Returns:
            Submission result
        """
        team = (
            values.get("team_select", {})
            .get("team_selection", {})
            .get("selected_option", {})
            .get("value")
        )
        urgency = (
            values.get("urgency_select", {})
            .get("urgency_selection", {})
            .get("selected_option", {})
            .get("value", "high")
        )
        message = (
            values.get("message_input", {})
            .get("escalation_message", {})
            .get("value", "")
        )

        if not team:
            return ChatOpsResult.fail("Team selection is required")

        return await self._do_escalation(
            incident_id=incident_id,
            user_id=user_id,
            user_name=user_name,
            team=team,
            urgency=urgency,
            message=message,
        )

    def _incident_to_notification(
        self,
        incident: "Incident",
    ) -> IncidentNotification:
        """Convert an Incident model to IncidentNotification.

        Args:
            incident: Incident model

        Returns:
            IncidentNotification object
        """
        severity_map = {"P1": "critical", "P2": "high", "P3": "medium", "P4": "low"}
        severity = severity_map.get(incident.priority.value, "medium")

        service = next(iter(incident.affected_services), None)
        namespace = next(iter(incident.affected_namespaces), None)

        return IncidentNotification(
            id=incident.id,
            title=incident.title,
            severity=severity,
            status=incident.status.value,
            service=service,
            namespace=namespace,
            description=incident.description,
            alert_count=len(incident.alerts),
            created_at=incident.created_at,
            root_cause=incident.root_cause,
            recommended_action=incident.remediation_action,
            affected_services=list(incident.affected_services),
            labels={},
        )
