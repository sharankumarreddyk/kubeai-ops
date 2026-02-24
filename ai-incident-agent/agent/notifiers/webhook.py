"""Generic webhook notifier for custom integrations."""

import hashlib
import hmac
import json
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


class WebhookNotifier(BaseNotifier):
    """Generic webhook notifier for custom integrations."""

    notifier_type: str = "webhook"

    def __init__(
        self,
        url: str | None = None,
        method: str = "POST",
        headers: dict[str, str] | None = None,
        secret: str | None = None,
        signature_header: str = "X-Signature-SHA256",
        timeout: int = 30,
        retry_count: int = 3,
        config: dict[str, Any] | None = None,
    ) -> None:
        """Initialize webhook notifier.

        Args:
            url: Webhook URL
            method: HTTP method (POST, PUT)
            headers: Custom headers to include
            secret: Secret for HMAC signature
            signature_header: Header name for signature
            timeout: Request timeout in seconds
            retry_count: Number of retries on failure
            config: Additional configuration
        """
        super().__init__(config)
        self.url = url or self.config.get("url")
        self.method = method or self.config.get("method", "POST")
        self.headers = headers or self.config.get("headers", {})
        self.secret = secret or self.config.get("secret")
        self.signature_header = signature_header or self.config.get(
            "signature_header", "X-Signature-SHA256"
        )
        self.timeout = timeout or self.config.get("timeout", 30)
        self.retry_count = retry_count or self.config.get("retry_count", 3)

    async def validate_config(self) -> tuple[bool, str]:
        """Validate webhook configuration."""
        if not self.url:
            return False, "Webhook URL is required"
        if self.method not in ["POST", "PUT", "PATCH"]:
            return False, f"Invalid HTTP method: {self.method}"
        return True, "Webhook configuration valid"

    async def send(self, payload: NotificationPayload) -> NotificationResult:
        """Send incident notification via webhook."""
        webhook_payload = self._build_payload(payload, "incident.created")

        result = await self._send_webhook(webhook_payload)

        if result["success"]:
            return self._create_result(
                success=True,
                message="Notification sent via webhook",
                delivery_id=result.get("request_id"),
                response_data=result,
            )
        else:
            return self._create_result(
                success=False,
                message=f"Webhook failed: {result.get('error')}",
                error=result.get("error"),
                response_data=result,
                status=NotificationStatus.FAILED,
            )

    async def send_update(
        self,
        incident_id: str,
        update_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Send update via webhook."""
        webhook_payload = self._build_update_payload(
            incident_id, update_message, payload, "incident.updated"
        )

        result = await self._send_webhook(webhook_payload)

        if result["success"]:
            return self._create_result(
                success=True,
                message="Update sent via webhook",
                delivery_id=result.get("request_id"),
                response_data=result,
            )
        else:
            return self._create_result(
                success=False,
                message=f"Webhook failed: {result.get('error')}",
                error=result.get("error"),
                response_data=result,
            )

    async def send_resolution(
        self,
        incident_id: str,
        resolution_message: str,
        payload: NotificationPayload | None = None,
    ) -> NotificationResult:
        """Send resolution via webhook."""
        webhook_payload = self._build_update_payload(
            incident_id, resolution_message, payload, "incident.resolved"
        )

        result = await self._send_webhook(webhook_payload)

        if result["success"]:
            return self._create_result(
                success=True,
                message="Resolution sent via webhook",
                delivery_id=result.get("request_id"),
                response_data=result,
            )
        else:
            return self._create_result(
                success=False,
                message=f"Webhook failed: {result.get('error')}",
                error=result.get("error"),
                response_data=result,
            )

    def _build_payload(
        self,
        payload: NotificationPayload,
        event_type: str,
    ) -> dict[str, Any]:
        """Build webhook payload from notification."""
        return {
            "event_type": event_type,
            "event_time": datetime.now(timezone.utc).isoformat(),
            "incident": {
                "id": payload.incident_id,
                "title": payload.title,
                "description": payload.description,
                "severity": payload.severity.value,
                "status": payload.status,
                "source": payload.source,
                "timestamp": payload.timestamp.isoformat(),
                "affected_services": [
                    {
                        "name": svc.name,
                        "namespace": svc.namespace,
                        "type": svc.type,
                        "status": svc.status,
                        "metadata": svc.metadata,
                    }
                    for svc in payload.affected_services
                ],
                "root_cause": (
                    {
                        "summary": payload.root_cause.summary,
                        "confidence": payload.root_cause.confidence,
                        "details": payload.root_cause.details,
                        "evidence": payload.root_cause.evidence,
                        "related_metrics": payload.root_cause.related_metrics,
                    }
                    if payload.root_cause
                    else None
                ),
                "recommended_actions": [
                    {
                        "action_id": action.action_id,
                        "action_type": action.action_type,
                        "description": action.description,
                        "resource_name": action.resource_name,
                        "namespace": action.namespace,
                        "parameters": action.parameters,
                        "recommended": action.recommended,
                        "requires_approval": action.requires_approval,
                    }
                    for action in payload.recommended_actions
                ],
                "metrics_snapshot": payload.metrics_snapshot,
                "logs_excerpt": payload.logs_excerpt,
                "related_incidents": payload.related_incidents,
                "links": {
                    "dashboard": payload.dashboard_url,
                    "runbook": payload.runbook_url,
                    "alerts": payload.alert_urls,
                },
                "labels": payload.labels,
                "annotations": payload.annotations,
            },
        }

    def _build_update_payload(
        self,
        incident_id: str,
        message: str,
        payload: NotificationPayload | None,
        event_type: str,
    ) -> dict[str, Any]:
        """Build webhook payload for updates."""
        result: dict[str, Any] = {
            "event_type": event_type,
            "event_time": datetime.now(timezone.utc).isoformat(),
            "incident_id": incident_id,
            "message": message,
        }

        if payload:
            result["incident"] = {
                "id": payload.incident_id,
                "title": payload.title,
                "severity": payload.severity.value,
                "status": payload.status,
            }

        return result

    def _compute_signature(self, payload_bytes: bytes) -> str:
        """Compute HMAC signature for payload."""
        if not self.secret:
            return ""

        signature = hmac.new(
            self.secret.encode("utf-8"),
            payload_bytes,
            hashlib.sha256,
        ).hexdigest()

        return f"sha256={signature}"

    async def _send_webhook(
        self,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Send webhook request with retries."""
        if not self.url:
            return {"success": False, "error": "Webhook URL not configured"}

        try:
            import aiohttp

            payload_bytes = json.dumps(payload).encode("utf-8")

            # Build headers
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "AI-Incident-Agent/1.0",
                **self.headers,
            }

            # Add signature if secret is configured
            if self.secret:
                headers[self.signature_header] = self._compute_signature(payload_bytes)

            # Generate request ID
            import uuid
            request_id = str(uuid.uuid4())
            headers["X-Request-ID"] = request_id

            last_error: str | None = None

            for attempt in range(self.retry_count):
                try:
                    async with aiohttp.ClientSession() as session:
                        async with session.request(
                            self.method,
                            self.url,
                            data=payload_bytes,
                            headers=headers,
                            timeout=aiohttp.ClientTimeout(total=self.timeout),
                        ) as response:
                            response_text = await response.text()

                            if response.status < 300:
                                # Try to parse response as JSON
                                try:
                                    response_data = json.loads(response_text)
                                except json.JSONDecodeError:
                                    response_data = {"raw": response_text}

                                return {
                                    "success": True,
                                    "status_code": response.status,
                                    "request_id": request_id,
                                    "response": response_data,
                                }
                            else:
                                last_error = f"HTTP {response.status}: {response_text[:200]}"

                except aiohttp.ClientError as e:
                    last_error = str(e)

                # Wait before retry with exponential backoff
                if attempt < self.retry_count - 1:
                    import asyncio
                    await asyncio.sleep(2 ** attempt)

            return {
                "success": False,
                "error": last_error or "Unknown error after retries",
                "attempts": self.retry_count,
            }

        except ImportError:
            return {"success": False, "error": "aiohttp package required"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def test_connection(self) -> tuple[bool, str]:
        """Test webhook connection."""
        if not self.url:
            return False, "Webhook URL not configured"

        # Send a test event
        test_payload = {
            "event_type": "connection.test",
            "event_time": datetime.now(timezone.utc).isoformat(),
            "message": "Connection test from AI Incident Agent",
        }

        result = await self._send_webhook(test_payload)

        if result["success"]:
            return True, f"Webhook responded with status {result.get('status_code')}"
        else:
            return False, f"Webhook test failed: {result.get('error')}"


class BatchWebhookNotifier(WebhookNotifier):
    """Webhook notifier that batches multiple notifications."""

    notifier_type: str = "batch_webhook"

    def __init__(
        self,
        batch_size: int = 10,
        flush_interval: float = 5.0,
        **kwargs: Any,
    ) -> None:
        """Initialize batch webhook notifier.

        Args:
            batch_size: Maximum batch size before flush
            flush_interval: Seconds between automatic flushes
            **kwargs: Arguments passed to WebhookNotifier
        """
        super().__init__(**kwargs)
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self._batch: list[dict[str, Any]] = []
        self._last_flush: datetime = datetime.now(timezone.utc)

    async def send(self, payload: NotificationPayload) -> NotificationResult:
        """Add notification to batch."""
        webhook_payload = self._build_payload(payload, "incident.created")
        self._batch.append(webhook_payload)

        if len(self._batch) >= self.batch_size:
            return await self.flush()

        return self._create_result(
            success=True,
            message=f"Added to batch ({len(self._batch)}/{self.batch_size})",
            status=NotificationStatus.PENDING,
        )

    async def flush(self) -> NotificationResult:
        """Flush the current batch."""
        if not self._batch:
            return self._create_result(
                success=True,
                message="No items to flush",
            )

        batch_payload = {
            "event_type": "incidents.batch",
            "event_time": datetime.now(timezone.utc).isoformat(),
            "incidents": self._batch,
            "batch_size": len(self._batch),
        }

        self._batch = []
        self._last_flush = datetime.now(timezone.utc)

        result = await self._send_webhook(batch_payload)

        if result["success"]:
            return self._create_result(
                success=True,
                message=f"Batch of {batch_payload['batch_size']} items sent",
                delivery_id=result.get("request_id"),
                response_data=result,
            )
        else:
            return self._create_result(
                success=False,
                message=f"Batch send failed: {result.get('error')}",
                error=result.get("error"),
                response_data=result,
            )
