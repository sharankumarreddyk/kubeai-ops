"""Pytest configuration and fixtures."""

import asyncio
from collections.abc import AsyncGenerator
from typing import Generator
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.services.email_provider import MockEmailProvider
from app.services.sms_provider import MockSMSProvider
from app.services.webhook_provider import WebhookProvider
from app.services.notification_service import NotificationService


# Use in-memory SQLite for testing
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="function")
async def test_engine():
    """Create test database engine."""
    engine = create_async_engine(
        TEST_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def test_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create test database session."""
    async_session_maker = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with async_session_maker() as session:
        yield session


@pytest_asyncio.fixture(scope="function")
async def test_db(test_session: AsyncSession) -> AsyncGenerator[AsyncSession, None]:
    """Fixture to provide test database session with override."""
    async def override_get_db():
        yield test_session

    app.dependency_overrides[get_db] = override_get_db

    yield test_session

    app.dependency_overrides.clear()


@pytest.fixture
def mock_email_provider() -> MockEmailProvider:
    """Create mock email provider."""
    return MockEmailProvider()


@pytest.fixture
def mock_sms_provider() -> MockSMSProvider:
    """Create mock SMS provider."""
    return MockSMSProvider()


@pytest.fixture
def webhook_provider() -> WebhookProvider:
    """Create webhook provider."""
    return WebhookProvider(
        timeout=5,
        secret_key="test-secret",
        max_retries=2,
        retry_base_delay=0.1,
    )


@pytest_asyncio.fixture
async def notification_service(
    test_session: AsyncSession,
    mock_email_provider: MockEmailProvider,
    mock_sms_provider: MockSMSProvider,
    webhook_provider: WebhookProvider,
) -> NotificationService:
    """Create notification service with mock providers."""
    return NotificationService(
        db=test_session,
        email_provider=mock_email_provider,
        sms_provider=mock_sms_provider,
        webhook_provider=webhook_provider,
    )


@pytest.fixture
def test_client(test_db) -> TestClient:
    """Create test client."""
    return TestClient(app)


@pytest_asyncio.fixture
async def async_client(test_db) -> AsyncGenerator[AsyncClient, None]:
    """Create async test client."""
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client


@pytest.fixture
def sample_email_notification() -> dict:
    """Sample email notification data."""
    return {
        "type": "email",
        "recipient": "test@example.com",
        "subject": "Test Email",
        "content": "This is a test email notification.",
        "metadata": {"priority": "high"},
    }


@pytest.fixture
def sample_sms_notification() -> dict:
    """Sample SMS notification data."""
    return {
        "type": "sms",
        "recipient": "+1234567890",
        "content": "This is a test SMS notification.",
        "metadata": {},
    }


@pytest.fixture
def sample_webhook_notification() -> dict:
    """Sample webhook notification data."""
    return {
        "type": "webhook",
        "recipient": "https://example.com/webhook",
        "content": '{"event": "test", "data": {"key": "value"}}',
        "metadata": {"include_signature": True},
    }


@pytest.fixture
def sample_order_event() -> dict:
    """Sample order event data."""
    return {
        "event_id": f"evt-{uuid4()}",
        "event_type": "order_created",
        "timestamp": "2024-01-15T10:00:00Z",
        "order_id": str(uuid4()),
        "customer_email": "customer@example.com",
        "customer_phone": "+1234567890",
        "order_data": {
            "total": "99.99",
            "items": [{"name": "Product A", "qty": 2}],
        },
        "metadata": {},
    }
