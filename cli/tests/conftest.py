"""Shared fixtures for KubeAI-Ops CLI tests."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import respx
from typer.testing import CliRunner

from kubeai.api import (
    DiagnosisResult,
    Incident,
    IncidentDetail,
    IncidentPriority,
    IncidentStatus,
    KubeAIClient,
    Runbook,
    RunbookExecution,
    ServiceHealth,
    ServiceStatus,
)
from kubeai.main import app


# ==============================================================================
# CLI Runner Fixtures
# ==============================================================================


@pytest.fixture
def cli_runner() -> CliRunner:
    """Create a CLI runner for testing Typer commands."""
    return CliRunner()


@pytest.fixture
def cli_runner_isolated(tmp_path) -> CliRunner:
    """Create a CLI runner with isolated filesystem."""
    runner = CliRunner()
    # Set up isolated config directory
    config_dir = tmp_path / "kubeai"
    config_dir.mkdir()
    return runner


# ==============================================================================
# API Client Fixtures
# ==============================================================================


@pytest.fixture
def mock_api_client() -> Generator[AsyncMock, None, None]:
    """Create a mock KubeAIClient."""
    client = AsyncMock(spec=KubeAIClient)
    client.base_url = "http://localhost:8080"
    client.api_key = "test-api-key"
    client.timeout = 30.0

    # Set up async context manager
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)

    yield client


@pytest.fixture
def respx_mock() -> Generator[respx.MockRouter, None, None]:
    """Create a respx mock router for HTTP requests."""
    with respx.mock(assert_all_called=False) as router:
        yield router


# ==============================================================================
# Sample Response Data Fixtures
# ==============================================================================


@pytest.fixture
def sample_datetime() -> datetime:
    """Sample datetime for testing."""
    return datetime(2024, 1, 15, 10, 30, 0, tzinfo=timezone.utc)


@pytest.fixture
def sample_service_health(sample_datetime) -> ServiceHealth:
    """Sample ServiceHealth object."""
    return ServiceHealth(
        name="order-service",
        namespace="production",
        status=ServiceStatus.HEALTHY,
        replicas_ready=3,
        replicas_desired=3,
        cpu_usage_percent=45.5,
        memory_usage_percent=62.3,
        error_rate_percent=0.05,
        latency_p99_ms=125.0,
        last_check=sample_datetime,
    )


@pytest.fixture
def sample_service_health_list(sample_datetime) -> list[ServiceHealth]:
    """Sample list of ServiceHealth objects."""
    return [
        ServiceHealth(
            name="order-service",
            namespace="production",
            status=ServiceStatus.HEALTHY,
            replicas_ready=3,
            replicas_desired=3,
            cpu_usage_percent=45.5,
            memory_usage_percent=62.3,
            error_rate_percent=0.05,
            latency_p99_ms=125.0,
            last_check=sample_datetime,
        ),
        ServiceHealth(
            name="api-gateway",
            namespace="production",
            status=ServiceStatus.DEGRADED,
            replicas_ready=2,
            replicas_desired=3,
            cpu_usage_percent=78.2,
            memory_usage_percent=85.1,
            error_rate_percent=2.5,
            latency_p99_ms=450.0,
            last_check=sample_datetime,
        ),
        ServiceHealth(
            name="notification-service",
            namespace="production",
            status=ServiceStatus.CRITICAL,
            replicas_ready=0,
            replicas_desired=2,
            cpu_usage_percent=0.0,
            memory_usage_percent=0.0,
            error_rate_percent=100.0,
            latency_p99_ms=0.0,
            last_check=sample_datetime,
        ),
    ]


@pytest.fixture
def sample_cluster_status() -> dict[str, Any]:
    """Sample cluster status response."""
    return {
        "health": "degraded",
        "nodes": {
            "ready": 5,
            "total": 6,
        },
        "workloads": {
            "pods_running": 45,
            "pods_pending": 3,
            "deployments_healthy": 12,
            "deployments_total": 14,
        },
        "resources": {
            "cpu_usage_percent": 65.5,
            "memory_usage_percent": 72.3,
        },
        "alerts": {
            "critical": 2,
            "warning": 5,
        },
    }


@pytest.fixture
def sample_diagnosis_result() -> DiagnosisResult:
    """Sample DiagnosisResult object."""
    return DiagnosisResult(
        service="order-service",
        issues=[
            {"severity": "critical", "description": "Memory leak detected in order processing"},
            {"severity": "warning", "description": "Database connection pool exhaustion"},
        ],
        root_cause="Memory leak in order processing module causing OOM kills",
        confidence=0.87,
        recommendations=[
            "Restart affected pods to clear memory",
            "Apply memory limit patch to deployment",
            "Investigate connection pool configuration",
        ],
        related_incidents=["INC-041", "INC-039"],
        log_analysis={
            "error_patterns": [
                {"pattern": "OutOfMemoryError", "count": 45},
                {"pattern": "Connection timeout", "count": 12},
            ],
            "anomalies": ["Unusual spike in error logs at 10:15 UTC"],
            "recent_errors": [
                {"timestamp": "2024-01-15T10:30:00Z", "message": "java.lang.OutOfMemoryError: Java heap space"},
            ],
        },
        metric_analysis={
            "thresholds_exceeded": [
                {"metric": "memory_usage", "value": "95%", "threshold": "80%"},
            ],
            "trends": [
                {"metric": "memory_usage", "direction": "increasing", "rate": "5%/hour"},
            ],
            "correlations": ["Memory increase correlates with order volume spike"],
        },
        trace_analysis={
            "slow_traces": [
                {"trace_id": "abc123", "duration_ms": 5000, "operation": "processOrder"},
            ],
            "error_traces": [
                {"trace_id": "def456", "error": "OutOfMemoryError"},
            ],
            "bottlenecks": [
                {"service": "order-service", "description": "Database query taking >2s"},
            ],
        },
    )


@pytest.fixture
def sample_incident(sample_datetime) -> Incident:
    """Sample Incident object."""
    return Incident(
        id="INC-042",
        title="High error rate in order-service",
        status=IncidentStatus.INVESTIGATING,
        priority=IncidentPriority.P1,
        affected_services=["order-service", "payment-service"],
        created_at=sample_datetime,
        updated_at=sample_datetime,
        resolved_at=None,
        root_cause="Memory leak causing service degradation",
        remediation_action="Rolling restart in progress",
        alert_count=5,
    )


@pytest.fixture
def sample_incident_list(sample_datetime) -> list[Incident]:
    """Sample list of Incident objects."""
    return [
        Incident(
            id="INC-042",
            title="High error rate in order-service",
            status=IncidentStatus.INVESTIGATING,
            priority=IncidentPriority.P1,
            affected_services=["order-service", "payment-service"],
            created_at=sample_datetime,
            updated_at=sample_datetime,
            alert_count=5,
        ),
        Incident(
            id="INC-041",
            title="API gateway latency spike",
            status=IncidentStatus.MITIGATING,
            priority=IncidentPriority.P2,
            affected_services=["api-gateway"],
            created_at=sample_datetime,
            alert_count=3,
        ),
        Incident(
            id="INC-040",
            title="Database connection issues",
            status=IncidentStatus.RESOLVED,
            priority=IncidentPriority.P2,
            affected_services=["database", "order-service"],
            created_at=sample_datetime,
            resolved_at=sample_datetime,
            alert_count=8,
        ),
    ]


@pytest.fixture
def sample_incident_detail(sample_datetime) -> IncidentDetail:
    """Sample IncidentDetail object."""
    return IncidentDetail(
        id="INC-042",
        title="High error rate in order-service",
        status=IncidentStatus.INVESTIGATING,
        priority=IncidentPriority.P1,
        affected_services=["order-service", "payment-service"],
        created_at=sample_datetime,
        updated_at=sample_datetime,
        description="Multiple pods experiencing high error rates and OOM kills",
        timeline=[
            {
                "timestamp": "2024-01-15T10:00:00Z",
                "event_type": "alert_added",
                "description": "High memory usage alert triggered",
                "actor": "prometheus",
            },
            {
                "timestamp": "2024-01-15T10:05:00Z",
                "event_type": "created",
                "description": "Incident created by AI agent",
                "actor": "ai-agent",
            },
            {
                "timestamp": "2024-01-15T10:15:00Z",
                "event_type": "root_cause_identified",
                "description": "Memory leak identified in order processing",
                "actor": "ai-agent",
            },
        ],
        log_findings=[
            "OutOfMemoryError occurring every 2 minutes",
            "Connection pool exhaustion warnings",
            "GC pause times exceeding threshold",
        ],
        affected_namespaces=["production", "staging"],
        root_cause="Memory leak in order processing module",
        remediation_action="Rolling restart and memory limit increase",
        alert_count=5,
    )


@pytest.fixture
def sample_runbook(sample_datetime) -> Runbook:
    """Sample Runbook object."""
    return Runbook(
        id="memory-leak-playbook",
        name="Memory Leak Remediation",
        description="Automated playbook for handling memory leak incidents",
        trigger_conditions=[
            "memory_usage > 80%",
            "oom_kill_count > 0",
        ],
        actions=[
            {"type": "diagnose", "action": "analyze_memory_usage", "description": "Analyze memory usage patterns"},
            {"type": "remediate", "action": "restart_pods", "description": "Perform rolling restart"},
            {"type": "verify", "action": "check_health", "description": "Verify service health"},
        ],
        requires_approval=True,
        cooldown_minutes=15,
        last_executed=sample_datetime,
        execution_count=12,
    )


@pytest.fixture
def sample_runbook_list(sample_datetime) -> list[Runbook]:
    """Sample list of Runbook objects."""
    return [
        Runbook(
            id="memory-leak-playbook",
            name="Memory Leak Remediation",
            description="Automated playbook for handling memory leak incidents",
            trigger_conditions=["memory_usage > 80%"],
            actions=[{"type": "remediate", "action": "restart_pods", "description": "Rolling restart"}],
            requires_approval=True,
            cooldown_minutes=15,
            execution_count=12,
        ),
        Runbook(
            id="scale-up-playbook",
            name="Scale Up Service",
            description="Scale up service replicas",
            trigger_conditions=["cpu_usage > 70%"],
            actions=[{"type": "scale", "action": "increase_replicas", "description": "Scale up by 2"}],
            requires_approval=False,
            cooldown_minutes=5,
            execution_count=45,
        ),
        Runbook(
            id="pod-restart-playbook",
            name="Pod Restart",
            description="Restart failing pods",
            trigger_conditions=["restart_count > 5"],
            actions=[{"type": "remediate", "action": "delete_pod", "description": "Delete and recreate pod"}],
            requires_approval=False,
            cooldown_minutes=10,
            execution_count=23,
        ),
    ]


@pytest.fixture
def sample_runbook_execution(sample_datetime) -> RunbookExecution:
    """Sample RunbookExecution object."""
    return RunbookExecution(
        runbook_id="memory-leak-playbook",
        execution_id="exec-abc123",
        status="completed",
        started_at=sample_datetime,
        completed_at=sample_datetime,
        steps_completed=3,
        steps_total=3,
        output=[
            {"step": 1, "action": "analyze_memory", "status": "success", "message": "Memory analysis complete"},
            {"step": 2, "action": "restart_pods", "status": "success", "message": "3 pods restarted"},
            {"step": 3, "action": "verify_health", "status": "success", "message": "Service healthy"},
        ],
        error=None,
    )


@pytest.fixture
def sample_runbook_execution_running(sample_datetime) -> RunbookExecution:
    """Sample running RunbookExecution object."""
    return RunbookExecution(
        runbook_id="memory-leak-playbook",
        execution_id="exec-def456",
        status="running",
        started_at=sample_datetime,
        completed_at=None,
        steps_completed=1,
        steps_total=3,
        output=[
            {"step": 1, "action": "analyze_memory", "status": "success", "message": "Memory analysis complete"},
        ],
        error=None,
    )


@pytest.fixture
def sample_runbook_execution_failed(sample_datetime) -> RunbookExecution:
    """Sample failed RunbookExecution object."""
    return RunbookExecution(
        runbook_id="memory-leak-playbook",
        execution_id="exec-ghi789",
        status="failed",
        started_at=sample_datetime,
        completed_at=sample_datetime,
        steps_completed=2,
        steps_total=3,
        output=[
            {"step": 1, "action": "analyze_memory", "status": "success", "message": "Memory analysis complete"},
            {"step": 2, "action": "restart_pods", "status": "failed", "message": "Failed to restart pod-abc"},
        ],
        error="Pod restart failed: permission denied",
    )


# ==============================================================================
# API Response Fixtures
# ==============================================================================


@pytest.fixture
def api_health_response() -> dict[str, Any]:
    """Sample health check response."""
    return {
        "status": "healthy",
        "version": "0.1.0",
        "uptime": 86400,
    }


@pytest.fixture
def api_services_response(sample_datetime) -> dict[str, Any]:
    """Sample services status API response."""
    return {
        "services": [
            {
                "name": "order-service",
                "namespace": "production",
                "status": "healthy",
                "replicas_ready": 3,
                "replicas_desired": 3,
                "cpu_usage_percent": 45.5,
                "memory_usage_percent": 62.3,
                "error_rate_percent": 0.05,
                "latency_p99_ms": 125.0,
                "last_check": sample_datetime.isoformat(),
            },
            {
                "name": "api-gateway",
                "namespace": "production",
                "status": "degraded",
                "replicas_ready": 2,
                "replicas_desired": 3,
                "cpu_usage_percent": 78.2,
                "memory_usage_percent": 85.1,
                "error_rate_percent": 2.5,
                "latency_p99_ms": 450.0,
                "last_check": sample_datetime.isoformat(),
            },
        ]
    }


@pytest.fixture
def api_incidents_response(sample_datetime) -> dict[str, Any]:
    """Sample incidents API response."""
    return {
        "incidents": [
            {
                "id": "INC-042",
                "title": "High error rate in order-service",
                "status": "investigating",
                "priority": "P1",
                "affected_services": ["order-service", "payment-service"],
                "created_at": sample_datetime.isoformat(),
                "updated_at": sample_datetime.isoformat(),
                "alert_count": 5,
            },
            {
                "id": "INC-041",
                "title": "API gateway latency spike",
                "status": "mitigating",
                "priority": "P2",
                "affected_services": ["api-gateway"],
                "created_at": sample_datetime.isoformat(),
                "alert_count": 3,
            },
        ]
    }


@pytest.fixture
def api_runbooks_response() -> dict[str, Any]:
    """Sample runbooks API response."""
    return {
        "runbooks": [
            {
                "id": "memory-leak-playbook",
                "name": "Memory Leak Remediation",
                "description": "Automated playbook for handling memory leak incidents",
                "trigger_conditions": ["memory_usage > 80%"],
                "actions": [{"type": "remediate", "action": "restart_pods", "description": "Rolling restart"}],
                "requires_approval": True,
                "cooldown_minutes": 15,
                "execution_count": 12,
            },
        ]
    }


# ==============================================================================
# Configuration Fixtures
# ==============================================================================


@pytest.fixture
def mock_config_dir(tmp_path) -> Generator[Any, None, None]:
    """Create a temporary config directory and mock environment."""
    config_dir = tmp_path / "kubeai"
    config_dir.mkdir()

    # Save original value
    original_value = os.environ.get("KUBEAI_CONFIG_DIR")

    os.environ["KUBEAI_CONFIG_DIR"] = str(config_dir)
    try:
        yield config_dir
    finally:
        # Restore original value
        if original_value is None:
            os.environ.pop("KUBEAI_CONFIG_DIR", None)
        else:
            os.environ["KUBEAI_CONFIG_DIR"] = original_value


@pytest.fixture
def sample_config() -> dict[str, Any]:
    """Sample configuration dictionary."""
    return {
        "default": {
            "api_url": "http://localhost:8080",
            "timeout": 30.0,
            "output_format": "table",
        },
        "production": {
            "api_url": "https://api.kubeai-ops.io",
            "api_key": "prod-api-key-12345",
            "timeout": 60.0,
            "output_format": "json",
        },
    }


@pytest.fixture
def mock_config_file(mock_config_dir, sample_config) -> Any:
    """Create a mock configuration file."""
    import toml

    config_file = mock_config_dir / "config.toml"
    with open(config_file, "w") as f:
        toml.dump(sample_config, f)

    return config_file


# ==============================================================================
# HTTP Mock Fixtures
# ==============================================================================


@pytest.fixture
def base_url() -> str:
    """Base URL for API requests."""
    return "http://localhost:8080"


@pytest.fixture
def mock_httpx_client(
    respx_mock,
    base_url,
    api_health_response,
    api_services_response,
    sample_cluster_status,
    api_incidents_response,
    api_runbooks_response,
) -> respx.MockRouter:
    """Set up common HTTP mocks for API testing."""
    # Health check
    respx_mock.get(f"{base_url}/health").mock(
        return_value=httpx.Response(200, json=api_health_response)
    )

    # Cluster status
    respx_mock.get(f"{base_url}/api/v1/status/cluster").mock(
        return_value=httpx.Response(200, json=sample_cluster_status)
    )

    # Services status
    respx_mock.get(f"{base_url}/api/v1/status/services").mock(
        return_value=httpx.Response(200, json=api_services_response)
    )

    # Incidents
    respx_mock.get(f"{base_url}/api/v1/incidents").mock(
        return_value=httpx.Response(200, json=api_incidents_response)
    )

    # Runbooks
    respx_mock.get(f"{base_url}/api/v1/runbooks").mock(
        return_value=httpx.Response(200, json=api_runbooks_response)
    )

    return respx_mock


# ==============================================================================
# Utility Functions
# ==============================================================================


def create_mock_response(status_code: int, json_data: dict[str, Any] | None = None) -> httpx.Response:
    """Create a mock HTTP response."""
    return httpx.Response(status_code, json=json_data or {})


def create_error_response(status_code: int, detail: str) -> httpx.Response:
    """Create a mock error HTTP response."""
    return httpx.Response(status_code, json={"detail": detail})
