"""GitHub API client with async HTTP calls.

This module provides an async HTTP client for interacting with the GitHub API,
supporting both GitHub.com and GitHub Enterprise installations.
"""

import base64
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import httpx
import structlog

logger = structlog.get_logger(__name__)


class AuthMethod(str, Enum):
    """GitHub authentication method."""

    PERSONAL_ACCESS_TOKEN = "pat"
    GITHUB_APP = "app"


class GitHubAPIError(Exception):
    """Base exception for GitHub API errors."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_body: dict[str, Any] | None = None,
        retryable: bool = False,
    ) -> None:
        """Initialize GitHub API error.

        Args:
            message: Error message
            status_code: HTTP status code
            response_body: Response body from GitHub
            retryable: Whether the request can be retried
        """
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body or {}
        self.retryable = retryable


class RateLimitError(GitHubAPIError):
    """Raised when GitHub rate limit is exceeded."""

    def __init__(
        self,
        message: str,
        reset_at: datetime | None = None,
        remaining: int = 0,
    ) -> None:
        """Initialize rate limit error.

        Args:
            message: Error message
            reset_at: When the rate limit resets
            remaining: Remaining requests
        """
        super().__init__(message, status_code=403, retryable=True)
        self.reset_at = reset_at
        self.remaining = remaining

    @property
    def retry_after_seconds(self) -> float:
        """Get seconds until rate limit resets."""
        if self.reset_at is None:
            return 60.0
        now = datetime.now(timezone.utc)
        delta = (self.reset_at - now).total_seconds()
        return max(delta, 0.0)


class AuthenticationError(GitHubAPIError):
    """Raised when authentication fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=401, retryable=False)


