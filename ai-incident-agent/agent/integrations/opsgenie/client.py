"""Opsgenie API client with async HTTP support.

This module provides a low-level async HTTP client for interacting with
the Opsgenie REST API. It handles authentication, rate limiting, retries,
and error handling.

Environment Variables:
    OPSGENIE_API_KEY: Opsgenie API key for authentication
    OPSGENIE_API_URL: Optional custom API URL (defaults to api.opsgenie.com)
    OPSGENIE_EU_INSTANCE: Set to "true" for EU instance (api.eu.opsgenie.com)
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, TypeVar

import httpx
import structlog

logger = structlog.get_logger(__name__)

# Type variable for generic response handling
T = TypeVar("T")


class OpsgenieRegion(str, Enum):
    """Opsgenie API regions."""

    US = "us"
    EU = "eu"


@dataclass
class OpsgenieConfig:
    """Configuration for Opsgenie client.

    Attributes:
        api_key: Opsgenie API key for authentication.
        region: API region (US or EU).
        api_url: Optional custom API URL (overrides region).
        timeout: Request timeout in seconds.
        max_retries: Maximum number of retry attempts for failed requests.
        retry_delay: Base delay between retries in seconds (exponential backoff).
        rate_limit_requests: Maximum requests per rate_limit_window.
        rate_limit_window: Rate limit window in seconds.
    """

    api_key: str | None = None
    region: OpsgenieRegion = OpsgenieRegion.US
    api_url: str | None = None
    timeout: float = 30.0
    max_retries: int = 3
    retry_delay: float = 1.0
    rate_limit_requests: int = 100
    rate_limit_window: int = 60

    def __post_init__(self) -> None:
        """Initialize configuration with environment variable fallbacks."""
        if self.api_key is None:
            self.api_key = os.environ.get("OPSGENIE_API_KEY")

        if self.api_url is None:
            # Check for EU instance flag
            eu_instance = os.environ.get("OPSGENIE_EU_INSTANCE", "").lower() == "true"
            if eu_instance:
                self.region = OpsgenieRegion.EU

            # Check for custom API URL
            custom_url = os.environ.get("OPSGENIE_API_URL")
            if custom_url:
                self.api_url = custom_url

    @property
    def base_url(self) -> str:
        """Get the base API URL."""
        if self.api_url:
            return self.api_url.rstrip("/")

        if self.region == OpsgenieRegion.EU:
            return "https://api.eu.opsgenie.com"
        return "https://api.opsgenie.com"


class OpsgenieClientError(Exception):
    """Base exception for Opsgenie client errors."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_data: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the exception.

        Args:
            message: Error message.
            status_code: HTTP status code if available.
            response_data: Response data from the API if available.
        """
        super().__init__(message)
        self.status_code = status_code
        self.response_data = response_data or {}


class OpsgenieAuthenticationError(OpsgenieClientError):
    """Raised when authentication fails (401/403)."""

    pass


class OpsgenieRateLimitError(OpsgenieClientError):
    """Raised when rate limit is exceeded (429)."""

    def __init__(
        self,
        message: str,
        retry_after: float | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the exception.

        Args:
            message: Error message.
            retry_after: Seconds to wait before retrying.
            **kwargs: Additional arguments for parent class.
        """
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class OpsgenieNotFoundError(OpsgenieClientError):
    """Raised when a resource is not found (404)."""

    pass


class OpsgenieValidationError(OpsgenieClientError):
    """Raised when request validation fails (400/422)."""

    pass


@dataclass
class RateLimiter:
    """Simple sliding window rate limiter.

    Attributes:
        max_requests: Maximum number of requests allowed in the window.
        window_seconds: Time window in seconds.
        requests: List of request timestamps.
    """

    max_requests: int = 100
    window_seconds: int = 60
    requests: list[float] = field(default_factory=list)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def acquire(self) -> None:
        """Acquire permission to make a request.

        Blocks if rate limit would be exceeded.
        """
        async with self._lock:
            now = datetime.now(timezone.utc).timestamp()

            # Remove expired timestamps
            cutoff = now - self.window_seconds
            self.requests = [ts for ts in self.requests if ts > cutoff]

            # Wait if at limit
            if len(self.requests) >= self.max_requests:
                # Calculate wait time until oldest request expires
                oldest = min(self.requests)
                wait_time = (oldest + self.window_seconds) - now
                if wait_time > 0:
                    logger.warning(
                        "Rate limit reached, waiting",
                        wait_seconds=wait_time,
                        current_requests=len(self.requests),
                    )
                    await asyncio.sleep(wait_time)

                    # Clean up after waiting
                    now = datetime.now(timezone.utc).timestamp()
                    cutoff = now - self.window_seconds
                    self.requests = [ts for ts in self.requests if ts > cutoff]

            # Record this request
            self.requests.append(now)


