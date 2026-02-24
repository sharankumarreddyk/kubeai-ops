"""PagerDuty API client with async HTTP support.

This module provides a robust async HTTP client for interacting with the
PagerDuty REST API and Events API v2.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from enum import Enum
from typing import Any, TypeVar

import httpx
import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)

# Type variable for generic response handling
T = TypeVar("T", bound=BaseModel)


class PagerDutyAPIError(Exception):
    """Exception raised for PagerDuty API errors."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        error_code: str | None = None,
        errors: list[str] | None = None,
    ) -> None:
        """Initialize the API error.

        Args:
            message: Error message
            status_code: HTTP status code
            error_code: PagerDuty error code
            errors: List of error details
        """
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.errors = errors or []

    def __str__(self) -> str:
        """Return string representation of the error."""
        parts = [self.message]
        if self.status_code:
            parts.append(f"(HTTP {self.status_code})")
        if self.error_code:
            parts.append(f"[{self.error_code}]")
        if self.errors:
            parts.append(f": {', '.join(self.errors)}")
        return " ".join(parts)


class RateLimitError(PagerDutyAPIError):
    """Exception raised when rate limit is exceeded."""

    def __init__(
        self,
        message: str = "Rate limit exceeded",
        retry_after: int | None = None,
    ) -> None:
        """Initialize rate limit error.

        Args:
            message: Error message
            retry_after: Seconds to wait before retrying
        """
        super().__init__(message, status_code=429)
        self.retry_after = retry_after


class PagerDutyConfig(BaseModel):
    """Configuration for PagerDuty API client."""

    api_key: str | None = Field(
        default=None,
        description="PagerDuty REST API key (for reading data)",
    )
    routing_key: str | None = Field(
        default=None,
        description="PagerDuty Events API v2 routing key (integration key)",
    )
    api_base_url: str = Field(
        default="https://api.pagerduty.com",
        description="PagerDuty REST API base URL",
    )
    events_url: str = Field(
        default="https://events.pagerduty.com/v2/enqueue",
        description="PagerDuty Events API v2 URL",
    )
    timeout: float = Field(
        default=30.0,
        description="Request timeout in seconds",
    )
    max_retries: int = Field(
        default=3,
        description="Maximum number of retries for failed requests",
    )
    retry_delay: float = Field(
        default=1.0,
        description="Initial delay between retries in seconds",
    )
    retry_backoff: float = Field(
        default=2.0,
        description="Backoff multiplier for retry delays",
    )

    class Config:
        """Pydantic configuration."""

        extra = "ignore"


class EventAction(str, Enum):
    """PagerDuty event actions."""

    TRIGGER = "trigger"
    ACKNOWLEDGE = "acknowledge"
    RESOLVE = "resolve"


class EventSeverity(str, Enum):
    """PagerDuty event severity levels."""

    CRITICAL = "critical"
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class EventResponse(BaseModel):
    """Response from PagerDuty Events API."""

    status: str = Field(description="Response status")
    message: str = Field(description="Response message")
    dedup_key: str | None = Field(default=None, description="Deduplication key")


