"""Pytest configuration and fixtures for AI Incident Agent tests.

This module provides comprehensive shared fixtures for testing all components
of the AI Incident Agent, including AI engines, integrations, ChatOps,
runbooks, learning systems, auth/RBAC, multi-cluster, and privacy features.
"""

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

# Set testing environment before importing agent modules
os.environ["TESTING"] = "true"
os.environ["AI_ENGINE"] = "mock"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from agent.database.models import (
    ActionType,
    Alert,
    AlertSeverity,
    AlertStatus,
    Base,
    CooldownEntry,
    EventType,
    Incident,
    IncidentEvent,
    IncidentPriority,
    IncidentStatus,
    RemediationAction,
    RemediationStatus,
)
from agent.database.repositories import (
    AlertRepository,
    CooldownRepository,
    IncidentRepository,
    RemediationRepository,
)
from agent.ai_engine.base import (
    Analysis,
    RemediationSuggestion,
    ActionType as AIActionType,
    RiskLevel,
)
from agent.models.alert import Alert as AlertModel, AlertGroup, AlertSeverity as ModelAlertSeverity
from agent.models.incident import Incident as IncidentModel, IncidentPriority as ModelIncidentPriority


# =============================================================================
# Event Loop Fixtures
# =============================================================================


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


# =============================================================================
# Database Fixtures
# =============================================================================


@pytest_asyncio.fixture(scope="function")
async def async_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Create an in-memory SQLite async engine for testing."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def db_session(async_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Create a database session for testing."""
    async_session_factory = sessionmaker(
        async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )

    async with async_session_factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def incident_repository(db_session: AsyncSession) -> IncidentRepository:
    """Create an IncidentRepository instance."""
    return IncidentRepository(db_session)


@pytest_asyncio.fixture
async def alert_repository(db_session: AsyncSession) -> AlertRepository:
    """Create an AlertRepository instance."""
    return AlertRepository(db_session)


@pytest_asyncio.fixture
async def remediation_repository(db_session: AsyncSession) -> RemediationRepository:
    """Create a RemediationRepository instance."""
    return RemediationRepository(db_session)


@pytest_asyncio.fixture
async def cooldown_repository(db_session: AsyncSession) -> CooldownRepository:
    """Create a CooldownRepository instance."""
    return CooldownRepository(db_session)


# =============================================================================
# Sample Data Fixtures
# =============================================================================


@pytest.fixture
def sample_alertmanager_payload() -> dict[str, Any]:
    """Sample AlertManager webhook payload."""
    return {
        "receiver": "ai-incident-agent",
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "HighCPUUsage",
                    "severity": "critical",
                    "service": "api-gateway",
                    "namespace": "production",
                    "pod": "api-gateway-abc123",
                    "instance": "10.0.0.1:9090",
                },
                "annotations": {
                    "summary": "High CPU usage detected on api-gateway",
                    "description": "CPU usage is above 90% for more than 5 minutes",
                    "runbook_url": "https://runbooks.example.com/high-cpu",
                },
                "startsAt": "2024-01-15T10:00:00Z",
                "endsAt": "0001-01-01T00:00:00Z",
                "generatorURL": "http://prometheus:9090/graph?...",
                "fingerprint": "abc123def456",
            }
        ],
        "groupLabels": {"alertname": "HighCPUUsage"},
        "commonLabels": {"service": "api-gateway"},
        "commonAnnotations": {},
        "externalURL": "http://alertmanager:9093",
        "version": "4",
        "groupKey": "{}:{alertname=\"HighCPUUsage\"}",
    }


@pytest.fixture
def sample_alert_data() -> dict[str, Any]:
    """Sample individual alert data."""
    return {
        "fingerprint": "test-fingerprint-001",
        "name": "HighMemoryUsage",
        "labels": {
            "alertname": "HighMemoryUsage",
            "severity": "warning",
            "service": "order-service",
            "namespace": "production",
        },
        "annotations": {
            "summary": "Memory usage is high",
            "description": "Memory usage exceeded 85% threshold",
        },
        "starts_at": datetime.now(timezone.utc) - timedelta(minutes=10),
        "severity": "warning",
        "status": "firing",
    }


