"""API client for KubeAI-Ops incident agent."""

from __future__ import annotations

import asyncio
from datetime import datetime
from enum import Enum
from typing import Any

import httpx
from pydantic import BaseModel, Field
from rich.console import Console

console = Console()


class APIError(Exception):
    """API request error."""

    def __init__(self, message: str, status_code: int | None = None, detail: str | None = None):
        self.message = message
        self.status_code = status_code
        self.detail = detail
        super().__init__(message)


class ServiceStatus(str, Enum):
    """Service health status."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class IncidentStatus(str, Enum):
    """Incident lifecycle status."""

    OPEN = "open"
    INVESTIGATING = "investigating"
    MITIGATING = "mitigating"
    RESOLVED = "resolved"


class IncidentPriority(str, Enum):
    """Incident priority levels."""

    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class ServiceHealth(BaseModel):
    """Service health information."""

    name: str
    namespace: str
    status: ServiceStatus
    replicas_ready: int = 0
    replicas_desired: int = 0
    cpu_usage_percent: float = 0.0
    memory_usage_percent: float = 0.0
    error_rate_percent: float = 0.0
    latency_p99_ms: float = 0.0
    last_check: datetime | None = None


class DiagnosisResult(BaseModel):
    """AI-powered diagnosis result."""

    service: str
    issues: list[dict[str, Any]] = Field(default_factory=list)
    root_cause: str | None = None
    confidence: float = 0.0
    recommendations: list[str] = Field(default_factory=list)
    related_incidents: list[str] = Field(default_factory=list)
    log_analysis: dict[str, Any] | None = None
    metric_analysis: dict[str, Any] | None = None
    trace_analysis: dict[str, Any] | None = None


class Incident(BaseModel):
    """Incident summary model."""

    id: str
    title: str
    status: IncidentStatus
    priority: IncidentPriority
    affected_services: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime | None = None
    resolved_at: datetime | None = None
    root_cause: str | None = None
    remediation_action: str | None = None
    alert_count: int = 0


class IncidentDetail(Incident):
    """Detailed incident model."""

    description: str = ""
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    log_findings: list[str] = Field(default_factory=list)
    affected_namespaces: list[str] = Field(default_factory=list)


class Runbook(BaseModel):
    """Runbook definition."""

    id: str
    name: str
    description: str
    trigger_conditions: list[str] = Field(default_factory=list)
    actions: list[dict[str, Any]] = Field(default_factory=list)
    requires_approval: bool = False
    cooldown_minutes: int = 5
    last_executed: datetime | None = None
    execution_count: int = 0


class RunbookExecution(BaseModel):
    """Runbook execution result."""

    runbook_id: str
    execution_id: str
    status: str
    started_at: datetime
    completed_at: datetime | None = None
    steps_completed: int = 0
    steps_total: int = 0
    output: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None


class KubeAIClient:
    """Async HTTP client for KubeAI-Ops API."""

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        api_key: str | None = None,
        timeout: float = 30.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "KubeAIClient":
        """Enter async context."""
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            headers=self._get_headers(),
        )
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Exit async context."""
        if self._client:
            await self._client.aclose()
            self._client = None

    def _get_headers(self) -> dict[str, str]:
        """Get request headers."""
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "kubeai-cli/0.1.0",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make an API request."""
        if not self._client:
            raise APIError("Client not initialized. Use async context manager.")

        try:
            response = await self._client.request(
                method=method,
                url=path,
                params=params,
                json=json_data,
            )

            if response.status_code >= 400:
                error_detail = None
                try:
                    error_data = response.json()
                    error_detail = error_data.get("detail") or error_data.get("message")
                except Exception:
                    error_detail = response.text

                raise APIError(
                    message=f"API request failed: {response.status_code}",
                    status_code=response.status_code,
                    detail=error_detail,
                )

            if response.status_code == 204:
                return {}

            return response.json()

        except httpx.ConnectError as e:
            raise APIError(
                f"Failed to connect to API at {self.base_url}: {e}",
                detail="Check that the KubeAI-Ops API server is running.",
            ) from e
        except httpx.TimeoutException as e:
            raise APIError(
                f"Request timed out after {self.timeout}s",
                detail="The API server may be overloaded or unreachable.",
            ) from e
        except httpx.RequestError as e:
            raise APIError(f"Request error: {e}") from e

    # Status endpoints
    async def get_cluster_status(self) -> dict[str, Any]:
        """Get overall cluster status."""
        return await self._request("GET", "/api/v1/status/cluster")

    async def get_services_status(self, namespace: str | None = None) -> list[ServiceHealth]:
        """Get status of all services."""
        params = {"namespace": namespace} if namespace else None
        data = await self._request("GET", "/api/v1/status/services", params=params)
        return [ServiceHealth(**s) for s in data.get("services", [])]

    async def get_service_status(self, service: str, namespace: str | None = None) -> ServiceHealth:
        """Get status of a specific service."""
        params = {"namespace": namespace} if namespace else None
        data = await self._request("GET", f"/api/v1/status/services/{service}", params=params)
        return ServiceHealth(**data)

    # Diagnosis endpoints
    async def diagnose_service(
        self,
        service: str,
        namespace: str | None = None,
        deep: bool = False,
    ) -> DiagnosisResult:
        """Run AI-powered diagnosis on a service."""
        params = {
            "namespace": namespace,
            "deep": deep,
        }
        params = {k: v for k, v in params.items() if v is not None}
        data = await self._request("POST", f"/api/v1/diagnose/{service}", params=params)
        return DiagnosisResult(**data)

    # Incident endpoints
    async def list_incidents(
        self,
        status: IncidentStatus | None = None,
        priority: IncidentPriority | None = None,
        service: str | None = None,
        limit: int = 50,
    ) -> list[Incident]:
        """List incidents with optional filters."""
        params: dict[str, Any] = {"limit": limit}
        if status:
            params["status"] = status.value
        if priority:
            params["priority"] = priority.value
        if service:
            params["service"] = service

        data = await self._request("GET", "/api/v1/incidents", params=params)
        return [Incident(**inc) for inc in data.get("incidents", [])]

    async def get_incident(self, incident_id: str) -> IncidentDetail:
        """Get detailed incident information."""
        data = await self._request("GET", f"/api/v1/incidents/{incident_id}")
        return IncidentDetail(**data)

    async def resolve_incident(self, incident_id: str, note: str | None = None) -> Incident:
        """Resolve an incident."""
        json_data = {}
        if note:
            json_data["resolution_note"] = note
        data = await self._request(
            "POST",
            f"/api/v1/incidents/{incident_id}/resolve",
            json_data=json_data if json_data else None,
        )
        return Incident(**data)

    async def add_incident_note(self, incident_id: str, note: str) -> dict[str, Any]:
        """Add a note to an incident timeline."""
        return await self._request(
            "POST",
            f"/api/v1/incidents/{incident_id}/notes",
            json_data={"note": note},
        )

    # Runbook endpoints
    async def list_runbooks(self, service: str | None = None) -> list[Runbook]:
        """List available runbooks."""
        params = {"service": service} if service else None
        data = await self._request("GET", "/api/v1/runbooks", params=params)
        return [Runbook(**rb) for rb in data.get("runbooks", [])]

    async def get_runbook(self, runbook_id: str) -> Runbook:
        """Get runbook details."""
        data = await self._request("GET", f"/api/v1/runbooks/{runbook_id}")
        return Runbook(**data)

    async def execute_runbook(
        self,
        runbook_id: str,
        service: str | None = None,
        dry_run: bool = False,
        parameters: dict[str, Any] | None = None,
    ) -> RunbookExecution:
        """Execute a runbook."""
        json_data: dict[str, Any] = {
            "dry_run": dry_run,
        }
        if service:
            json_data["service"] = service
        if parameters:
            json_data["parameters"] = parameters

        data = await self._request(
            "POST",
            f"/api/v1/runbooks/{runbook_id}/execute",
            json_data=json_data,
        )
        return RunbookExecution(**data)

    async def get_execution_status(self, execution_id: str) -> RunbookExecution:
        """Get runbook execution status."""
        data = await self._request("GET", f"/api/v1/executions/{execution_id}")
        return RunbookExecution(**data)

    # Health check
    async def health_check(self) -> dict[str, Any]:
        """Check API health."""
        return await self._request("GET", "/health")


def run_async(coro: Any) -> Any:
    """Run an async coroutine synchronously."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop, use asyncio.run() which creates a new loop
        return asyncio.run(coro)
    else:
        # If there's a running loop, use it
        return loop.run_until_complete(coro)


def get_client_from_config(config: dict[str, Any]) -> KubeAIClient:
    """Create a client from configuration."""
    return KubeAIClient(
        base_url=config.get("api_url", "http://localhost:8080"),
        api_key=config.get("api_key"),
        timeout=config.get("timeout", 30.0),
    )