class NotFoundError(GitHubAPIError):
    """Raised when a resource is not found."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=404, retryable=False)


class ValidationError(GitHubAPIError):
    """Raised when request validation fails."""

    def __init__(self, message: str, errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message, status_code=422, retryable=False)
        self.errors = errors or []


@dataclass
class RateLimitInfo:
    """GitHub API rate limit information."""

    limit: int = 5000
    remaining: int = 5000
    reset_at: datetime | None = None
    used: int = 0

    @classmethod
    def from_headers(cls, headers: httpx.Headers) -> "RateLimitInfo":
        """Create RateLimitInfo from response headers.

        Args:
            headers: Response headers

        Returns:
            RateLimitInfo instance
        """
        limit = int(headers.get("x-ratelimit-limit", 5000))
        remaining = int(headers.get("x-ratelimit-remaining", 5000))
        used = int(headers.get("x-ratelimit-used", 0))

        reset_timestamp = headers.get("x-ratelimit-reset")
        reset_at = None
        if reset_timestamp:
            reset_at = datetime.fromtimestamp(int(reset_timestamp), tz=timezone.utc)

        return cls(
            limit=limit,
            remaining=remaining,
            reset_at=reset_at,
            used=used,
        )


@dataclass
class GitHubClientConfig:
    """Configuration for the GitHub API client."""

    # Authentication
    token: str | None = None
    app_id: str | None = None
    private_key: str | None = None
    installation_id: str | None = None

    # API settings
    base_url: str = "https://api.github.com"
    timeout: float = 30.0
    max_retries: int = 3
    retry_delay: float = 1.0

    # Rate limiting
    rate_limit_buffer: int = 100  # Stop requests when this many remain

    # Default repository
    default_owner: str | None = None
    default_repo: str | None = None

    # Headers
    user_agent: str = "KubeAI-Ops-Incident-Agent/1.0"
    accept_header: str = "application/vnd.github+json"
    api_version: str = "2022-11-28"

    def __post_init__(self) -> None:
        """Validate configuration."""
        # Normalize base URL
        self.base_url = self.base_url.rstrip("/")

        # For GitHub Enterprise, adjust the API path
        if self.base_url != "https://api.github.com":
            if not self.base_url.endswith("/api/v3"):
                self.base_url = f"{self.base_url}/api/v3"

    @property
    def auth_method(self) -> AuthMethod | None:
        """Determine authentication method from config."""
        if self.app_id and self.private_key:
            return AuthMethod.GITHUB_APP
        if self.token:
            return AuthMethod.PERSONAL_ACCESS_TOKEN
        return None


class GitHubClient:
    """Async HTTP client for GitHub API.

    Supports both Personal Access Token and GitHub App authentication,
    with automatic rate limit handling and retries.
    """

    def __init__(self, config: GitHubClientConfig) -> None:
        """Initialize the GitHub client.

        Args:
            config: Client configuration
        """
        self.config = config
        self.logger = logger.bind(component="github_client")
        self._client: httpx.AsyncClient | None = None
        self._rate_limit = RateLimitInfo()
        self._app_token: str | None = None
        self._app_token_expires: datetime | None = None
        self._installation_token: str | None = None
        self._installation_token_expires: datetime | None = None

    async def __aenter__(self) -> "GitHubClient":
        """Async context manager entry."""
        await self._ensure_client()
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Async context manager exit."""
        await self.close()

    async def _ensure_client(self) -> None:
        """Ensure HTTP client is initialized."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.config.timeout),
                follow_redirects=True,
            )

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _get_headers(self) -> dict[str, str]:
        """Get request headers with authentication."""
        headers = {
            "Accept": self.config.accept_header,
            "User-Agent": self.config.user_agent,
            "X-GitHub-Api-Version": self.config.api_version,
        }

        # Add authentication
        token = self._get_auth_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        return headers

    def _get_auth_token(self) -> str | None:
        """Get the appropriate authentication token."""
        if self.config.auth_method == AuthMethod.PERSONAL_ACCESS_TOKEN:
            return self.config.token
        elif self.config.auth_method == AuthMethod.GITHUB_APP:
            # Use installation token if available and not expired
            if self._installation_token and self._installation_token_expires:
                if datetime.now(timezone.utc) < self._installation_token_expires:
                    return self._installation_token
            # Fall back to app token for generating installation token
            return self._app_token
        return None

    async def _generate_jwt(self) -> str:
        """Generate a JWT for GitHub App authentication.

        Returns:
            JWT string

        Raises:
            AuthenticationError: If JWT generation fails
        """
        if not self.config.app_id or not self.config.private_key:
            raise AuthenticationError(
                "GitHub App ID and private key are required for App authentication"
            )

        try:
            import jwt
        except ImportError:
            raise AuthenticationError(
                "PyJWT package is required for GitHub App authentication. "
                "Install it with: pip install PyJWT"
            )

        now = int(time.time())
        payload = {
            "iat": now - 60,  # Issued 60 seconds ago for clock skew
            "exp": now + (10 * 60),  # Expires in 10 minutes
            "iss": self.config.app_id,
        }

        try:
            token = jwt.encode(
                payload,
                self.config.private_key,
                algorithm="RS256",
            )
            return token
        except Exception as e:
            raise AuthenticationError(f"Failed to generate JWT: {e}")

    async def _get_installation_token(self) -> str:
        """Get or refresh the installation access token.

        Returns:
            Installation access token

        Raises:
            AuthenticationError: If token generation fails
        """
        # Check if we have a valid cached token
        if self._installation_token and self._installation_token_expires:
            # Refresh if less than 5 minutes remaining
            if datetime.now(timezone.utc) < self._installation_token_expires:
                buffer = 5 * 60  # 5 minutes buffer
                expires_in = (
                    self._installation_token_expires - datetime.now(timezone.utc)
                ).total_seconds()
                if expires_in > buffer:
                    return self._installation_token

        # Generate new JWT
        jwt_token = await self._generate_jwt()
        self._app_token = jwt_token
        self._app_token_expires = datetime.now(timezone.utc)

        # Get installation token
        if not self.config.installation_id:
            raise AuthenticationError(
                "Installation ID is required for GitHub App authentication"
            )

        await self._ensure_client()
        assert self._client is not None

        url = f"{self.config.base_url}/app/installations/{self.config.installation_id}/access_tokens"

        response = await self._client.post(
            url,
            headers={
                "Accept": self.config.accept_header,
                "Authorization": f"Bearer {jwt_token}",
                "X-GitHub-Api-Version": self.config.api_version,
            },
        )

        if response.status_code != 201:
            raise AuthenticationError(
                f"Failed to get installation token: {response.status_code} {response.text}"
            )

        data = response.json()
        self._installation_token = data["token"]
        self._installation_token_expires = datetime.fromisoformat(
            data["expires_at"].replace("Z", "+00:00")
        )

        self.logger.info(
            "Generated installation token",
            expires_at=self._installation_token_expires.isoformat(),
        )

        return self._installation_token

    async def _ensure_authenticated(self) -> None:
        """Ensure we have valid authentication credentials."""
        if self.config.auth_method == AuthMethod.GITHUB_APP:
            await self._get_installation_token()

    def _check_rate_limit(self) -> None:
        """Check if we should proceed with request based on rate limit.

        Raises:
            RateLimitError: If rate limit is too low
        """
        if self._rate_limit.remaining <= self.config.rate_limit_buffer:
            raise RateLimitError(
                f"Rate limit too low: {self._rate_limit.remaining} remaining",
                reset_at=self._rate_limit.reset_at,
                remaining=self._rate_limit.remaining,
            )

    def _update_rate_limit(self, response: httpx.Response) -> None:
        """Update rate limit info from response headers.

        Args:
            response: HTTP response
        """
        self._rate_limit = RateLimitInfo.from_headers(response.headers)

    async def _handle_error_response(self, response: httpx.Response) -> None:
        """Handle error responses from GitHub API.

        Args:
            response: HTTP response

        Raises:
            GitHubAPIError: Appropriate error based on status code
        """
        status = response.status_code

        try:
            body = response.json()
        except Exception:
            body = {"message": response.text}

        message = body.get("message", f"HTTP {status}")

        if status == 401:
            raise AuthenticationError(message)
        elif status == 403:
            # Check if this is a rate limit error
            if "rate limit" in message.lower():
                raise RateLimitError(
                    message,
                    reset_at=self._rate_limit.reset_at,
                    remaining=self._rate_limit.remaining,
                )
            raise GitHubAPIError(message, status_code=status, response_body=body)
        elif status == 404:
            raise NotFoundError(message)
        elif status == 422:
            errors = body.get("errors", [])
            raise ValidationError(message, errors=errors)
        else:
            retryable = status >= 500
            raise GitHubAPIError(
                message,
                status_code=status,
                response_body=body,
                retryable=retryable,
            )

    async def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Make an authenticated request to the GitHub API.

        Args:
            method: HTTP method
            path: API path (without base URL)
            params: Query parameters
            json_data: JSON body data
            headers: Additional headers

        Returns:
            Response JSON data

        Raises:
            GitHubAPIError: On API errors
        """
        await self._ensure_client()
        await self._ensure_authenticated()
        self._check_rate_limit()

        assert self._client is not None

        url = f"{self.config.base_url}{path}"
        request_headers = self._get_headers()
        if headers:
            request_headers.update(headers)

        # Update auth header after ensuring authentication
        token = self._get_auth_token()
        if token:
            request_headers["Authorization"] = f"Bearer {token}"

        retries = 0
        last_error: Exception | None = None

        while retries <= self.config.max_retries:
            try:
                response = await self._client.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json_data,
                    headers=request_headers,
                )

                self._update_rate_limit(response)

                if response.status_code >= 400:
                    await self._handle_error_response(response)

                # Handle empty responses
                if response.status_code == 204:
                    return {}

                return response.json()

            except RateLimitError:
                raise
            except GitHubAPIError as e:
                if not e.retryable or retries >= self.config.max_retries:
                    raise
                last_error = e
                retries += 1
                await self._wait_for_retry(retries)
            except httpx.RequestError as e:
                if retries >= self.config.max_retries:
                    raise GitHubAPIError(
                        f"Request failed: {e}",
                        retryable=True,
                    )
                last_error = e
                retries += 1
                await self._wait_for_retry(retries)

        raise GitHubAPIError(f"Max retries exceeded: {last_error}")

    async def _wait_for_retry(self, retry_count: int) -> None:
        """Wait before retrying a request.

        Args:
            retry_count: Current retry attempt number
        """
        import asyncio

        delay = self.config.retry_delay * (2 ** (retry_count - 1))  # Exponential backoff
        self.logger.warning(
            "Retrying request",
            retry_count=retry_count,
            delay=delay,
        )
        await asyncio.sleep(delay)

    # Convenience methods

    async def get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a GET request.

        Args:
            path: API path
            params: Query parameters

        Returns:
            Response JSON data
        """
        return await self.request("GET", path, params=params)

    async def post(
        self,
        path: str,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a POST request.

        Args:
            path: API path
            data: Request body

        Returns:
            Response JSON data
        """
        return await self.request("POST", path, json_data=data)

    async def patch(
        self,
        path: str,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a PATCH request.

        Args:
            path: API path
            data: Request body

        Returns:
            Response JSON data
        """
        return await self.request("PATCH", path, json_data=data)

    async def delete(
        self,
        path: str,
    ) -> dict[str, Any]:
        """Make a DELETE request.

        Args:
            path: API path

        Returns:
            Response JSON data
        """
        return await self.request("DELETE", path)

    # API helper methods

    async def get_rate_limit(self) -> dict[str, Any]:
        """Get current rate limit status.

        Returns:
            Rate limit information from API
        """
        return await self.get("/rate_limit")

    async def get_authenticated_user(self) -> dict[str, Any]:
        """Get the authenticated user.

        Returns:
            User information
        """
        return await self.get("/user")

    async def test_connection(self) -> tuple[bool, str]:
        """Test the connection and authentication.

        Returns:
            Tuple of (success, message)
        """
        try:
            if self.config.auth_method == AuthMethod.GITHUB_APP:
                # For apps, just verify we can get an installation token
                await self._get_installation_token()
                return True, "GitHub App authentication successful"
            else:
                user = await self.get_authenticated_user()
                return True, f"Authenticated as {user.get('login', 'unknown')}"
        except AuthenticationError as e:
            return False, f"Authentication failed: {e}"
        except GitHubAPIError as e:
            return False, f"API error: {e}"
        except Exception as e:
            return False, f"Connection failed: {e}"

    @property
    def rate_limit(self) -> RateLimitInfo:
        """Get current rate limit information."""
        return self._rate_limit


def create_client_from_env() -> GitHubClient:
    """Create a GitHubClient from environment variables.

    Environment variables:
        GITHUB_TOKEN: Personal access token
        GITHUB_APP_ID: GitHub App ID
        GITHUB_PRIVATE_KEY: GitHub App private key (PEM format)
        GITHUB_INSTALLATION_ID: GitHub App installation ID
        GITHUB_BASE_URL: Base URL for GitHub Enterprise
        GITHUB_DEFAULT_OWNER: Default repository owner
        GITHUB_DEFAULT_REPO: Default repository name

    Returns:
        Configured GitHubClient
    """
    import os

    config = GitHubClientConfig(
        token=os.getenv("GITHUB_TOKEN"),
        app_id=os.getenv("GITHUB_APP_ID"),
        private_key=os.getenv("GITHUB_PRIVATE_KEY"),
        installation_id=os.getenv("GITHUB_INSTALLATION_ID"),
        base_url=os.getenv("GITHUB_BASE_URL", "https://api.github.com"),
        default_owner=os.getenv("GITHUB_DEFAULT_OWNER"),
        default_repo=os.getenv("GITHUB_DEFAULT_REPO"),
    )

    return GitHubClient(config)