@pytest.fixture
def sample_logs_data() -> list[dict[str, Any]]:
    """Sample Loki log entries."""
    return [
        {
            "timestamp": "2024-01-15T10:00:00Z",
            "stream": {"namespace": "production", "pod": "api-gateway-abc123"},
            "message": 'level=error msg="Connection timeout" service=api-gateway',
        },
        {
            "timestamp": "2024-01-15T10:01:00Z",
            "stream": {"namespace": "production", "pod": "api-gateway-abc123"},
            "message": 'level=error msg="Database connection failed" service=api-gateway',
        },
        {
            "timestamp": "2024-01-15T10:02:00Z",
            "stream": {"namespace": "production", "pod": "api-gateway-abc123"},
            "message": 'level=warn msg="High memory usage detected" usage=92%',
        },
    ]


@pytest.fixture
def sample_metrics_data() -> dict[str, Any]:
    """Sample Prometheus metrics data."""
    return {
        "cpu_usage": {
            "current": 0.95,
            "history": [0.85, 0.88, 0.90, 0.93, 0.95],
            "average": 0.90,
        },
        "memory_usage": {
            "current": 0.82,
            "history": [0.75, 0.78, 0.80, 0.81, 0.82],
            "average": 0.79,
        },
        "request_rate": {
            "current": 1500,
            "history": [1200, 1300, 1400, 1450, 1500],
            "average": 1370,
        },
        "error_rate": {
            "current": 0.05,
            "history": [0.01, 0.02, 0.03, 0.04, 0.05],
            "average": 0.03,
        },
    }


@pytest_asyncio.fixture
async def sample_incident(
    incident_repository: IncidentRepository,
    db_session: AsyncSession,
) -> Incident:
    """Create a sample incident for testing."""
    incident = await incident_repository.create(
        title="High CPU Usage on api-gateway",
        description="CPU usage exceeded 90% threshold on api-gateway pods",
        priority=IncidentPriority.P2,
        status=IncidentStatus.INVESTIGATING,
        metadata={
            "service": "api-gateway",
            "namespace": "production",
            "cluster": "prod-us-east-1",
        },
    )
    await db_session.commit()
    return incident


@pytest_asyncio.fixture
async def sample_alert(
    alert_repository: AlertRepository,
    sample_incident: Incident,
    db_session: AsyncSession,
) -> Alert:
    """Create a sample alert for testing."""
    alert = await alert_repository.create(
        fingerprint="abc123def456",
        name="HighCPUUsage",
        starts_at=datetime.now(timezone.utc) - timedelta(minutes=15),
        severity=AlertSeverity.CRITICAL,
        status=AlertStatus.FIRING,
        labels={
            "alertname": "HighCPUUsage",
            "severity": "critical",
            "service": "api-gateway",
            "namespace": "production",
        },
        annotations={
            "summary": "High CPU usage detected on api-gateway",
            "description": "CPU usage is above 90% for more than 5 minutes",
            "runbook_url": "https://runbooks.example.com/high-cpu",
        },
        incident_id=sample_incident.id,
    )
    await db_session.commit()
    return alert


@pytest_asyncio.fixture
async def sample_remediation(
    remediation_repository: RemediationRepository,
    sample_incident: Incident,
    db_session: AsyncSession,
) -> RemediationAction:
    """Create a sample remediation action for testing."""
    action = await remediation_repository.create(
        incident_id=sample_incident.id,
        action_type=ActionType.RESTART_POD,
        parameters={
            "namespace": "production",
            "pod_selector": {"app": "api-gateway"},
            "strategy": "rolling",
        },
        status=RemediationStatus.PENDING,
    )
    await db_session.commit()
    return action


