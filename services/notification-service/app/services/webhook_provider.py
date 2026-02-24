"""Webhook provider implementation."""

import asyncio
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class WebhookSendError(Exception):
    """Exception raised when webhook sending fails."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        response_body: Optional[str] = None,
        original_error: Optional[Exception] = None,
    ):
        self.message = message
        self.status_code = status_code
        self.response_body = response_body
        self.original_error = original_error
        super().__init__(self.message)


class WebhookProvider:
    """Webhook notification provider."""

    def __init__(
        self,
        timeout: Optional[int] = None,
        secret_key: Optional[str] = None,
        max_retries: int = 3,
        retry_base_delay: float = 1.0,
    ):
        self.timeout = timeout or settings.webhook_timeout
        self.secret_key = secret_key or settings.webhook_secret_key
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay

    def generate_signature(self, payload: str, timestamp: int) -> str:
        """
        Generate HMAC signature for webhook payload.

        Args:
            payload: JSON payload string
            timestamp: Unix timestamp

        Returns:
            HMAC-SHA256 signature
        """
        message = f"{timestamp}.{payload}"
        signature = hmac.new(
            self.secret_key.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"v1={signature}"

    def verify_signature(
        self,
        payload: str,
        signature: str,
        timestamp: int,
        tolerance: int = 300,
    ) -> bool:
        """
        Verify webhook signature.

        Args:
            payload: JSON payload string
            signature: Received signature
            timestamp: Received timestamp
            tolerance: Time tolerance in seconds

        Returns:
            True if signature is valid
        """
        # Check timestamp tolerance
        current_time = int(time.time())
        if abs(current_time - timestamp) > tolerance:
            return False

        # Generate expected signature
        expected_signature = self.generate_signature(payload, timestamp)

        # Compare signatures (constant time)
        return hmac.compare_digest(signature, expected_signature)

    async def send(
        self,
        url: str,
        payload: dict[str, Any],
        headers: Optional[dict[str, str]] = None,
        include_signature: bool = True,
    ) -> dict:
        """
        Send webhook notification.

        Args:
            url: Webhook URL
            payload: Payload to send
            headers: Additional headers
            include_signature: Whether to include HMAC signature

        Returns:
            Dict with send result information

        Raises:
            WebhookSendError: If sending fails after all retries
        """
        # Prepare payload
        payload_str = json.dumps(payload, default=str)
        timestamp = int(time.time())

        # Prepare headers
        request_headers = {
            "Content-Type": "application/json",
            "User-Agent": "NotificationService/1.0",
            "X-Webhook-Timestamp": str(timestamp),
        }

        if include_signature:
            signature = self.generate_signature(payload_str, timestamp)
            request_headers["X-Webhook-Signature"] = signature

        if headers:
            request_headers.update(headers)

        # Send with retries
        last_error = None
        for attempt in range(self.max_retries):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(
                        url,
                        content=payload_str,
                        headers=request_headers,
                    )

                    # Check for success (2xx status codes)
                    if 200 <= response.status_code < 300:
                        logger.info(
                            f"Webhook sent to {url}, status: {response.status_code}"
                        )
                        return {
                            "url": url,
                            "status_code": response.status_code,
                            "response_body": response.text[:500] if response.text else None,
                            "provider": "webhook",
                            "status": "sent",
                            "attempts": attempt + 1,
                        }

                    # Log non-success status
                    logger.warning(
                        f"Webhook to {url} returned {response.status_code}: {response.text[:200]}"
                    )
                    last_error = WebhookSendError(
                        f"HTTP {response.status_code}",
                        status_code=response.status_code,
                        response_body=response.text[:500] if response.text else None,
                    )

            except httpx.TimeoutException as e:
                logger.warning(f"Webhook to {url} timed out (attempt {attempt + 1})")
                last_error = WebhookSendError("Timeout", original_error=e)

            except httpx.RequestError as e:
                logger.warning(f"Webhook to {url} request error (attempt {attempt + 1}): {e}")
                last_error = WebhookSendError(str(e), original_error=e)

            except Exception as e:
                logger.error(f"Unexpected error sending webhook to {url}: {e}")
                last_error = WebhookSendError(str(e), original_error=e)

            # Wait before retry (exponential backoff)
            if attempt < self.max_retries - 1:
                delay = self.retry_base_delay * (2 ** attempt)
                logger.info(f"Retrying webhook in {delay} seconds...")
                await asyncio.sleep(delay)

        # All retries failed
        logger.error(f"Webhook to {url} failed after {self.max_retries} attempts")
        raise last_error or WebhookSendError("Unknown error")

    async def validate_url(self, url: str) -> bool:
        """
        Validate webhook URL.

        Args:
            url: URL to validate

        Returns:
            True if URL is valid and reachable
        """
        try:
            from urllib.parse import urlparse

            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https"):
                return False
            if not parsed.netloc:
                return False

            # Optionally verify the endpoint is reachable
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.head(url)
                # Accept any response (even 405 Method Not Allowed)
                return response.status_code < 500

        except Exception:
            return False

    async def send_batch(
        self,
        webhooks: list[dict[str, Any]],
        concurrent_limit: int = 10,
    ) -> list[dict]:
        """
        Send multiple webhooks concurrently.

        Args:
            webhooks: List of webhook configs (url, payload, headers)
            concurrent_limit: Max concurrent requests

        Returns:
            List of results for each webhook
        """
        semaphore = asyncio.Semaphore(concurrent_limit)

        async def send_with_semaphore(webhook: dict) -> dict:
            async with semaphore:
                try:
                    result = await self.send(
                        url=webhook["url"],
                        payload=webhook["payload"],
                        headers=webhook.get("headers"),
                        include_signature=webhook.get("include_signature", True),
                    )
                    return {"success": True, **result}
                except WebhookSendError as e:
                    return {
                        "success": False,
                        "url": webhook["url"],
                        "error": e.message,
                        "status_code": e.status_code,
                    }

        tasks = [send_with_semaphore(webhook) for webhook in webhooks]
        return await asyncio.gather(*tasks)
