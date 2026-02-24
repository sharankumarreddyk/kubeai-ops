"""Pytest fixtures and configuration for API Gateway tests."""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import jwt
import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from app.config import Settings, get_settings
from app.main import app, create_app
from app.middleware.rate_limiter import RateLimiter, TokenBucket
from app.schemas import UserInfo


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create an event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def test_settings() -> Settings:
    """Create test settings."""
    return Settings(
        environment="test",
        debug=True,
        jwt_secret_key="test-secret-key-for-testing-only",
        jwt_algorithm="HS256",
        jwt_token_expire_minutes=30,
        rate_limit_enabled=False,
        circuit_breaker_enabled=False,
        telemetry_enabled=False,
        order_service_url="http://test-order-service:8001",
        notification_service_url="http://test-notification-service:8002",
    )


@pytest.fixture
def override_settings(test_settings: Settings):
    """Override application settings for testing."""

    def _get_test_settings() -> Settings:
        return test_settings

    app.dependency_overrides[get_settings] = _get_test_settings
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client(override_settings) -> TestClient:
    """Create a synchronous test client."""
    return TestClient(app)


@pytest_asyncio.fixture
async def async_client(override_settings) -> AsyncGenerator[AsyncClient, None]:
    """Create an async test client."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
def test_user() -> UserInfo:
    """Create a test user."""
    return UserInfo(
        user_id="test-user-123",
        username="testuser",
        email="test@example.com",
        roles=["user"],
        permissions=["orders:read", "orders:write", "notifications:read", "notifications:write"],
    )


@pytest.fixture
def admin_user() -> UserInfo:
    """Create an admin test user."""
    return UserInfo(
        user_id="admin-user-456",
        username="adminuser",
        email="admin@example.com",
        roles=["admin", "user"],
        permissions=[
            "orders:read",
            "orders:write",
            "orders:delete",
            "notifications:read",
            "notifications:write",
            "notifications:delete",
        ],
    )


@pytest.fixture
def create_token(test_settings: Settings):
    """Factory fixture to create JWT tokens."""

    def _create_token(
        user: UserInfo,
        expires_delta: timedelta | None = None,
        expired: bool = False,
    ) -> str:
        now = datetime.now(timezone.utc)

        if expired:
            exp = now - timedelta(hours=1)
        elif expires_delta:
            exp = now + expires_delta
        else:
            exp = now + timedelta(minutes=test_settings.jwt_token_expire_minutes)

        payload = {
            "sub": user.user_id,
            "username": user.username,
            "email": user.email,
            "roles": user.roles,
            "permissions": user.permissions,
            "exp": exp,
            "iat": now,
            "jti": str(uuid4()),
        }

        return jwt.encode(
            payload,
            test_settings.jwt_secret_key,
            algorithm=test_settings.jwt_algorithm,
        )

    return _create_token


@pytest.fixture
def auth_headers(test_user: UserInfo, create_token) -> dict[str, str]:
    """Create authorization headers for a regular user."""
    token = create_token(test_user)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_auth_headers(admin_user: UserInfo, create_token) -> dict[str, str]:
    """Create authorization headers for an admin user."""
    token = create_token(admin_user)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def expired_auth_headers(test_user: UserInfo, create_token) -> dict[str, str]:
    """Create authorization headers with an expired token."""
    token = create_token(test_user, expired=True)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def mock_httpx_client():
    """Create a mock httpx client for testing proxy calls."""
    with patch("httpx.AsyncClient") as mock:
        mock_client = AsyncMock()
        mock.__aenter__.return_value = mock_client
        mock.__aexit__.return_value = None
        yield mock_client


@pytest.fixture
def sample_order_data() -> dict:
    """Create sample order data for testing."""
    return {
        "customer_id": "customer-123",
        "shipping_address": "123 Test Street, Test City, TC 12345",
        "notes": "Please handle with care",
        "items": [
            {
                "product_id": "product-001",
                "product_name": "Test Product",
                "quantity": 2,
                "unit_price": 29.99,
            },
            {
                "product_id": "product-002",
                "product_name": "Another Product",
                "quantity": 1,
                "unit_price": 49.99,
            },
        ],
    }


@pytest.fixture
def sample_order_response(sample_order_data: dict) -> dict:
    """Create sample order response data."""
    return {
        "id": str(uuid4()),
        "order_number": "ORD-2024-001",
        "customer_id": sample_order_data["customer_id"],
        "shipping_address": sample_order_data["shipping_address"],
        "notes": sample_order_data["notes"],
        "status": "pending",
        "items": [
            {**item, "total_price": item["quantity"] * item["unit_price"]}
            for item in sample_order_data["items"]
        ],
        "subtotal": 109.97,
        "tax": 9.90,
        "total": 119.87,
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": None,
    }


@pytest.fixture
def sample_notification_data() -> dict:
    """Create sample notification data for testing."""
    return {
        "recipient": "user@example.com",
        "subject": "Test Notification",
        "message": "This is a test notification message.",
        "notification_type": "email",
        "metadata": {"order_id": "order-123"},
    }


@pytest.fixture
def sample_notification_response(sample_notification_data: dict) -> dict:
    """Create sample notification response data."""
    return {
        "id": str(uuid4()),
        "recipient": sample_notification_data["recipient"],
        "subject": sample_notification_data["subject"],
        "message": sample_notification_data["message"],
        "notification_type": sample_notification_data["notification_type"],
        "status": "pending",
        "metadata": sample_notification_data["metadata"],
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": None,
        "sent_at": None,
        "delivered_at": None,
        "error_message": None,
    }


@pytest_asyncio.fixture
async def rate_limiter() -> AsyncGenerator[RateLimiter, None]:
    """Create a rate limiter for testing."""
    limiter = RateLimiter(
        requests_per_minute=60,
        requests_per_second=10,
        global_requests_per_minute=1000,
    )
    await limiter.init()
    yield limiter
    await limiter.close()


@pytest.fixture
def token_bucket() -> TokenBucket:
    """Create a token bucket for testing."""
    return TokenBucket(capacity=10, refill_rate=1.0)