@pytest.fixture
def sample_analysis() -> Analysis:
    """Create a sample AI analysis result."""
    return Analysis(
        root_cause="Memory leak in database connection pool causing connection exhaustion",
        confidence=0.85,
        affected_services=["api-gateway", "order-service"],
        related_incidents=["inc-001", "inc-002"],
        suggested_actions=[
            "Restart affected pods to clear connection pool",
            "Scale up deployment to handle load",
            "Apply connection pool limit patch",
        ],
        metadata={
            "analysis_model": "claude-3-opus",
            "tokens_used": 1500,
        },
    )


@pytest.fixture
def sample_remediation_suggestion() -> RemediationSuggestion:
    """Create a sample remediation suggestion."""
    return RemediationSuggestion(
        action_type=AIActionType.RESTART,
        parameters={
            "deployment": "api-gateway",
            "namespace": "production",
            "strategy": "rolling",
        },
        risk_level=RiskLevel.MEDIUM,
        estimated_impact="Brief increase in latency during pod restart (30-60 seconds)",
        rollback_plan="Scale up before restart, then scale back down after verification",
        prerequisites=[
            "Verify at least 2 healthy replicas exist",
            "Check no active deployment in progress",
        ],
        confidence=0.80,
        reasoning="Restarting pods will clear the connection pool and resolve memory leak",
    )


# =============================================================================
# Mock AI Engine Fixtures
# =============================================================================


@pytest.fixture
def mock_ai_engine() -> MagicMock:
    """Create a mock AI engine."""
    engine = AsyncMock()

    engine.analyze_incident = AsyncMock(
        return_value=Analysis(
            root_cause="Test root cause",
            confidence=0.85,
            affected_services=["test-service"],
            suggested_actions=["Restart pods"],
        )
    )

    engine.suggest_remediation = AsyncMock(
        return_value=RemediationSuggestion(
            action_type=AIActionType.RESTART,
            parameters={"deployment": "test"},
            risk_level=RiskLevel.LOW,
            estimated_impact="Minimal",
            rollback_plan="Scale back",
            confidence=0.80,
            reasoning="Test reasoning",
        )
    )

    engine.explain_root_cause = AsyncMock(
        return_value="The root cause is a memory leak causing connection exhaustion."
    )

    engine.health_check = AsyncMock(return_value=True)

    return engine


@pytest.fixture
def mock_claude_client() -> MagicMock:
    """Create a mock Claude API client."""
    client = AsyncMock()
    client.messages.create = AsyncMock(
        return_value=MagicMock(
            content=[
                MagicMock(
                    type="text",
                    text=json.dumps({
                        "root_cause": "Memory leak in connection pool",
                        "confidence": 0.85,
                        "affected_services": ["api-gateway", "database-pool"],
                        "related_incidents": [],
                        "suggested_actions": [
                            "Restart affected pods to clear connection pool",
                            "Scale up deployment to handle load",
                        ],
                        "analysis_reasoning": "High memory usage and connection timeouts suggest memory leak",
                        "additional_context": "Consider implementing connection pool limits",
                    }),
                )
            ],
            model="claude-3-opus-20240229",
            usage=MagicMock(input_tokens=1000, output_tokens=500),
        )
    )
    return client


@pytest.fixture
def mock_openai_client() -> MagicMock:
    """Create a mock OpenAI API client."""
    client = AsyncMock()
    client.chat.completions.create = AsyncMock(
        return_value=MagicMock(
            choices=[
                MagicMock(
                    message=MagicMock(
                        content=json.dumps({
                            "root_cause": "Connection pool exhaustion",
                            "confidence": 0.82,
                            "affected_services": ["api-gateway"],
                            "recommendations": ["Restart deployment", "Scale up"],
                        })
                    )
                )
            ],
            usage=MagicMock(prompt_tokens=800, completion_tokens=400),
        )
    )
    return client


