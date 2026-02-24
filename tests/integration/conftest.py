"""
Pytest Configuration and Fixtures for Integration Tests

This module provides shared fixtures and configuration for all integration tests.
"""

import os
import asyncio
from typing import AsyncGenerator, Generator
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import sessionmaker


# =============================================================================
# Configuration
# =============================================================================

# Service URLs
API_GATEWAY_URL = os.getenv("API_GATEWAY_URL", "http://localhost:8000")
ORDER_SERVICE_URL = os.getenv("ORDER_SERVICE_URL", "http://localhost:8001")
NOTIFICATION_SERVICE_URL = os.getenv("NOTIFICATION_SERVICE_URL", "http://localhost:8002")
AI_AGENT_URL = os.getenv("AI_AGENT_URL", "http://localhost:8003")

# Authentication
TEST_API_KEY = os.getenv("TEST_API_KEY", "test-api-key")
TEST_AUTH_TOKEN = os.getenv("TEST_AUTH_TOKEN", "test-auth-token")

# Database
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/testdb")

# Feature flags
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"


# =============================================================================
# Pytest Configuration
# =============================================================================

def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line("markers", "slow: marks tests as slow (deselect with '-m \"not slow\"')")
    config.addinivalue_line("markers", "smoke: marks tests as smoke tests")
    config.addinivalue_line("markers", "requires_db: marks tests that require database")
    config.addinivalue_line("markers", "requires_queue: marks tests that require message queue")
    config.addinivalue_line("markers", "requires_ai: marks tests that require AI service")


def pytest_collection_modifyitems(config, items):
    """Skip tests based on environment."""
    skip_db = pytest.mark.skip(reason="Database not available")
    skip_queue = pytest.mark.skip(reason="Message queue not available")

    for item in items:
        if "requires_db" in item.keywords:
            if not os.getenv("DATABASE_URL"):
                item.add_marker(skip_db)
        if "requires_queue" in item.keywords:
            if not os.getenv("RABBITMQ_URL"):
                item.add_marker(skip_queue)


# =============================================================================
# Event Loop Fixture
# =============================================================================

@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


# =============================================================================
# HTTP Client Fixtures
# =============================================================================

@pytest_asyncio.fixture
async def api_client() -> AsyncGenerator[AsyncClient, None]:
    """Create an async HTTP client for API Gateway."""
    async with AsyncClient(
        base_url=API_GATEWAY_URL,
        headers={
            "Authorization": f"Bearer {TEST_AUTH_TOKEN}",
            "X-API-Key": TEST_API_KEY,
            "Content-Type": "application/json",
        },
        timeout=30.0,
    ) as client:
        yield client


@pytest_asyncio.fixture
async def order_service_client() -> AsyncGenerator[AsyncClient, None]:
    """Create an async HTTP client for Order Service."""
    async with AsyncClient(
        base_url=ORDER_SERVICE_URL,
        headers={
            "Authorization": f"Bearer {TEST_AUTH_TOKEN}",
            "Content-Type": "application/json",
        },
        timeout=30.0,
    ) as client:
        yield client


@pytest_asyncio.fixture
async def notification_client() -> AsyncGenerator[AsyncClient, None]:
    """Create an async HTTP client for Notification Service."""
    async with AsyncClient(
        base_url=NOTIFICATION_SERVICE_URL,
        headers={
            "Authorization": f"Bearer {TEST_AUTH_TOKEN}",
            "Content-Type": "application/json",
        },
        timeout=30.0,
    ) as client:
        yield client


@pytest_asyncio.fixture
async def ai_agent_client() -> AsyncGenerator[AsyncClient, None]:
    """Create an async HTTP client for AI Agent Service."""
    async with AsyncClient(
        base_url=AI_AGENT_URL,
        headers={
            "Authorization": f"Bearer {TEST_AUTH_TOKEN}",
            "Content-Type": "application/json",
        },
        timeout=60.0,  # Longer timeout for AI operations
    ) as client:
        yield client


@pytest_asyncio.fixture
async def unauthenticated_client() -> AsyncGenerator[AsyncClient, None]:
    """Create an unauthenticated HTTP client."""
    async with AsyncClient(
        base_url=API_GATEWAY_URL,
        headers={"Content-Type": "application/json"},
        timeout=30.0,
    ) as client:
        yield client


# =============================================================================
# Database Fixtures
# =============================================================================

