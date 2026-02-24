"""Jira API client with async HTTP calls.

This module provides an async HTTP client for interacting with Jira's REST API,
supporting both Jira Cloud and Jira Server/Data Center installations.
"""

import asyncio
import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from urllib.parse import urljoin, urlparse

import structlog

try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False
    httpx = None

logger = structlog.get_logger(__name__)


class JiraDeploymentType(str, Enum):
    """Type of Jira deployment."""

    CLOUD = "cloud"
    SERVER = "server"
    DATA_CENTER = "data_center"


class JiraAuthType(str, Enum):
    """Authentication type for Jira API."""

    BASIC = "basic"  # Email + API token (Cloud) or username + password (Server)
    OAUTH = "oauth"  # OAuth 2.0 (Cloud only)
    PAT = "pat"  # Personal Access Token (Server/DC)


@dataclass
class JiraConfig:
    """Configuration for Jira client.

    Attributes:
        url: Jira instance URL (e.g., https://your-org.atlassian.net)
        email: User email for authentication (Cloud)
        api_token: API token for authentication
        username: Username for Server/DC authentication
        password: Password for Server/DC authentication
        oauth_token: OAuth 2.0 access token
        personal_access_token: PAT for Server/DC
        deployment_type: Type of Jira deployment
        auth_type: Authentication method to use
        timeout: HTTP request timeout in seconds
        max_retries: Maximum number of retry attempts
        retry_delay: Initial delay between retries in seconds
        verify_ssl: Whether to verify SSL certificates
        default_project: Default project key for operations
    """

    url: str
    email: str | None = None
    api_token: str | None = None
    username: str | None = None
    password: str | None = None
    oauth_token: str | None = None
    personal_access_token: str | None = None
    deployment_type: JiraDeploymentType = JiraDeploymentType.CLOUD
    auth_type: JiraAuthType = JiraAuthType.BASIC
    timeout: float = 30.0
    max_retries: int = 3
    retry_delay: float = 1.0
    verify_ssl: bool = True
    default_project: str | None = None

    def __post_init__(self) -> None:
        """Validate configuration after initialization."""
        # Normalize URL
        if not self.url.endswith("/"):
            self.url = self.url.rstrip("/")

        # Auto-detect deployment type from URL
        if "atlassian.net" in self.url:
            self.deployment_type = JiraDeploymentType.CLOUD

    @classmethod
    def from_env(cls) -> "JiraConfig":
        """Create configuration from environment variables.

        Environment variables:
            JIRA_URL: Jira instance URL
            JIRA_EMAIL: User email (Cloud)
            JIRA_API_TOKEN: API token
            JIRA_USERNAME: Username (Server/DC)
            JIRA_PASSWORD: Password (Server/DC)
            JIRA_PAT: Personal Access Token (Server/DC)
            JIRA_DEFAULT_PROJECT: Default project key
            JIRA_DEPLOYMENT_TYPE: Deployment type (cloud, server, data_center)

        Returns:
            JiraConfig instance

        Raises:
            ValueError: If required environment variables are missing
        """
        import os

        url = os.environ.get("JIRA_URL")
        if not url:
            raise ValueError("JIRA_URL environment variable is required")

        deployment_type_str = os.environ.get("JIRA_DEPLOYMENT_TYPE", "cloud").lower()
        try:
            deployment_type = JiraDeploymentType(deployment_type_str)
        except ValueError:
            deployment_type = JiraDeploymentType.CLOUD

        # Determine auth type based on available credentials
        email = os.environ.get("JIRA_EMAIL")
        api_token = os.environ.get("JIRA_API_TOKEN")
        username = os.environ.get("JIRA_USERNAME")
        password = os.environ.get("JIRA_PASSWORD")
        pat = os.environ.get("JIRA_PAT")

        if pat:
            auth_type = JiraAuthType.PAT
        elif email and api_token:
            auth_type = JiraAuthType.BASIC
        elif username and password:
            auth_type = JiraAuthType.BASIC
        else:
            raise ValueError(
                "Jira authentication required. Set either "
                "JIRA_EMAIL + JIRA_API_TOKEN (Cloud), "
                "JIRA_USERNAME + JIRA_PASSWORD (Server), or "
                "JIRA_PAT (Server/DC)"
            )

        return cls(
            url=url,
            email=email,
            api_token=api_token,
            username=username,
            password=password,
            personal_access_token=pat,
            deployment_type=deployment_type,
            auth_type=auth_type,
            default_project=os.environ.get("JIRA_DEFAULT_PROJECT"),
        )

    def get_api_base_url(self) -> str:
        """Get the base URL for API calls.

        Returns:
            API base URL with version prefix
        """
        if self.deployment_type == JiraDeploymentType.CLOUD:
            return f"{self.url}/rest/api/3"
        return f"{self.url}/rest/api/2"

    def get_auth_header(self) -> dict[str, str]:
        """Get the authorization header for API calls.

        Returns:
            Dictionary with Authorization header
        """
        if self.auth_type == JiraAuthType.PAT:
            return {"Authorization": f"Bearer {self.personal_access_token}"}

        if self.auth_type == JiraAuthType.OAUTH:
            return {"Authorization": f"Bearer {self.oauth_token}"}

        # Basic auth
        if self.deployment_type == JiraDeploymentType.CLOUD:
            # Cloud uses email:api_token
            credentials = f"{self.email}:{self.api_token}"
        else:
            # Server uses username:password
            credentials = f"{self.username}:{self.password}"

        encoded = base64.b64encode(credentials.encode()).decode()
        return {"Authorization": f"Basic {encoded}"}