@pytest.fixture
def mock_ollama_client() -> MagicMock:
    """Create a mock Ollama API client."""
    client = AsyncMock()
    client.generate = AsyncMock(
        return_value={
            "response": json.dumps({
                "root_cause": "High memory usage due to memory leak",
                "confidence": 0.75,
                "suggestions": ["Restart pods", "Check for leaks"],
            }),
            "done": True,
        }
    )
    return client


@pytest.fixture
def mock_bedrock_client() -> MagicMock:
    """Create a mock AWS Bedrock client."""
    client = MagicMock()
    client.invoke_model = MagicMock(
        return_value={
            "body": MagicMock(
                read=MagicMock(
                    return_value=json.dumps({
                        "completion": json.dumps({
                            "root_cause": "Database connection timeout",
                            "confidence": 0.80,
                            "actions": ["Increase connection timeout", "Scale database"],
                        })
                    }).encode()
                )
            )
        }
    )
    return client


# =============================================================================
# Mock Integration Fixtures
# =============================================================================


@pytest.fixture
def mock_pagerduty_client() -> AsyncMock:
    """Create a mock PagerDuty client."""
    client = AsyncMock()

    client.create_incident = AsyncMock(
        return_value={
            "id": "pd-incident-123",
            "status": "triggered",
            "urgency": "high",
            "html_url": "https://pagerduty.com/incidents/pd-incident-123",
        }
    )

    client.acknowledge_incident = AsyncMock(
        return_value={"id": "pd-incident-123", "status": "acknowledged"}
    )

    client.resolve_incident = AsyncMock(
        return_value={"id": "pd-incident-123", "status": "resolved"}
    )

    client.add_note = AsyncMock(return_value={"id": "note-123"})

    return client


@pytest.fixture
def mock_opsgenie_client() -> AsyncMock:
    """Create a mock Opsgenie client."""
    client = AsyncMock()

    client.create_alert = AsyncMock(
        return_value={
            "requestId": "og-req-123",
            "result": "Request will be processed",
            "took": 0.1,
        }
    )

    client.close_alert = AsyncMock(
        return_value={"requestId": "og-req-124", "result": "Closed"}
    )

    client.add_note = AsyncMock(
        return_value={"requestId": "og-req-125", "result": "Note added"}
    )

    return client


@pytest.fixture
def mock_jira_client() -> AsyncMock:
    """Create a mock Jira client."""
    client = AsyncMock()

    client.create_issue = AsyncMock(
        return_value={
            "id": "10001",
            "key": "INC-123",
            "self": "https://jira.example.com/rest/api/2/issue/10001",
        }
    )

    client.add_comment = AsyncMock(
        return_value={"id": "10002", "body": "Test comment"}
    )

    client.transition_issue = AsyncMock(return_value=None)

    client.get_issue = AsyncMock(
        return_value={
            "id": "10001",
            "key": "INC-123",
            "fields": {"status": {"name": "Open"}},
        }
    )

    return client


@pytest.fixture
def mock_github_client() -> AsyncMock:
    """Create a mock GitHub client."""
    client = AsyncMock()

    client.create_issue = AsyncMock(
        return_value={
            "id": 123,
            "number": 456,
            "html_url": "https://github.com/org/repo/issues/456",
            "state": "open",
        }
    )

    client.add_comment = AsyncMock(
        return_value={
            "id": 789,
            "body": "Test comment",
            "html_url": "https://github.com/org/repo/issues/456#comment-789",
        }
    )

    client.create_pr = AsyncMock(
        return_value={
            "id": 321,
            "number": 654,
            "html_url": "https://github.com/org/repo/pull/654",
        }
    )

    return client