@pytest_asyncio.fixture
async def db_engine():
    """Create async database engine."""
    engine = create_async_engine(
        DATABASE_URL,
        echo=False,
        pool_size=5,
        max_overflow=10,
    )
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create async database session."""
    async_session = async_sessionmaker(
        db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with async_session() as session:
        yield session
        await session.rollback()


# =============================================================================
# Mock Fixtures
# =============================================================================

@pytest.fixture
def mock_ai_client():
    """Create a mocked AI/LLM client."""
    mock = AsyncMock()

    # Mock analyze method
    mock.analyze.return_value = {
        "severity": "high",
        "root_cause": "Database connection pool exhausted",
        "recommended_actions": [
            "Scale database connections",
            "Restart affected pods",
            "Check for connection leaks",
        ],
        "confidence": 0.85,
    }

    # Mock generate_remediation method
    mock.generate_remediation.return_value = {
        "steps": [
            {"action": "scale_deployment", "params": {"replicas": 3}},
            {"action": "restart_pod", "params": {"name": "order-service-abc123"}},
        ],
        "estimated_time": 120,
        "risk_level": "medium",
    }

    return mock


@pytest.fixture
def mock_notification_sender():
    """Create a mocked notification sender."""
    mock = AsyncMock()
    mock.send_email.return_value = {"status": "sent", "message_id": "msg-123"}
    mock.send_sms.return_value = {"status": "sent", "message_id": "sms-456"}
    mock.send_push.return_value = {"status": "sent", "message_id": "push-789"}
    return mock


@pytest.fixture
def mock_message_queue():
    """Create a mocked message queue client."""
    mock = MagicMock()
    mock.publish = AsyncMock(return_value=True)
    mock.consume = AsyncMock(return_value=[])
    return mock


# =============================================================================
# Test Data Fixtures
# =============================================================================

@pytest.fixture
def test_user():
    """Create test user credentials."""
    return {
        "id": "test-user-001",
        "email": "test@example.com",
        "name": "Test User",
        "role": "admin",
        "api_key": TEST_API_KEY,
        "token": TEST_AUTH_TOKEN,
    }


@pytest.fixture
def test_order_data():
    """Create test order data."""
    return {
        "customer_id": "customer-test-001",
        "items": [
            {
                "product_id": "product-001",
                "product_name": "Test Product",
                "quantity": 2,
                "unit_price": 29.99,
            }
        ],
        "shipping_address": {
            "street": "123 Test Street",
            "city": "Test City",
            "state": "TS",
            "zip": "12345",
            "country": "US",
        },
        "payment_method": "credit_card",
        "metadata": {
            "source": "integration_test",
            "test_run_id": datetime.utcnow().isoformat(),
        },
    }


@pytest_asyncio.fixture
async def test_order(api_client: AsyncClient, test_order_data: dict):
    """Create a test order and clean up after test."""
    response = await api_client.post("/api/v1/orders", json=test_order_data)

    if response.status_code in (200, 201):
        order = response.json()
        order_id = order.get("id") or order.get("order_id")
        yield order

        # Cleanup: Try to delete the order
        if order_id:
            await api_client.delete(f"/api/v1/orders/{order_id}")
    else:
        # If creation failed, yield None and let test handle it
        yield None


@pytest.fixture
def test_alert_payload():
    """Create test alert payload (Prometheus/Alertmanager format)."""
    return {
        "version": "4",
        "groupKey": "test-group-key",
        "status": "firing",
        "receiver": "ai-agent",
        "groupLabels": {
            "alertname": "HighErrorRate",
            "service": "order-service",
        },
        "commonLabels": {
            "alertname": "HighErrorRate",
            "service": "order-service",
            "severity": "critical",
            "namespace": "production",
        },
        "commonAnnotations": {
            "summary": "High error rate detected in order-service",
            "description": "Error rate is above 5% for the last 5 minutes",
        },
        "externalURL": "http://alertmanager:9093",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "HighErrorRate",
                    "service": "order-service",
                    "severity": "critical",
                    "pod": "order-service-abc123",
                },
                "annotations": {
                    "summary": "High error rate in order-service",
                    "description": "Error rate: 7.5%",
                },
                "startsAt": datetime.utcnow().isoformat() + "Z",
                "endsAt": "0001-01-01T00:00:00Z",
                "generatorURL": "http://prometheus:9090/graph",
                "fingerprint": "abc123def456",
            }
        ],
    }


@pytest.fixture
def test_notification_data():
    """Create test notification data."""
    return {
        "channel": "email",
        "recipient": {
            "email": "test@example.com",
            "name": "Test User",
        },
        "template": "order_confirmation",
        "subject": "Test Notification",
        "body": "This is a test notification.",
        "variables": {
            "order_id": "ORD-TEST-001",
            "customer_name": "Test User",
        },
        "priority": "normal",
        "metadata": {
            "source": "integration_test",
        },
    }


# =============================================================================
# Utility Fixtures
# =============================================================================

@pytest.fixture
def assert_response():
    """Utility for common response assertions."""
    def _assert_response(response, expected_status=200, expected_keys=None):
        assert response.status_code == expected_status, (
            f"Expected status {expected_status}, got {response.status_code}: {response.text}"
        )

        if expected_keys:
            data = response.json()
            for key in expected_keys:
                assert key in data, f"Expected key '{key}' not found in response"

        return response.json() if response.status_code == expected_status else None

    return _assert_response


@pytest_asyncio.fixture
async def wait_for_condition():
    """Utility for waiting for async conditions."""
    async def _wait(condition_fn, timeout=30, interval=1):
        import time
        start = time.time()
        while time.time() - start < timeout:
            if await condition_fn():
                return True
            await asyncio.sleep(interval)
        return False

    return _wait


# =============================================================================
# Cleanup Fixtures
# =============================================================================

@pytest_asyncio.fixture(autouse=True)
async def cleanup_test_data(api_client: AsyncClient):
    """Automatically clean up test data after each test."""
    created_resources = []

    # Store reference to track created resources
    yield created_resources

    # Cleanup created resources
    for resource_type, resource_id in created_resources:
        try:
            if resource_type == "order":
                await api_client.delete(f"/api/v1/orders/{resource_id}")
            elif resource_type == "notification":
                await api_client.delete(f"/api/v1/notifications/{resource_id}")
            elif resource_type == "incident":
                await api_client.delete(f"/api/v1/incidents/{resource_id}")
        except Exception:
            pass  # Ignore cleanup errors
