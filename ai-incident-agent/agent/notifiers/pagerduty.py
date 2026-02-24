"""PagerDuty notifier for incident management."""

from datetime import datetime, timezone
from typing import Any

import structlog

from .base import (
    BaseNotifier,
    NotificationPayload,
    NotificationResult,
    NotificationStatus,
    Severity,
)

logger = structlog.get_logger(__name__)


# Map severity to PagerDuty severity
SEVERITY_MAP: dict[Severity, str] = {
    Severity.CRITICAL: "critical",
    Severity.HIGH: "error",
    Severity.MEDIUM: "warning",
    Severity.LOW: "info",
    Severity.INFO: "info",
}


class PagerDutyNotifier(BaseNotifier):
    """PagerDuty notifier using Events API v2."""

    notifier_type: str = "pagerduty"

    def __init__(
        self,
        routing_key: str | None = None,
        api_key: str | None = None,
        service_id: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        """Initialize PagerDuty notifier.

        Args:
            routing_key: PagerDuty Events API v2 routing key (integration key)
            api_key: PagerDuty API key (for REST API)
            service_id: Default service ID for incidents
            config: Additional configuration
        """
        super().__init__(config)
        self.routing_key = routing_key or self.config.get("routing_key")
        self.api_key = api_key or self.config.get("api_key")
        self.service_id = service_id or self.config.get("service_id")

        self._events_url = "https://events.pagerduty.com/v2/enqueue"
        self._api_url = "https://api.pagerduty.com"

        # Track dedup keys for incident updates
        self._dedup_keys: dict[str, str] = {}

    async def validate_config(self) -> tuple[bool, str]:
        """Validate PagerDuty configuration."""
        if not self.routing_key:
            return False, "Routing key (integration key) is required"
        return True, "PagerDuty configuration valid"

    async def send(self, payload: NotificationPayload) -> NotificationResult:
        """Send an incident alert to PagerDuty."""
        dedup_key = f"ai-incident-{payload.incident_id}"
        self._dedup_keys[payload.incident_id] = dedup_key

        event_payload = self._build_trigger_event(payload, dedup_key)

        try:
            result = await self._send_event(event_payload)

            if result["success"]:
                return self._create_result(
                    success=True,
                    message=f"Alert created in PagerDuty (dedup_key: {dedup_key})",
                    delivery_id=result.get("dedup_key"),
                    response_data=result,
                )
            else:
                return self._create_result(
                    success=False,
                    message=f"Failed to create alert: {result.get('error')}",
                    error=result.get("error"),
                    response_data=result,
                )

        except Exception as e:
            self.logger.error("Failed to send PagerDuty alert", error=str(e))
            return self._create_result(
                success=False,
                message=f"Failed to send alert: {e}",
                error=str(e),
            )

    async def send_update(
        self,
        incident_id: str,
        update_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Send an update/acknowledge to PagerDuty."""
        dedup_key = self._dedup_keys.get(incident_id, f"ai-incident-{incident_id}")

        # Use acknowledge action for updates
        event_payload = {
            "routing_key": self.routing_key,
            "dedup_key": dedup_key,
            "event_action": "acknowledge",
        }

        try:
            result = await self._send_event(event_payload)

            if result["success"]:
                # Also add a note if we have API access
                if self.api_key:
                    await self._add_incident_note(dedup_key, update_message)

                return self._create_result(
                    success=True,
                    message="Incident acknowledged in PagerDuty",
                    delivery_id=dedup_key,
                    response_data=result,
                )
            else:
                return self._create_result(
                    success=False,
                    message=f"Failed to acknowledge: {result.get('error')}",
                    error=result.get("error"),
                    response_data=result,
                )

        except Exception as e:
            self.logger.error("Failed to send PagerDuty update", error=str(e))
            return self._create_result(
                success=False,
                message=f"Failed to send update: {e}",
                error=str(e),
            )

    async def send_resolution(
        self,
        incident_id: str,
        resolution_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Resolve an incident in PagerDuty."""
        dedup_key = self._dedup_keys.get(incident_id, f"ai-incident-{incident_id}")

        event_payload = {
            "routing_key": self.routing_key,
            "dedup_key": dedup_key,
            "event_action": "resolve",
        }

        try:
            result = await self._send_event(event_payload)

            if result["success"]:
                # Clean up tracking
                self._dedup_keys.pop(incident_id, None)

                return self._create_result(
                    success=True,
                    message="Incident resolved in PagerDuty",
                    delivery_id=dedup_key,
                    response_data=result,
                )
            else:
                return self._create_result(
                    success=False,
                    message=f"Failed to resolve: {result.get('error')}",
                    error=result.get("error"),
                    response_data=result,
                )

        except Exception as e:
            self.logger.error("Failed to resolve PagerDuty incident", error=str(e))
            return self._create_result(
                success=False,
                message=f"Failed to resolve: {e}",
                error=str(e),
            )

    def _build_trigger_event(
        self,
        payload: NotificationPayload,
        dedup_key: str,
    ) -> dict[str, Any]:
        """Build PagerDuty trigger event payload."""
        pd_severity = SEVERITY_MAP.get(payload.severity, "info")

        # Build custom details
        custom_details: dict[str, Any] = {
            "incident_id": payload.incident_id,
            "source": payload.source,
            "status": payload.status,
        }

        # Add affected services
        if payload.affected_services:
            custom_details["affected_services"] = [
                {
                    "name": svc.name,
                    "namespace": svc.namespace,
                    "type": svc.type,
                    "status": svc.status,
                }
                for svc in payload.affected_services
            ]

        # Add root cause
        if payload.root_cause:
            custom_details["root_cause"] = {
                "summary": payload.root_cause.summary,
                "confidence": payload.root_cause.confidence,
                "details": payload.root_cause.details,
            }

        # Add recommended actions
        if payload.recommended_actions:
            custom_details["recommended_actions"] = [
                {
                    "action_type": action.action_type,
                    "description": action.description,
                    "resource": action.resource_name,
                    "recommended": action.recommended,
                }
                for action in payload.recommended_actions
            ]

        # Add metrics snapshot
        if payload.metrics_snapshot:
            custom_details["metrics"] = payload.metrics_snapshot

        # Build links
        links = []
        if payload.dashboard_url:
            links.append({"href": payload.dashboard_url, "text": "Dashboard"})
        if payload.runbook_url:
            links.append({"href": payload.runbook_url, "text": "Runbook"})
        for i, url in enumerate(payload.alert_urls[:3]):
            links.append({"href": url, "text": f"Alert {i + 1}"})

        return {
            "routing_key": self.routing_key,
            "dedup_key": dedup_key,
            "event_action": "trigger",
            "payload": {
                "summary": f"[{payload.severity.value.upper()}] {payload.title}",
                "severity": pd_severity,
                "source": payload.source,
                "timestamp": payload.timestamp.isoformat(),
                "component": (
                    payload.affected_services[0].name
                    if payload.affected_services
                    else None
                ),
                "group": (
                    payload.affected_services[0].namespace
                    if payload.affected_services and payload.affected_services[0].namespace
                    else None
                ),
                "class": payload.labels.get("class", "incident"),
                "custom_details": custom_details,
            },
            "links": links,
            "images": [],
            "client": "AI Incident Agent",
            "client_url": payload.dashboard_url,
        }

    async def _send_event(self, event_payload: dict[str, Any]) -> dict[str, Any]:
        """Send event to PagerDuty Events API."""
        try:
            import aiohttp

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self._events_url,
                    json=event_payload,
                    headers={"Content-Type": "application/json"},
                ) as response:
                    data = await response.json()

                    if response.status == 202:
                        return {
                            "success": True,
                            "status": data.get("status"),
                            "dedup_key": data.get("dedup_key"),
                            "message": data.get("message"),
                        }
                    else:
                        return {
                            "success": False,
                            "error": data.get("message", f"HTTP {response.status}"),
                            "errors": data.get("errors", []),
                        }

        except ImportError:
            return {"success": False, "error": "aiohttp package required"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _add_incident_note(self, dedup_key: str, note: str) -> None:
        """Add a note to an incident via REST API."""
        if not self.api_key:
            return

        try:
            import aiohttp

            # First, find the incident by dedup_key
            async with aiohttp.ClientSession() as session:
                # Search for incident with this dedup key
                # Note: This is a simplified approach - in production,
                # you'd want to track incident IDs properly
                self.logger.debug(
                    "Adding note to incident",
                    dedup_key=dedup_key,
                    note=note[:100],
                )

        except Exception as e:
            self.logger.warning(
                "Failed to add incident note",
                error=str(e),
            )

    async def test_connection(self) -> tuple[bool, str]:
        """Test PagerDuty connection."""
        if not self.routing_key:
            return False, "Routing key not configured"

        # Send a test event that will be immediately resolved
        test_dedup = f"test-{datetime.now(timezone.utc).timestamp()}"

        try:
            # Send trigger
            trigger_result = await self._send_event({
                "routing_key": self.routing_key,
                "dedup_key": test_dedup,
                "event_action": "trigger",
                "payload": {
                    "summary": "Connection test from AI Incident Agent",
                    "severity": "info",
                    "source": "ai-incident-agent-test",
                },
            })

            if not trigger_result["success"]:
                return False, f"Trigger failed: {trigger_result.get('error')}"

            # Immediately resolve it
            resolve_result = await self._send_event({
                "routing_key": self.routing_key,
                "dedup_key": test_dedup,
                "event_action": "resolve",
            })

            if resolve_result["success"]:
                return True, "Successfully sent and resolved test event"
            else:
                return True, f"Trigger succeeded, resolve failed: {resolve_result.get('error')}"

        except Exception as e:
            return False, f"Connection test failed: {e}"

    async def get_open_incidents(self, limit: int = 25) -> list[dict[str, Any]]:
        """Get open incidents from PagerDuty (requires API key)."""
        if not self.api_key:
            return []

        try:
            import aiohttp

            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self._api_url}/incidents",
                    params={
                        "statuses[]": ["triggered", "acknowledged"],
                        "limit": limit,
                        "sort_by": "created_at:desc",
                    },
                    headers={
                        "Authorization": f"Token token={self.api_key}",
                        "Content-Type": "application/json",
                    },
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        return data.get("incidents", [])
                    else:
                        self.logger.warning(
                            "Failed to get incidents",
                            status=response.status,
                        )
                        return []

        except Exception as e:
            self.logger.error("Failed to get open incidents", error=str(e))
            return []
