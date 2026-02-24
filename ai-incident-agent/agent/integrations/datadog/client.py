"""Datadog API client with async HTTP calls for the KubeAI-Ops AI incident agent.

This module provides an async HTTP client for interacting with the Datadog API,
supporting multiple Datadog sites and proper authentication.

Example usage:
    from agent.integrations.datadog import DatadogClient, DatadogConfig

    config = DatadogConfig(
        api_key="your-api-key",
        app_key="your-app-key",
        site="datadoghq.com",
    )
    async with DatadogClient(config) as client:
        result = await client.query_metrics("avg:system.cpu.user{*}")
"""

import asyncio
import os
from datetime import datetime, timezone
from enum import Enum
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, Field, field_validator

import structlog

logger = structlog.get_logger(__name__)

T = TypeVar("T")


class DatadogSite(str, Enum):
    """Supported Datadog regional sites."""

    US1 = "datadoghq.com"
    US3 = "us3.datadoghq.com"
    US5 = "us5.datadoghq.com"
    EU1 = "datadoghq.eu"
    AP1 = "ap1.datadoghq.com"
    GOV = "ddog-gov.com"

    @classmethod
    def from_string(cls, site: str) -> "DatadogSite":
        """Get DatadogSite from string value.

        Args:
            site: Site string like 'datadoghq.com' or 'eu'

        Returns:
            Matching DatadogSite enum value
        """
        site_lower = site.lower()

        # Check exact matches
        for s in cls:
            if s.value == site_lower:
                return s

        # Check shortcuts
        shortcuts = {
            "us": cls.US1,
            "us1": cls.US1,
            "us3": cls.US3,
            "us5": cls.US5,
            "eu": cls.EU1,
            "eu1": cls.EU1,
            "ap1": cls.AP1,
            "gov": cls.GOV,
        }

        if site_lower in shortcuts:
            return shortcuts[site_lower]

        # Default to US1
        return cls.US1


class DatadogConfig(BaseModel):
    """Configuration for Datadog API client.

    Attributes:
        api_key: Datadog API key (required for all API calls)
        app_key: Datadog Application key (required for some API calls)
        site: Datadog site/region
        timeout: HTTP request timeout in seconds
        max_retries: Maximum number of retries for failed requests
        retry_delay: Initial delay between retries in seconds
        rate_limit_per_minute: Maximum API calls per minute
    """

    api_key: str = Field(
        default_factory=lambda: os.environ.get("DD_API_KEY", ""),
        description="Datadog API key",
    )
    app_key: str = Field(
        default_factory=lambda: os.environ.get("DD_APP_KEY", ""),
        description="Datadog Application key",
    )
    site: str = Field(
        default_factory=lambda: os.environ.get("DD_SITE", "datadoghq.com"),
        description="Datadog site/region",
    )
    timeout: float = Field(
        default=30.0,
        description="HTTP request timeout in seconds",
        ge=1.0,
        le=300.0,
    )
    max_retries: int = Field(
        default=3,
        description="Maximum number of retries",
        ge=0,
        le=10,
    )
    retry_delay: float = Field(
        default=1.0,
        description="Initial retry delay in seconds",
        ge=0.1,
        le=30.0,
    )
    rate_limit_per_minute: int = Field(
        default=300,
        description="Maximum API calls per minute",
        ge=1,
        le=1000,
    )

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, v: str) -> str:
        """Validate API key is provided."""
        if not v:
            logger.warning("Datadog API key not configured")
        return v

    @property
    def base_url(self) -> str:
        """Get the base URL for the configured site."""
        site = DatadogSite.from_string(self.site)
        return f"https://api.{site.value}"

    @property
    def is_configured(self) -> bool:
        """Check if minimal configuration is present."""
        return bool(self.api_key)

    class Config:
        """Pydantic configuration."""

        extra = "ignore"