@pytest.fixture
def mock_datadog_client() -> AsyncMock:
    """Create a mock Datadog client."""
    client = AsyncMock()

    client.query_metrics = AsyncMock(
        return_value={
            "series": [
                {
                    "metric": "system.cpu.user",
                    "pointlist": [[1705320000000, 0.85], [1705320060000, 0.90]],
                }
            ]
        }
    )

    client.create_event = AsyncMock(
        return_value={"status": "ok", "event": {"id": 123456}}
    )

    client.query_logs = AsyncMock(
        return_value={
            "logs": [
                {"content": {"message": "Error occurred"}},
                {"content": {"message": "Connection timeout"}},
            ]
        }
    )

    return client


# =============================================================================
# Mock Slack/ChatOps Fixtures
# =============================================================================


@pytest.fixture
def mock_slack_client() -> AsyncMock:
    """Create a mock Slack client."""
    client = AsyncMock()

    client.post_message = AsyncMock(
        return_value={"ok": True, "ts": "1705320000.000100", "channel": "C123456"}
    )

    client.update_message = AsyncMock(
        return_value={"ok": True, "ts": "1705320000.000100"}
    )

    client.add_reaction = AsyncMock(return_value={"ok": True})

    client.delete_message = AsyncMock(return_value={"ok": True})

    client.conversations_open = AsyncMock(
        return_value={"ok": True, "channel": {"id": "D123456"}}
    )

    return client


@pytest.fixture
def sample_slack_command() -> dict[str, Any]:
    """Sample Slack slash command payload."""
    return {
        "token": "test-token",
        "team_id": "T123456",
        "team_domain": "test-team",
        "channel_id": "C123456",
        "channel_name": "incidents",
        "user_id": "U123456",
        "user_name": "test.user",
        "command": "/incident",
        "text": "status inc-123",
        "response_url": "https://hooks.slack.com/commands/...",
        "trigger_id": "123456.789012.abcdef",
    }


@pytest.fixture
def sample_slack_interaction() -> dict[str, Any]:
    """Sample Slack interactive component payload."""
    return {
        "type": "block_actions",
        "user": {"id": "U123456", "username": "test.user"},
        "channel": {"id": "C123456", "name": "incidents"},
        "team": {"id": "T123456", "domain": "test-team"},
        "message": {"ts": "1705320000.000100"},
        "actions": [
            {
                "action_id": "approve_action_act-123",
                "block_id": "remediation_actions",
                "value": "act-123",
                "type": "button",
            }
        ],
        "response_url": "https://hooks.slack.com/actions/...",
    }


# =============================================================================
# Mock Kubernetes Fixtures
# =============================================================================