class OpsgenieClient:
    """Async HTTP client for Opsgenie API.

    This client handles authentication, rate limiting, retries with
    exponential backoff, and proper error handling for all Opsgenie
    API interactions.

    Example:
        config = OpsgenieConfig(api_key="your-api-key")
        client = OpsgenieClient(config)

        async with client:
            response = await client.get("/v2/alerts")
    """

    def __init__(self, config: OpsgenieConfig | None = None) -> None:
        """Initialize the Opsgenie client.

        Args:
            config: Client configuration. If None, uses defaults with
                environment variables.
        """
        self.config = config or OpsgenieConfig()
        self._client: httpx.AsyncClient | None = None
        self._rate_limiter = RateLimiter(
            max_requests=self.config.rate_limit_requests,
            window_seconds=self.config.rate_limit_window,
        )
        self.logger = logger.bind(component="opsgenie_client")

    async def __aenter__(self) -> "OpsgenieClient":
        """Enter async context manager."""
        await self._ensure_client()
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Exit async context manager."""
        await self.close()

    async def _ensure_client(self) -> httpx.AsyncClient:
        """Ensure HTTP client is initialized."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.config.base_url,
                timeout=httpx.Timeout(self.config.timeout),
                headers=self._get_headers(),
            )
        return self._client

    def _get_headers(self) -> dict[str, str]:
        """Get default headers for API requests."""
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.config.api_key:
            headers["Authorization"] = f"GenieKey {self.config.api_key}"
        return headers

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _handle_error_response(
        self,
        response: httpx.Response,
        response_data: dict[str, Any] | None = None,
    ) -> None:
        """Handle error responses from the API.

        Args:
            response: HTTP response object.
            response_data: Parsed response data if available.

        Raises:
            OpsgenieAuthenticationError: For 401/403 responses.
            OpsgenieNotFoundError: For 404 responses.
            OpsgenieRateLimitError: For 429 responses.
            OpsgenieValidationError: For 400/422 responses.
            OpsgenieClientError: For other error responses.
        """
        status_code = response.status_code
        data = response_data or {}
        message = data.get("message", f"HTTP {status_code} error")

        if status_code in (401, 403):
            raise OpsgenieAuthenticationError(
                f"Authentication failed: {message}",
                status_code=status_code,
                response_data=data,
            )

        if status_code == 404:
            raise OpsgenieNotFoundError(
                f"Resource not found: {message}",
                status_code=status_code,
                response_data=data,
            )

        if status_code == 429:
            retry_after = response.headers.get("X-RateLimit-Period-In-Sec")
            retry_seconds = float(retry_after) if retry_after else 60.0
            raise OpsgenieRateLimitError(
                f"Rate limit exceeded: {message}",
                status_code=status_code,
                response_data=data,
                retry_after=retry_seconds,
            )

        if status_code in (400, 422):
            raise OpsgenieValidationError(
                f"Validation error: {message}",
                status_code=status_code,
                response_data=data,
            )

        raise OpsgenieClientError(
            f"API error: {message}",
            status_code=status_code,
            response_data=data,
        )

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        retry: bool = True,
    ) -> dict[str, Any]:
        """Make an HTTP request to the Opsgenie API.

        Args:
            method: HTTP method (GET, POST, PUT, PATCH, DELETE).
            path: API path (e.g., "/v2/alerts").
            params: Query parameters.
            json: JSON body for POST/PUT/PATCH requests.
            retry: Whether to retry on transient errors.

        Returns:
            Parsed JSON response data.

        Raises:
            OpsgenieClientError: On API errors.
        """
        if not self.config.api_key:
            raise OpsgenieAuthenticationError(
                "API key not configured. Set OPSGENIE_API_KEY environment variable."
            )

        client = await self._ensure_client()
        await self._rate_limiter.acquire()

        last_error: Exception | None = None
        attempts = self.config.max_retries if retry else 1

        for attempt in range(attempts):
            try:
                self.logger.debug(
                    "Making API request",
                    method=method,
                    path=path,
                    attempt=attempt + 1,
                )

                response = await client.request(
                    method=method,
                    url=path,
                    params=params,
                    json=json,
                )

                # Parse response
                try:
                    data = response.json()
                except Exception:
                    data = {}

                # Handle errors
                if response.status_code >= 400:
                    self._handle_error_response(response, data)

                self.logger.debug(
                    "API request successful",
                    method=method,
                    path=path,
                    status_code=response.status_code,
                )

                return data

            except OpsgenieRateLimitError as e:
                # Always wait and retry on rate limit
                wait_time = e.retry_after or (self.config.retry_delay * (2**attempt))
                self.logger.warning(
                    "Rate limited, waiting before retry",
                    wait_seconds=wait_time,
                    attempt=attempt + 1,
                )
                await asyncio.sleep(wait_time)
                last_error = e

            except (OpsgenieAuthenticationError, OpsgenieNotFoundError):
                # Don't retry auth or not found errors
                raise

            except OpsgenieClientError as e:
                # Retry on other client errors
                last_error = e
                if attempt < attempts - 1:
                    wait_time = self.config.retry_delay * (2**attempt)
                    self.logger.warning(
                        "Request failed, retrying",
                        error=str(e),
                        wait_seconds=wait_time,
                        attempt=attempt + 1,
                    )
                    await asyncio.sleep(wait_time)

            except httpx.TimeoutException as e:
                last_error = OpsgenieClientError(f"Request timeout: {e}")
                if attempt < attempts - 1:
                    wait_time = self.config.retry_delay * (2**attempt)
                    self.logger.warning(
                        "Request timeout, retrying",
                        wait_seconds=wait_time,
                        attempt=attempt + 1,
                    )
                    await asyncio.sleep(wait_time)

            except httpx.RequestError as e:
                last_error = OpsgenieClientError(f"Request error: {e}")
                if attempt < attempts - 1:
                    wait_time = self.config.retry_delay * (2**attempt)
                    self.logger.warning(
                        "Request error, retrying",
                        error=str(e),
                        wait_seconds=wait_time,
                        attempt=attempt + 1,
                    )
                    await asyncio.sleep(wait_time)

        # All retries exhausted
        if last_error:
            self.logger.error(
                "All retry attempts exhausted",
                method=method,
                path=path,
                error=str(last_error),
            )
            raise last_error

        # Should not reach here
        raise OpsgenieClientError("Request failed with unknown error")

    async def get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a GET request.

        Args:
            path: API path.
            params: Query parameters.

        Returns:
            Parsed JSON response.
        """
        return await self._request("GET", path, params=params)

    async def post(
        self,
        path: str,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a POST request.

        Args:
            path: API path.
            json: Request body.
            params: Query parameters.

        Returns:
            Parsed JSON response.
        """
        return await self._request("POST", path, json=json, params=params)

    async def put(
        self,
        path: str,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a PUT request.

        Args:
            path: API path.
            json: Request body.

        Returns:
            Parsed JSON response.
        """
        return await self._request("PUT", path, json=json)

    async def patch(
        self,
        path: str,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a PATCH request.

        Args:
            path: API path.
            json: Request body.

        Returns:
            Parsed JSON response.
        """
        return await self._request("PATCH", path, json=json)

    async def delete(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a DELETE request.

        Args:
            path: API path.
            params: Query parameters.

        Returns:
            Parsed JSON response.
        """
        return await self._request("DELETE", path, params=params)

    async def validate_connection(self) -> tuple[bool, str]:
        """Validate the API connection and credentials.

        Returns:
            Tuple of (success, message).
        """
        try:
            # Use a lightweight endpoint to validate
            await self.get("/v2/account")
            return True, "Successfully connected to Opsgenie API"
        except OpsgenieAuthenticationError as e:
            return False, f"Authentication failed: {e}"
        except OpsgenieClientError as e:
            return False, f"Connection failed: {e}"
        except Exception as e:
            return False, f"Unexpected error: {e}"