class DatadogClientError(Exception):
    """Base exception for Datadog client errors."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_data: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the error.

        Args:
            message: Error message
            status_code: HTTP status code if available
            response_data: Response data from Datadog API
        """
        super().__init__(message)
        self.status_code = status_code
        self.response_data = response_data or {}


class DatadogAuthenticationError(DatadogClientError):
    """Authentication failed with Datadog API."""

    pass


class DatadogRateLimitError(DatadogClientError):
    """Rate limit exceeded for Datadog API."""

    def __init__(
        self,
        message: str,
        retry_after: int | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize rate limit error.

        Args:
            message: Error message
            retry_after: Seconds to wait before retrying
            **kwargs: Additional arguments for parent class
        """
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class DatadogNotFoundError(DatadogClientError):
    """Resource not found in Datadog API."""

    pass


class DatadogValidationError(DatadogClientError):
    """Invalid request parameters for Datadog API."""

    pass


class RateLimiter:
    """Simple rate limiter for API calls."""

    def __init__(self, max_calls_per_minute: int = 300) -> None:
        """Initialize rate limiter.

        Args:
            max_calls_per_minute: Maximum API calls per minute
        """
        self.max_calls = max_calls_per_minute
        self.calls: list[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Wait until a request can be made within rate limits."""
        async with self._lock:
            now = datetime.now(timezone.utc).timestamp()
            minute_ago = now - 60

            # Remove calls older than 1 minute
            self.calls = [t for t in self.calls if t > minute_ago]

            if len(self.calls) >= self.max_calls:
                # Calculate wait time
                oldest_call = min(self.calls)
                wait_time = oldest_call + 60 - now
                if wait_time > 0:
                    logger.debug(
                        "Rate limit reached, waiting",
                        wait_seconds=wait_time,
                    )
                    await asyncio.sleep(wait_time)
                    # Refresh the list after waiting
                    now = datetime.now(timezone.utc).timestamp()
                    self.calls = [t for t in self.calls if t > now - 60]

            self.calls.append(now)


class DatadogClient:
    """Async HTTP client for Datadog API.

    This client handles authentication, rate limiting, retries, and
    proper error handling for all Datadog API calls.

    Example:
        async with DatadogClient(config) as client:
            metrics = await client.query_metrics("avg:system.cpu.user{*}")
    """

    def __init__(self, config: DatadogConfig | None = None) -> None:
        """Initialize the Datadog client.

        Args:
            config: Datadog configuration. If not provided, reads from environment.
        """
        self.config = config or DatadogConfig()
        self._client: httpx.AsyncClient | None = None
        self._rate_limiter = RateLimiter(self.config.rate_limit_per_minute)
        self._logger = logger.bind(
            component="datadog_client",
            site=self.config.site,
        )

    @property
    def _headers(self) -> dict[str, str]:
        """Get headers for API requests."""
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "DD-API-KEY": self.config.api_key,
        }
        if self.config.app_key:
            headers["DD-APPLICATION-KEY"] = self.config.app_key
        return headers

    async def __aenter__(self) -> "DatadogClient":
        """Enter async context manager."""
        self._client = httpx.AsyncClient(
            base_url=self.config.base_url,
            headers=self._headers,
            timeout=httpx.Timeout(self.config.timeout),
        )
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Exit async context manager."""
        await self.close()

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.config.base_url,
                headers=self._headers,
                timeout=httpx.Timeout(self.config.timeout),
            )
        return self._client

    async def _request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Make an HTTP request to Datadog API with retries and rate limiting.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            endpoint: API endpoint (e.g., "/api/v1/query")
            params: Query parameters
            json_data: JSON body data
            headers: Additional headers

        Returns:
            JSON response data

        Raises:
            DatadogAuthenticationError: If authentication fails
            DatadogRateLimitError: If rate limit is exceeded
            DatadogNotFoundError: If resource is not found
            DatadogValidationError: If request parameters are invalid
            DatadogClientError: For other API errors
        """
        if not self.config.is_configured:
            raise DatadogAuthenticationError(
                "Datadog API key not configured. Set DD_API_KEY environment variable."
            )

        client = self._get_client()
        last_error: Exception | None = None

        for attempt in range(self.config.max_retries + 1):
            try:
                # Apply rate limiting
                await self._rate_limiter.acquire()

                # Make request
                response = await client.request(
                    method=method,
                    url=endpoint,
                    params=params,
                    json=json_data,
                    headers=headers,
                )

                # Handle response
                return await self._handle_response(response)

            except DatadogRateLimitError as e:
                last_error = e
                if attempt < self.config.max_retries:
                    wait_time = e.retry_after or (
                        self.config.retry_delay * (2 ** attempt)
                    )
                    self._logger.warning(
                        "Rate limited, retrying",
                        attempt=attempt + 1,
                        wait_seconds=wait_time,
                    )
                    await asyncio.sleep(wait_time)
                    continue
                raise

            except (httpx.TimeoutException, httpx.NetworkError) as e:
                last_error = e
                if attempt < self.config.max_retries:
                    wait_time = self.config.retry_delay * (2 ** attempt)
                    self._logger.warning(
                        "Request failed, retrying",
                        attempt=attempt + 1,
                        error=str(e),
                        wait_seconds=wait_time,
                    )
                    await asyncio.sleep(wait_time)
                    continue
                raise DatadogClientError(
                    f"Request failed after {self.config.max_retries} retries: {e}"
                )

            except (DatadogAuthenticationError, DatadogNotFoundError, DatadogValidationError):
                # Don't retry these errors
                raise

        # Should not reach here, but just in case
        raise DatadogClientError(f"Request failed: {last_error}")

    async def _handle_response(self, response: httpx.Response) -> dict[str, Any]:
        """Handle HTTP response and raise appropriate errors.

        Args:
            response: HTTP response

        Returns:
            JSON response data

        Raises:
            DatadogAuthenticationError: If authentication fails
            DatadogRateLimitError: If rate limit is exceeded
            DatadogNotFoundError: If resource is not found
            DatadogValidationError: If request parameters are invalid
            DatadogClientError: For other API errors
        """
        try:
            data = response.json() if response.content else {}
        except Exception:
            data = {"raw_response": response.text}

        if response.status_code == 200:
            return data

        if response.status_code == 401:
            raise DatadogAuthenticationError(
                "Invalid Datadog API key or application key",
                status_code=401,
                response_data=data,
            )

        if response.status_code == 403:
            raise DatadogAuthenticationError(
                "Forbidden - insufficient permissions",
                status_code=403,
                response_data=data,
            )

        if response.status_code == 404:
            raise DatadogNotFoundError(
                data.get("message", "Resource not found"),
                status_code=404,
                response_data=data,
            )

        if response.status_code == 400:
            raise DatadogValidationError(
                data.get("message", "Invalid request parameters"),
                status_code=400,
                response_data=data,
            )

        if response.status_code == 429:
            retry_after = None
            if "X-RateLimit-Reset" in response.headers:
                try:
                    retry_after = int(response.headers["X-RateLimit-Reset"])
                except ValueError:
                    pass
            raise DatadogRateLimitError(
                "Rate limit exceeded",
                status_code=429,
                retry_after=retry_after,
                response_data=data,
            )

        # Handle other errors
        error_message = data.get("message") or data.get("error") or f"HTTP {response.status_code}"
        raise DatadogClientError(
            error_message,
            status_code=response.status_code,
            response_data=data,
        )

    # High-level API methods

    async def query_metrics(
        self,
        query: str,
        start: int | datetime | None = None,
        end: int | datetime | None = None,
    ) -> dict[str, Any]:
        """Query timeseries metrics from Datadog.

        Args:
            query: Datadog metrics query string
            start: Start time (Unix timestamp or datetime). Defaults to 1 hour ago.
            end: End time (Unix timestamp or datetime). Defaults to now.

        Returns:
            Query results including series data
        """
        now = datetime.now(timezone.utc)

        if start is None:
            start_ts = int((now.timestamp()) - 3600)
        elif isinstance(start, datetime):
            start_ts = int(start.timestamp())
        else:
            start_ts = start

        if end is None:
            end_ts = int(now.timestamp())
        elif isinstance(end, datetime):
            end_ts = int(end.timestamp())
        else:
            end_ts = end

        params = {
            "query": query,
            "from": start_ts,
            "to": end_ts,
        }

        self._logger.debug(
            "Querying metrics",
            query=query,
            start=start_ts,
            end=end_ts,
        )

        return await self._request("GET", "/api/v1/query", params=params)

    async def search_logs(
        self,
        query: str,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        sort: str = "timestamp",
        sort_order: str = "desc",
        indexes: list[str] | None = None,
    ) -> dict[str, Any]:
        """Search logs in Datadog.

        Args:
            query: Log search query (Datadog log query syntax)
            start: Start time for search. Defaults to 15 minutes ago.
            end: End time for search. Defaults to now.
            limit: Maximum number of logs to return (max 1000)
            sort: Field to sort by
            sort_order: Sort order ('asc' or 'desc')
            indexes: List of log indexes to search

        Returns:
            Search results including log entries
        """
        now = datetime.now(timezone.utc)

        if start is None:
            start = now.replace(second=0, microsecond=0)
            start = start.replace(minute=start.minute - 15)

        if end is None:
            end = now

        # Build request body for logs search API v2
        body: dict[str, Any] = {
            "filter": {
                "query": query,
                "from": start.isoformat().replace("+00:00", "Z"),
                "to": end.isoformat().replace("+00:00", "Z"),
            },
            "sort": sort_order,
            "page": {
                "limit": min(limit, 1000),
            },
        }

        if indexes:
            body["filter"]["indexes"] = indexes

        self._logger.debug(
            "Searching logs",
            query=query,
            start=start.isoformat(),
            end=end.isoformat(),
            limit=limit,
        )

        return await self._request("POST", "/api/v2/logs/events/search", json_data=body)

    async def create_event(
        self,
        title: str,
        text: str,
        alert_type: str = "info",
        priority: str = "normal",
        tags: list[str] | None = None,
        host: str | None = None,
        aggregation_key: str | None = None,
        source_type_name: str | None = None,
        date_happened: int | None = None,
        device_name: str | None = None,
    ) -> dict[str, Any]:
        """Create an event in Datadog.

        Args:
            title: Event title
            text: Event body/description
            alert_type: Event type (error, warning, info, success, user_update,
                        recommendation, snapshot)
            priority: Event priority (normal, low)
            tags: List of tags for the event
            host: Host name
            aggregation_key: Key for aggregating related events
            source_type_name: Source type
            date_happened: Unix timestamp when event occurred
            device_name: Device name

        Returns:
            Created event data including event ID
        """
        body: dict[str, Any] = {
            "title": title,
            "text": text,
            "alert_type": alert_type,
            "priority": priority,
        }

        if tags:
            body["tags"] = tags
        if host:
            body["host"] = host
        if aggregation_key:
            body["aggregation_key"] = aggregation_key
        if source_type_name:
            body["source_type_name"] = source_type_name
        if date_happened:
            body["date_happened"] = date_happened
        if device_name:
            body["device_name"] = device_name

        self._logger.info(
            "Creating event",
            title=title,
            alert_type=alert_type,
        )

        return await self._request("POST", "/api/v1/events", json_data=body)

    async def get_event(self, event_id: int) -> dict[str, Any]:
        """Get details of a specific event.

        Args:
            event_id: Datadog event ID

        Returns:
            Event details
        """
        return await self._request("GET", f"/api/v1/events/{event_id}")

    async def create_monitor(
        self,
        name: str,
        monitor_type: str,
        query: str,
        message: str,
        tags: list[str] | None = None,
        priority: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a monitor in Datadog.

        Args:
            name: Monitor name
            monitor_type: Type of monitor (metric alert, service check, etc.)
            query: Monitor query
            message: Alert message including @mentions
            tags: List of tags
            priority: Monitor priority (1-5)
            options: Additional monitor options

        Returns:
            Created monitor data including monitor ID
        """
        body: dict[str, Any] = {
            "name": name,
            "type": monitor_type,
            "query": query,
            "message": message,
        }

        if tags:
            body["tags"] = tags
        if priority is not None:
            body["priority"] = priority
        if options:
            body["options"] = options

        self._logger.info(
            "Creating monitor",
            name=name,
            type=monitor_type,
        )

        return await self._request("POST", "/api/v1/monitor", json_data=body)

    async def get_monitor(self, monitor_id: int) -> dict[str, Any]:
        """Get details of a specific monitor.

        Args:
            monitor_id: Datadog monitor ID

        Returns:
            Monitor details
        """
        return await self._request("GET", f"/api/v1/monitor/{monitor_id}")

    async def update_monitor(
        self,
        monitor_id: int,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Update an existing monitor.

        Args:
            monitor_id: Datadog monitor ID
            **kwargs: Monitor fields to update

        Returns:
            Updated monitor data
        """
        return await self._request(
            "PUT",
            f"/api/v1/monitor/{monitor_id}",
            json_data=kwargs,
        )

    async def delete_monitor(self, monitor_id: int) -> dict[str, Any]:
        """Delete a monitor.

        Args:
            monitor_id: Datadog monitor ID

        Returns:
            Deletion confirmation
        """
        return await self._request("DELETE", f"/api/v1/monitor/{monitor_id}")

    async def mute_monitor(
        self,
        monitor_id: int,
        scope: str | None = None,
        end: int | None = None,
    ) -> dict[str, Any]:
        """Mute a monitor.

        Args:
            monitor_id: Datadog monitor ID
            scope: Scope to mute (e.g., "host:myhost")
            end: Unix timestamp when mute ends

        Returns:
            Mute confirmation
        """
        body: dict[str, Any] = {}
        if scope:
            body["scope"] = scope
        if end:
            body["end"] = end

        return await self._request(
            "POST",
            f"/api/v1/monitor/{monitor_id}/mute",
            json_data=body,
        )

    async def validate(self) -> tuple[bool, str]:
        """Validate API credentials.

        Returns:
            Tuple of (is_valid, message)
        """
        try:
            await self._request("GET", "/api/v1/validate")
            return True, "Datadog credentials are valid"
        except DatadogAuthenticationError as e:
            return False, f"Authentication failed: {e}"
        except DatadogClientError as e:
            return False, f"Validation failed: {e}"

    async def get_hosts(
        self,
        filter_query: str | None = None,
        sort_field: str | None = None,
        sort_dir: str | None = None,
        start: int = 0,
        count: int = 100,
    ) -> dict[str, Any]:
        """Get list of hosts.

        Args:
            filter_query: Filter query string
            sort_field: Field to sort by
            sort_dir: Sort direction
            start: Starting index for pagination
            count: Number of hosts to return

        Returns:
            Host list data
        """
        params: dict[str, Any] = {
            "start": start,
            "count": count,
        }

        if filter_query:
            params["filter"] = filter_query
        if sort_field:
            params["sort_field"] = sort_field
        if sort_dir:
            params["sort_dir"] = sort_dir

        return await self._request("GET", "/api/v1/hosts", params=params)

    async def health_check(self) -> bool:
        """Check if Datadog API is accessible.

        Returns:
            True if healthy, False otherwise
        """
        try:
            is_valid, _ = await self.validate()
            return is_valid
        except Exception as e:
            self._logger.error("Health check failed", error=str(e))
            return False