@pytest.fixture
def mock_kubernetes_client() -> MagicMock:
    """Create a mock Kubernetes client.

    Note: Using spec=None to avoid Python 3.14 MagicMock spec restrictions.
    """
    # Create simple mock objects without spec to avoid Python 3.14 restrictions
    def make_mock(**kwargs: Any) -> MagicMock:
        """Create a MagicMock without spec."""
        return MagicMock(spec=None, **kwargs)

    client = make_mock()

    # Mock CoreV1Api
    core_api = make_mock()

    # Create mock pod metadata
    pod1_metadata = make_mock()
    pod1_metadata.name = "api-gateway-abc123"
    pod1_metadata.namespace = "production"
    pod1_metadata.labels = {"app": "api-gateway"}
    pod1_metadata.owner_references = [make_mock(kind="ReplicaSet", name="api-gateway-rs123")]

    pod1 = make_mock()
    pod1.metadata = pod1_metadata
    pod1.status = make_mock(phase="Running")

    pod2_metadata = make_mock()
    pod2_metadata.name = "api-gateway-def456"
    pod2_metadata.namespace = "production"
    pod2_metadata.labels = {"app": "api-gateway"}

    pod2 = make_mock()
    pod2.metadata = pod2_metadata
    pod2.status = make_mock(phase="Running")

    pods_list = make_mock()
    pods_list.items = [pod1, pod2]

    core_api.list_namespaced_pod = MagicMock(return_value=pods_list)
    core_api.read_namespaced_pod = AsyncMock(return_value=pod1)
    core_api.delete_namespaced_pod = AsyncMock(return_value=make_mock())

    # Node mock
    node_condition = make_mock()
    node_condition.type = "Ready"
    node_condition.status = "True"

    node = make_mock()
    node.spec = make_mock(unschedulable=False)
    node.status = make_mock(conditions=[node_condition])

    nodes_list = make_mock()
    nodes_list.items = [node]

    core_api.read_node = AsyncMock(return_value=node)
    core_api.list_node = AsyncMock(return_value=nodes_list)
    core_api.patch_node = AsyncMock(return_value=make_mock())

    client.CoreV1Api = MagicMock(return_value=core_api)

    # Mock AppsV1Api
    apps_api = make_mock()

    deployment_condition = make_mock()
    deployment_condition.type = "Progressing"
    deployment_condition.status = "True"

    deployment = make_mock()
    deployment.spec = make_mock(replicas=3)
    deployment.status = make_mock(
        ready_replicas=3,
        available_replicas=3,
        updated_replicas=3,
        observed_generation=1,
        conditions=[deployment_condition],
    )
    deployment.metadata = make_mock(generation=1)

    apps_api.read_namespaced_deployment = AsyncMock(return_value=deployment)
    apps_api.patch_namespaced_deployment = AsyncMock(return_value=make_mock())
    apps_api.patch_namespaced_deployment_scale = AsyncMock(return_value=make_mock())

    replica_set_list = make_mock()
    replica_set_list.items = []
    apps_api.list_namespaced_replica_set = AsyncMock(return_value=replica_set_list)

    client.AppsV1Api = MagicMock(return_value=apps_api)

    return client


# =============================================================================
# Mock HTTP Client Fixtures
# =============================================================================


@pytest.fixture
def mock_http_client() -> AsyncMock:
    """Create a generic mock HTTP client."""
    client = AsyncMock()

    async def mock_get(url: str, **kwargs: Any) -> MagicMock:
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {"status": "ok"}
        return response

    async def mock_post(url: str, **kwargs: Any) -> MagicMock:
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {"status": "ok"}
        return response

    client.get = mock_get
    client.post = mock_post

    return client


@pytest.fixture
def mock_aiohttp_session() -> MagicMock:
    """Create a mock aiohttp ClientSession."""
    session = MagicMock()

    response = MagicMock()
    response.status = 200
    response.json = AsyncMock(return_value={"ok": True})
    response.text = AsyncMock(return_value="ok")

    context_manager = MagicMock()
    context_manager.__aenter__ = AsyncMock(return_value=response)
    context_manager.__aexit__ = AsyncMock(return_value=None)

    session.post = MagicMock(return_value=context_manager)
    session.get = MagicMock(return_value=context_manager)
    session.request = MagicMock(return_value=context_manager)

    return session


# =============================================================================
# Settings and Configuration Fixtures
# =============================================================================


@pytest.fixture
def mock_settings() -> MagicMock:
    """Create mock application settings."""
    settings = MagicMock()
    settings.database_url = "sqlite+aiosqlite:///:memory:"
    settings.prometheus_url = "http://localhost:9090"
    settings.loki_url = "http://localhost:3100"
    settings.slack_webhook_url = "https://hooks.slack.com/test"
    settings.slack_bot_token = "xoxb-test-token"
    settings.claude_api_key = "test-claude-api-key"
    settings.openai_api_key = "test-openai-api-key"
    settings.pagerduty_routing_key = "test-pd-routing-key"
    settings.opsgenie_api_key = "test-og-api-key"
    settings.jira_url = "https://jira.example.com"
    settings.jira_api_token = "test-jira-token"
    settings.github_token = "test-github-token"
    settings.datadog_api_key = "test-dd-api-key"
    settings.cooldown_minutes = 5
    settings.auto_remediate = False
    settings.max_concurrent_remediations = 3
    settings.alert_dedup_window_seconds = 60
    settings.incident_correlation_window_seconds = 900
    settings.ai_engine = "mock"
    settings.oidc_issuer = "https://auth.example.com"
    settings.oidc_audience = "ai-incident-agent"
    return settings