@dataclass
class JiraResponse:
    """Response from Jira API call.

    Attributes:
        success: Whether the request was successful
        status_code: HTTP status code
        data: Response data (parsed JSON)
        error: Error message if failed
        headers: Response headers
        request_id: Jira request ID for debugging
    """

    success: bool
    status_code: int
    data: dict[str, Any] | list[Any] | None = None
    error: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    request_id: str | None = None

    @property
    def is_rate_limited(self) -> bool:
        """Check if response indicates rate limiting."""
        return self.status_code == 429

    @property
    def retry_after(self) -> int | None:
        """Get retry-after value if rate limited."""
        if self.is_rate_limited:
            retry_after = self.headers.get("Retry-After")
            if retry_after:
                return int(retry_after)
        return None


class JiraClientError(Exception):
    """Base exception for Jira client errors."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response: JiraResponse | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response = response


class JiraAuthenticationError(JiraClientError):
    """Authentication failed."""

    pass


class JiraRateLimitError(JiraClientError):
    """Rate limit exceeded."""

    def __init__(
        self,
        message: str,
        retry_after: int | None = None,
        response: JiraResponse | None = None,
    ) -> None:
        super().__init__(message, status_code=429, response=response)
        self.retry_after = retry_after


class JiraNotFoundError(JiraClientError):
    """Resource not found."""

    pass


class JiraValidationError(JiraClientError):
    """Request validation failed."""

    pass


class JiraClient:
    """Async HTTP client for Jira REST API.

    Supports both Jira Cloud and Jira Server/Data Center installations.

    Example usage:
        ```python
        config = JiraConfig.from_env()
        client = JiraClient(config)

        # Create an issue
        issue = await client.create_issue(
            project_key="PROJ",
            issue_type="Bug",
            summary="API error in production",
            description="Error details...",
        )

        # Get issue details
        issue = await client.get_issue("PROJ-123")

        # Add a comment
        await client.add_comment("PROJ-123", "Investigating this issue...")

        # Close the client
        await client.close()
        ```
    """

    def __init__(self, config: JiraConfig) -> None:
        """Initialize the Jira client.

        Args:
            config: Jira configuration

        Raises:
            RuntimeError: If httpx is not installed
        """
        if not HTTPX_AVAILABLE:
            raise RuntimeError(
                "httpx library is not installed. "
                "Install it with: pip install httpx"
            )

        self.config = config
        self._client: httpx.AsyncClient | None = None
        self._logger = logger.bind(
            component="jira_client",
            jira_url=config.url,
            deployment_type=config.deployment_type.value,
        )

    @property
    def client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client.

        Returns:
            Configured httpx AsyncClient
        """
        if self._client is None or self._client.is_closed:
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json",
                **self.config.get_auth_header(),
            }

            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.config.timeout),
                headers=headers,
                verify=self.config.verify_ssl,
            )

        return self._client

    async def close(self) -> None:
        """Close the HTTP client connection."""
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def _request(
        self,
        method: str,
        endpoint: str,
        data: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> JiraResponse:
        """Make an HTTP request to the Jira API.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            endpoint: API endpoint path (without base URL)
            data: Request body data
            params: Query parameters
            **kwargs: Additional arguments for httpx

        Returns:
            JiraResponse with parsed data

        Raises:
            JiraClientError: If the request fails after all retries
        """
        url = urljoin(self.config.get_api_base_url() + "/", endpoint.lstrip("/"))

        last_error: Exception | None = None
        retry_delay = self.config.retry_delay

        for attempt in range(self.config.max_retries):
            try:
                self._logger.debug(
                    "Making Jira API request",
                    method=method,
                    endpoint=endpoint,
                    attempt=attempt + 1,
                )

                response = await self.client.request(
                    method=method,
                    url=url,
                    json=data,
                    params=params,
                    **kwargs,
                )

                # Extract request ID for debugging
                request_id = response.headers.get("X-Request-Id")

                # Parse response
                response_data = None
                if response.content:
                    try:
                        response_data = response.json()
                    except Exception:
                        response_data = {"raw": response.text}

                jira_response = JiraResponse(
                    success=response.is_success,
                    status_code=response.status_code,
                    data=response_data,
                    headers=dict(response.headers),
                    request_id=request_id,
                )

                # Handle specific error codes
                if response.status_code == 401:
                    raise JiraAuthenticationError(
                        "Authentication failed. Check your credentials.",
                        status_code=401,
                        response=jira_response,
                    )

                if response.status_code == 403:
                    raise JiraAuthenticationError(
                        "Access forbidden. Check your permissions.",
                        status_code=403,
                        response=jira_response,
                    )

                if response.status_code == 404:
                    error_msg = "Resource not found"
                    if isinstance(response_data, dict):
                        error_msg = response_data.get("errorMessages", [error_msg])[0]
                    raise JiraNotFoundError(
                        error_msg,
                        status_code=404,
                        response=jira_response,
                    )

                if response.status_code == 429:
                    retry_after = jira_response.retry_after or int(retry_delay)
                    raise JiraRateLimitError(
                        f"Rate limit exceeded. Retry after {retry_after}s",
                        retry_after=retry_after,
                        response=jira_response,
                    )

                if response.status_code == 400:
                    error_msg = "Invalid request"
                    if isinstance(response_data, dict):
                        errors = response_data.get("errors", {})
                        error_messages = response_data.get("errorMessages", [])
                        if errors:
                            error_msg = str(errors)
                        elif error_messages:
                            error_msg = "; ".join(error_messages)
                    raise JiraValidationError(
                        error_msg,
                        status_code=400,
                        response=jira_response,
                    )

                if not response.is_success:
                    error_msg = f"Request failed with status {response.status_code}"
                    if isinstance(response_data, dict):
                        error_messages = response_data.get("errorMessages", [])
                        if error_messages:
                            error_msg = "; ".join(error_messages)

                    jira_response.error = error_msg

                    # Retry on server errors
                    if 500 <= response.status_code < 600:
                        last_error = JiraClientError(
                            error_msg,
                            status_code=response.status_code,
                            response=jira_response,
                        )
                        if attempt < self.config.max_retries - 1:
                            self._logger.warning(
                                "Server error, retrying",
                                status_code=response.status_code,
                                retry_delay=retry_delay,
                            )
                            await asyncio.sleep(retry_delay)
                            retry_delay *= 2
                            continue

                return jira_response

            except JiraRateLimitError as e:
                last_error = e
                if attempt < self.config.max_retries - 1:
                    wait_time = e.retry_after or retry_delay
                    self._logger.warning(
                        "Rate limited, waiting before retry",
                        retry_after=wait_time,
                        attempt=attempt + 1,
                    )
                    await asyncio.sleep(wait_time)
                    retry_delay *= 2
                    continue
                raise

            except (JiraAuthenticationError, JiraNotFoundError, JiraValidationError):
                # Don't retry these errors
                raise

            except httpx.TimeoutException as e:
                last_error = e
                self._logger.warning(
                    "Request timeout",
                    attempt=attempt + 1,
                    error=str(e),
                )
                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(retry_delay)
                    retry_delay *= 2
                    continue

            except httpx.HTTPError as e:
                last_error = e
                self._logger.error(
                    "HTTP error",
                    attempt=attempt + 1,
                    error=str(e),
                )
                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(retry_delay)
                    retry_delay *= 2
                    continue

        raise JiraClientError(
            f"Request failed after {self.config.max_retries} attempts: {last_error}",
        )

    async def get(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
    ) -> JiraResponse:
        """Make a GET request.

        Args:
            endpoint: API endpoint
            params: Query parameters

        Returns:
            JiraResponse
        """
        return await self._request("GET", endpoint, params=params)

    async def post(
        self,
        endpoint: str,
        data: dict[str, Any] | None = None,
    ) -> JiraResponse:
        """Make a POST request.

        Args:
            endpoint: API endpoint
            data: Request body

        Returns:
            JiraResponse
        """
        return await self._request("POST", endpoint, data=data)

    async def put(
        self,
        endpoint: str,
        data: dict[str, Any] | None = None,
    ) -> JiraResponse:
        """Make a PUT request.

        Args:
            endpoint: API endpoint
            data: Request body

        Returns:
            JiraResponse
        """
        return await self._request("PUT", endpoint, data=data)

    async def delete(
        self,
        endpoint: str,
    ) -> JiraResponse:
        """Make a DELETE request.

        Args:
            endpoint: API endpoint

        Returns:
            JiraResponse
        """
        return await self._request("DELETE", endpoint)

    # Convenience methods

    async def get_server_info(self) -> JiraResponse:
        """Get Jira server information.

        Returns:
            JiraResponse with server info
        """
        return await self.get("/serverInfo")

    async def get_myself(self) -> JiraResponse:
        """Get current user information.

        Returns:
            JiraResponse with user info
        """
        return await self.get("/myself")

    async def test_connection(self) -> tuple[bool, str]:
        """Test the connection to Jira.

        Returns:
            Tuple of (success, message)
        """
        try:
            response = await self.get_myself()
            if response.success and response.data:
                user_name = response.data.get("displayName", "Unknown")
                return True, f"Connected as {user_name}"
            return False, f"Connection failed: {response.error}"
        except JiraAuthenticationError as e:
            return False, f"Authentication failed: {e}"
        except Exception as e:
            return False, f"Connection error: {e}"

    async def health_check(self) -> bool:
        """Check if Jira API is accessible.

        Returns:
            True if healthy
        """
        try:
            success, _ = await self.test_connection()
            return success
        except Exception:
            return False

    async def get_project(self, project_key: str) -> JiraResponse:
        """Get project details.

        Args:
            project_key: Project key

        Returns:
            JiraResponse with project data
        """
        return await self.get(f"/project/{project_key}")

    async def get_issue_types(self, project_key: str) -> JiraResponse:
        """Get available issue types for a project.

        Args:
            project_key: Project key

        Returns:
            JiraResponse with issue types
        """
        response = await self.get(f"/project/{project_key}")
        if response.success and response.data:
            return JiraResponse(
                success=True,
                status_code=response.status_code,
                data=response.data.get("issueTypes", []),
            )
        return response

    async def get_priorities(self) -> JiraResponse:
        """Get available priorities.

        Returns:
            JiraResponse with priorities
        """
        return await self.get("/priority")

    async def get_statuses(self, project_key: str | None = None) -> JiraResponse:
        """Get available statuses.

        Args:
            project_key: Optional project key to filter statuses

        Returns:
            JiraResponse with statuses
        """
        if project_key:
            return await self.get(f"/project/{project_key}/statuses")
        return await self.get("/status")

    async def search_users(
        self,
        query: str,
        max_results: int = 50,
    ) -> JiraResponse:
        """Search for users.

        Args:
            query: Search query
            max_results: Maximum results to return

        Returns:
            JiraResponse with users
        """
        params = {"query": query, "maxResults": max_results}
        return await self.get("/user/search", params=params)

    async def get_transitions(self, issue_key: str) -> JiraResponse:
        """Get available transitions for an issue.

        Args:
            issue_key: Issue key

        Returns:
            JiraResponse with transitions
        """
        return await self.get(f"/issue/{issue_key}/transitions")

    async def get_fields(self) -> JiraResponse:
        """Get all available fields.

        Returns:
            JiraResponse with field definitions
        """
        return await self.get("/field")

    async def get_custom_field_options(
        self,
        field_id: str,
        context_id: str | None = None,
    ) -> JiraResponse:
        """Get options for a custom field.

        Args:
            field_id: Custom field ID
            context_id: Optional context ID

        Returns:
            JiraResponse with field options
        """
        endpoint = f"/field/{field_id}/option"
        if context_id:
            endpoint = f"/field/{field_id}/context/{context_id}/option"
        return await self.get(endpoint)


async def create_jira_client(
    url: str | None = None,
    email: str | None = None,
    api_token: str | None = None,
    **kwargs: Any,
) -> JiraClient:
    """Factory function to create a Jira client.

    If parameters are not provided, reads from environment variables.

    Args:
        url: Jira instance URL
        email: User email
        api_token: API token
        **kwargs: Additional config parameters

    Returns:
        Configured JiraClient instance
    """
    if url and email and api_token:
        config = JiraConfig(
            url=url,
            email=email,
            api_token=api_token,
            **kwargs,
        )
    else:
        config = JiraConfig.from_env()

    client = JiraClient(config)

    # Test connection
    success, message = await client.test_connection()
    if not success:
        logger.warning("Jira connection test failed", message=message)

    return client
