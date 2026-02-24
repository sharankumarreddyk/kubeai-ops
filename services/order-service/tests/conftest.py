"""Pytest fixtures for Order Service tests."""

import asyncio
from decimal import Decimal
from typing import AsyncGenerator, Generator
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import StaticPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base, get_db
from app.main import app
from app.models import Order, OrderItem
from app.models.order import OrderStatus

# Use SQLite for testing (in-memory)
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="function")
async def async_engine():
    """Create async test engine."""
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        poolclass=StaticPool,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def async_session(async_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create async test session."""
    async_session_factory = async_sessionmaker(
        async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with async_session_factory() as session:
        yield session


@pytest_asyncio.fixture(scope="function")
async def async_client(async_engine) -> AsyncGenerator[AsyncClient, None]:
    """Create async test client with database override."""
    async_session_factory = async_sessionmaker(
        async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with async_session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client

    app.dependency_overrides.clear()


@pytest.fixture
def sync_client() -> Generator:
    """Create synchronous test client."""
    with TestClient(app) as client:
        yield client


@pytest.fixture
def sample_customer_id():
    """Generate sample customer ID."""
    return uuid4()


@pytest.fixture
def sample_product_id():
    """Generate sample product ID."""
    return uuid4()


@pytest.fixture
def sample_address():
    """Sample address data."""
    return {
        "street": "123 Test Street",
        "city": "Test City",
        "state": "TS",
        "postal_code": "12345",
        "country": "US",
        "phone": "+1-555-123-4567",
    }


@pytest.fixture
def sample_order_item(sample_product_id):
    """Sample order item data."""
    return {
        "product_id": str(sample_product_id),
        "product_name": "Test Product",
        "sku": "TEST-SKU-001",
        "quantity": 2,
        "unit_price": "29.99",
    }


@pytest.fixture
def sample_order_create(sample_customer_id, sample_address, sample_order_item):
    """Sample order creation data."""
    return {
        "customer_id": str(sample_customer_id),
        "items": [sample_order_item],
        "shipping_address": sample_address,
        "currency": "USD",
        "notes": "Test order",
    }


@pytest_asyncio.fixture
async def created_order(async_session: AsyncSession, sample_customer_id, sample_product_id):
    """Create a sample order in the database."""
    order = Order(
        id=uuid4(),
        customer_id=sample_customer_id,
        status=OrderStatus.PENDING,
        total_amount=Decimal("59.98"),
        currency="USD",
        shipping_address={
            "street": "123 Test St",
            "city": "Test City",
            "state": "TS",
            "postal_code": "12345",
            "country": "US",
        },
        billing_address={
            "street": "123 Test St",
            "city": "Test City",
            "state": "TS",
            "postal_code": "12345",
            "country": "US",
        },
        notes="Test order",
    )
    async_session.add(order)
    await async_session.flush()

    item = OrderItem(
        id=uuid4(),
        order_id=order.id,
        product_id=sample_product_id,
        product_name="Test Product",
        sku="TEST-001",
        quantity=2,
        unit_price=Decimal("29.99"),
        subtotal=Decimal("59.98"),
    )
    async_session.add(item)
    await async_session.commit()
    await async_session.refresh(order)

    return order