@pytest.fixture
def test_config() -> dict[str, Any]:
    """Return test configuration dictionary."""
    return {
        "database_url": "sqlite+aiosqlite:///:memory:",
        "prometheus_url": "http://localhost:9090",
        "loki_url": "http://localhost:3100",
        "slack_webhook_url": "https://hooks.slack.com/test",
        "claude_api_key": "test-api-key",
        "cooldown_minutes": 5,
        "auto_remediate": False,
        "max_concurrent_remediations": 3,
    }


# =============================================================================
# Time Utility Fixtures
# =============================================================================


@pytest.fixture
def now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


@pytest.fixture
def one_hour_ago(now: datetime) -> datetime:
    """Return datetime one hour ago."""
    return now - timedelta(hours=1)


@pytest.fixture
def one_day_ago(now: datetime) -> datetime:
    """Return datetime one day ago."""
    return now - timedelta(days=1)


@pytest.fixture
def one_week_ago(now: datetime) -> datetime:
    """Return datetime one week ago."""
    return now - timedelta(weeks=1)


# =============================================================================
# Auth/RBAC Fixtures
# =============================================================================


@pytest.fixture
def sample_jwt_token() -> str:
    """Sample JWT token for testing."""
    return "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyMTIzIiwibmFtZSI6IlRlc3QgVXNlciIsInJvbGVzIjpbImluY2lkZW50LXJlc3BvbmRlciJdLCJpYXQiOjE3MDUzMjAwMDAsImV4cCI6MTcwNTMyMzYwMH0.signature"


@pytest.fixture
def sample_user_claims() -> dict[str, Any]:
    """Sample user claims from JWT token."""
    return {
        "sub": "user123",
        "name": "Test User",
        "email": "test@example.com",
        "roles": ["incident-responder"],
        "groups": ["sre-team", "oncall"],
        "iat": 1705320000,
        "exp": 1705323600,
    }


@pytest.fixture
def admin_user_claims() -> dict[str, Any]:
    """Admin user claims for testing."""
    return {
        "sub": "admin123",
        "name": "Admin User",
        "email": "admin@example.com",
        "roles": ["admin", "incident-responder"],
        "groups": ["sre-team", "admins"],
        "iat": 1705320000,
        "exp": 1705323600,
    }


# =============================================================================
# Multi-Cluster Fixtures
# =============================================================================


@pytest.fixture
def sample_cluster_registry() -> dict[str, Any]:
    """Sample multi-cluster registry."""
    return {
        "clusters": [
            {
                "name": "prod-us-east-1",
                "api_server": "https://k8s.us-east-1.example.com",
                "region": "us-east-1",
                "environment": "production",
                "priority": 1,
            },
            {
                "name": "prod-us-west-2",
                "api_server": "https://k8s.us-west-2.example.com",
                "region": "us-west-2",
                "environment": "production",
                "priority": 2,
            },
            {
                "name": "staging-us-east-1",
                "api_server": "https://k8s.staging.example.com",
                "region": "us-east-1",
                "environment": "staging",
                "priority": 3,
            },
        ]
    }


# =============================================================================
# Privacy/Anonymization Fixtures
# =============================================================================


@pytest.fixture
def sample_sensitive_data() -> dict[str, Any]:
    """Sample data containing sensitive information."""
    return {
        "user_id": "user123",
        "email": "john.doe@example.com",
        "ip_address": "192.168.1.100",
        "credit_card": "4111-1111-1111-1111",
        "ssn": "123-45-6789",
        "api_key": "sk-abc123xyz789",
        "password": "super_secret_password",
        "trace_id": "abc123",
        "pod_name": "api-gateway-user123-abc",
    }