class PagerDutyClient:
    """Async HTTP client for PagerDuty APIs.

    This client provides methods for interacting with both the PagerDuty
    REST API and Events API v2, with built-in retry logic and error handling.

    Example:
        ```python
        config = PagerDutyConfig(
            api_key="your-api-key",
            routing_key="your-routing-key",
        )
        client = PagerDutyClient(config)

        # Send an event
        response = await client.send_event(
            action=EventAction.TRIGGER,
            dedup_key="incident-123",
            summary="High CPU usage detected",
            severity=EventSeverity.WARNING,
        )
        ```
    """

    def __init__(self, config: PagerDutyConfig) -> None:
        """Initialize the PagerDuty client.

        Args:
            config: Client configuration
        """
        self.config = config
        self.logger = logger.bind(component="pagerduty_client")
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "PagerDutyClient":
        """Enter async context manager."""
        await self._ensure_client()
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Exit async context manager."""
        await self.close()

    async def _ensure_client(self) -> httpx.AsyncClient:
        """Ensure HTTP client is initialized.

        Returns:
            The initialized HTTP client
        """
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.config.timeout),
                headers=self._get_default_headers(),
            )
        return self._client

    def _get_default_headers(self) -> dict[str, str]:
        """Get default headers for API requests.

        Returns:
            Dictionary of default headers
        """
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "KubeAI-Ops-Incident-Agent/1.0",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Token token={self.config.api_key}"
        return headers

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def _request(
        self,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Make an HTTP request with retry logic.

        Args:
            method: HTTP method
            url: Request URL
            **kwargs: Additional request arguments

        Returns:
            Response data as dictionary

        Raises:
            PagerDutyAPIError: If the request fails after all retries
            RateLimitError: If rate limit is exceeded
        """
        client = await self._ensure_client()
        last_error: Exception | None = None

        for attempt in range(self.config.max_retries):
            try:
                response = await client.request(method, url, **kwargs)

                # Handle rate limiting
                if response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", 60))
                    raise RateLimitError(retry_after=retry_after)

                # Handle success
                if response.status_code in (200, 201, 202, 204):
                    if response.status_code == 204:
                        return {}
                    return response.json()

                # Handle errors
                error_data = {}
                try:
                    error_data = response.json()
                except Exception:
                    pass

                raise PagerDutyAPIError(
                    message=error_data.get("message", f"HTTP {response.status_code}"),
                    status_code=response.status_code,
                    error_code=error_data.get("error", {}).get("code"),
                    errors=error_data.get("error", {}).get("errors", []),
                )

            except RateLimitError:
                raise
            except PagerDutyAPIError as e:
                # Don't retry client errors (4xx except 429)
                if e.status_code and 400 <= e.status_code < 500:
                    raise
                last_error = e
            except httpx.RequestError as e:
                last_error = PagerDutyAPIError(
                    message=f"Request failed: {e}",
                    status_code=None,
                )

            # Calculate retry delay with exponential backoff
            if attempt < self.config.max_retries - 1:
                delay = self.config.retry_delay * (
                    self.config.retry_backoff ** attempt
                )
                self.logger.warning(
                    "Request failed, retrying",
                    attempt=attempt + 1,
                    max_retries=self.config.max_retries,
                    delay=delay,
                    error=str(last_error),
                )
                await asyncio.sleep(delay)

        raise last_error or PagerDutyAPIError("Request failed after all retries")

    async def send_event(
        self,
        action: EventAction,
        dedup_key: str,
        summary: str | None = None,
        severity: EventSeverity = EventSeverity.ERROR,
        source: str = "ai-incident-agent",
        component: str | None = None,
        group: str | None = None,
        event_class: str | None = None,
        custom_details: dict[str, Any] | None = None,
        links: list[dict[str, str]] | None = None,
        images: list[dict[str, str]] | None = None,
        routing_key: str | None = None,
    ) -> EventResponse:
        """Send an event to PagerDuty Events API v2.

        Args:
            action: Event action (trigger, acknowledge, resolve)
            dedup_key: Deduplication key for the event
            summary: Event summary (required for trigger action)
            severity: Event severity level
            source: Source of the event
            component: Component that triggered the event
            group: Logical grouping of the event
            event_class: Class/type of the event
            custom_details: Additional event details
            links: Links to include in the event
            images: Images to include in the event
            routing_key: Override routing key from config

        Returns:
            EventResponse with status and dedup_key

        Raises:
            PagerDutyAPIError: If the request fails
            ValueError: If required parameters are missing
        """
        key = routing_key or self.config.routing_key
        if not key:
            raise ValueError("Routing key is required for sending events")

        if action == EventAction.TRIGGER and not summary:
            raise ValueError("Summary is required for trigger events")

        # Build event payload
        payload: dict[str, Any] = {
            "routing_key": key,
            "event_action": action.value,
            "dedup_key": dedup_key,
        }

        # Add payload section for trigger events
        if action == EventAction.TRIGGER:
            payload["payload"] = {
                "summary": summary,
                "severity": severity.value,
                "source": source,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            if component:
                payload["payload"]["component"] = component
            if group:
                payload["payload"]["group"] = group
            if event_class:
                payload["payload"]["class"] = event_class
            if custom_details:
                payload["payload"]["custom_details"] = custom_details

        if links:
            payload["links"] = links
        if images:
            payload["images"] = images

        # Add client info
        payload["client"] = "KubeAI-Ops Incident Agent"

        self.logger.debug(
            "Sending PagerDuty event",
            action=action.value,
            dedup_key=dedup_key,
        )

        response = await self._request(
            "POST",
            self.config.events_url,
            json=payload,
        )

        return EventResponse(
            status=response.get("status", "unknown"),
            message=response.get("message", ""),
            dedup_key=response.get("dedup_key"),
        )

    async def api_get(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a GET request to the PagerDuty REST API.

        Args:
            endpoint: API endpoint (e.g., "/incidents")
            params: Query parameters

        Returns:
            Response data

        Raises:
            PagerDutyAPIError: If the request fails
            ValueError: If API key is not configured
        """
        if not self.config.api_key:
            raise ValueError("API key is required for REST API requests")

        url = f"{self.config.api_base_url}{endpoint}"
        return await self._request("GET", url, params=params)

    async def api_post(
        self,
        endpoint: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Make a POST request to the PagerDuty REST API.

        Args:
            endpoint: API endpoint
            data: Request body

        Returns:
            Response data

        Raises:
            PagerDutyAPIError: If the request fails
            ValueError: If API key is not configured
        """
        if not self.config.api_key:
            raise ValueError("API key is required for REST API requests")

        url = f"{self.config.api_base_url}{endpoint}"
        return await self._request("POST", url, json=data)

    async def api_put(
        self,
        endpoint: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Make a PUT request to the PagerDuty REST API.

        Args:
            endpoint: API endpoint
            data: Request body

        Returns:
            Response data

        Raises:
            PagerDutyAPIError: If the request fails
            ValueError: If API key is not configured
        """
        if not self.config.api_key:
            raise ValueError("API key is required for REST API requests")

        url = f"{self.config.api_base_url}{endpoint}"
        return await self._request("PUT", url, json=data)

    async def health_check(self) -> tuple[bool, str]:
        """Check connectivity to PagerDuty APIs.

        Returns:
            Tuple of (healthy, message)
        """
        try:
            # Check REST API if configured
            if self.config.api_key:
                response = await self.api_get("/abilities")
                abilities = response.get("abilities", [])
                return True, f"Connected (abilities: {len(abilities)})"

            # Check Events API if routing key configured
            if self.config.routing_key:
                # Send a test event and immediately resolve it
                test_key = f"health-check-{datetime.now(timezone.utc).timestamp()}"
                await self.send_event(
                    action=EventAction.TRIGGER,
                    dedup_key=test_key,
                    summary="Health check from KubeAI-Ops",
                    severity=EventSeverity.INFO,
                )
                await self.send_event(
                    action=EventAction.RESOLVE,
                    dedup_key=test_key,
                )
                return True, "Events API connected"

            return False, "No API key or routing key configured"

        except PagerDutyAPIError as e:
            return False, f"API error: {e}"
        except Exception as e:
            return False, f"Connection failed: {e}"


def create_client_from_env() -> PagerDutyClient:
    """Create a PagerDuty client from environment variables.

    Environment variables:
        PAGERDUTY_API_KEY: REST API key
        PAGERDUTY_ROUTING_KEY: Events API routing key

    Returns:
        Configured PagerDutyClient
    """
    import os

    config = PagerDutyConfig(
        api_key=os.environ.get("PAGERDUTY_API_KEY"),
        routing_key=os.environ.get("PAGERDUTY_ROUTING_KEY"),
    )
    return PagerDutyClient(config)