@pytest.fixture
def anonymization_patterns() -> dict[str, str]:
    """Patterns for anonymization testing."""
    return {
        "email": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
        "ip_address": r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}",
        "credit_card": r"\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}",
        "ssn": r"\d{3}[-\s]?\d{2}[-\s]?\d{4}",
        "api_key": r"sk-[a-zA-Z0-9]+",
    }


# =============================================================================
# Runbook Fixtures
# =============================================================================


@pytest.fixture
def sample_runbook() -> dict[str, Any]:
    """Sample runbook definition."""
    return {
        "id": "rb-high-cpu-001",
        "name": "High CPU Usage Remediation",
        "description": "Steps to remediate high CPU usage on services",
        "version": "1.0.0",
        "alert_patterns": ["HighCPU*", "CPUThrottling*"],
        "steps": [
            {
                "id": "step-1",
                "name": "Check current CPU usage",
                "type": "diagnostic",
                "command": "kubectl top pods -n {namespace}",
                "timeout_seconds": 30,
            },
            {
                "id": "step-2",
                "name": "Scale up deployment",
                "type": "remediation",
                "action": "scale_deployment",
                "parameters": {"replicas": "+2"},
                "requires_approval": False,
            },
            {
                "id": "step-3",
                "name": "Verify improvement",
                "type": "verification",
                "metric": "cpu_usage",
                "threshold": 0.80,
                "wait_seconds": 60,
            },
        ],
        "rollback": {
            "steps": [
                {
                    "action": "scale_deployment",
                    "parameters": {"replicas": "original"},
                }
            ]
        },
        "metadata": {
            "author": "sre-team",
            "last_updated": "2024-01-15",
            "success_rate": 0.95,
        },
    }


# =============================================================================
# Learning System Fixtures
# =============================================================================


@pytest.fixture
def sample_feedback() -> dict[str, Any]:
    """Sample feedback for learning system."""
    return {
        "incident_id": "inc-123",
        "action_id": "act-456",
        "feedback_type": "remediation_result",
        "outcome": "success",
        "user_rating": 5,
        "comments": "Remediation was effective and quick",
        "time_to_resolution_seconds": 180,
        "metadata": {
            "submitted_by": "user123",
            "submitted_at": "2024-01-15T12:00:00Z",
        },
    }


@pytest.fixture
def sample_pattern_data() -> list[dict[str, Any]]:
    """Sample historical data for pattern extraction."""
    return [
        {
            "incident_id": "inc-001",
            "alert_name": "HighCPU",
            "service": "api-gateway",
            "root_cause": "Memory leak",
            "remediation": "restart_pod",
            "success": True,
            "resolution_time_seconds": 120,
        },
        {
            "incident_id": "inc-002",
            "alert_name": "HighCPU",
            "service": "api-gateway",
            "root_cause": "Memory leak",
            "remediation": "restart_pod",
            "success": True,
            "resolution_time_seconds": 90,
        },
        {
            "incident_id": "inc-003",
            "alert_name": "HighMemory",
            "service": "order-service",
            "root_cause": "Connection pool exhaustion",
            "remediation": "scale_deployment",
            "success": True,
            "resolution_time_seconds": 300,
        },
    ]


# =============================================================================
# Patching Utilities
# =============================================================================


@pytest.fixture
def patch_kubernetes():
    """Context manager for patching Kubernetes client."""
    with patch("kubernetes.client") as mock:
        yield mock


@pytest.fixture
def patch_httpx():
    """Context manager for patching httpx."""
    with patch("httpx.AsyncClient") as mock:
        yield mock


@pytest.fixture
def patch_aiohttp():
    """Context manager for patching aiohttp."""
    with patch("aiohttp.ClientSession") as mock:
        yield mock
