"""Tests for order API endpoints."""

import pytest
from httpx import AsyncClient
from uuid import uuid4

pytestmark = pytest.mark.asyncio


class TestHealthEndpoints:
    """Tests for health check endpoints."""

    async def test_health_check(self, async_client: AsyncClient):
        """Test basic health check endpoint."""
        response = await async_client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "timestamp" in data

    async def test_liveness_check(self, async_client: AsyncClient):
        """Test liveness check endpoint."""
        response = await async_client.get("/health/live")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "alive"


class TestOrderCRUD:
    """Tests for order CRUD operations."""

    async def test_create_order(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test creating a new order."""
        response = await async_client.post(
            "/api/v1/orders",
            json=sample_order_create,
        )
        assert response.status_code == 201
        data = response.json()

        assert data["customer_id"] == sample_order_create["customer_id"]
        assert data["status"] == "pending"
        assert data["currency"] == "USD"
        assert len(data["items"]) == 1
        assert data["total_amount"] == "59.98"

    async def test_create_order_no_items(
        self,
        async_client: AsyncClient,
        sample_customer_id,
        sample_address,
    ):
        """Test creating order without items fails."""
        response = await async_client.post(
            "/api/v1/orders",
            json={
                "customer_id": str(sample_customer_id),
                "items": [],
                "shipping_address": sample_address,
            },
        )
        assert response.status_code == 422  # Validation error

    async def test_get_order(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test getting an order by ID."""
        # Create order first
        create_response = await async_client.post(
            "/api/v1/orders",
            json=sample_order_create,
        )
        order_id = create_response.json()["id"]

        # Get the order
        response = await async_client.get(f"/api/v1/orders/{order_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == order_id

    async def test_get_order_not_found(self, async_client: AsyncClient):
        """Test getting non-existent order returns 404."""
        fake_id = uuid4()
        response = await async_client.get(f"/api/v1/orders/{fake_id}")
        assert response.status_code == 404

    async def test_list_orders(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test listing orders with pagination."""
        # Create a few orders
        for _ in range(3):
            await async_client.post("/api/v1/orders", json=sample_order_create)

        # List orders
        response = await async_client.get("/api/v1/orders")
        assert response.status_code == 200
        data = response.json()

        assert "items" in data
        assert "total" in data
        assert "page" in data
        assert data["page"] == 1
        assert len(data["items"]) >= 3

    async def test_list_orders_filter_by_status(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test filtering orders by status."""
        # Create order
        await async_client.post("/api/v1/orders", json=sample_order_create)

        # Filter by status
        response = await async_client.get("/api/v1/orders?status=pending")
        assert response.status_code == 200
        data = response.json()

        for order in data["items"]:
            assert order["status"] == "pending"

    async def test_update_order_status(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test updating order status."""
        # Create order
        create_response = await async_client.post(
            "/api/v1/orders",
            json=sample_order_create,
        )
        order_id = create_response.json()["id"]

        # Update status
        response = await async_client.put(
            f"/api/v1/orders/{order_id}",
            json={"status": "confirmed"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "confirmed"

    async def test_update_order_invalid_status_transition(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test invalid status transition returns error."""
        # Create order
        create_response = await async_client.post(
            "/api/v1/orders",
            json=sample_order_create,
        )
        order_id = create_response.json()["id"]

        # Try invalid transition (pending -> delivered)
        response = await async_client.put(
            f"/api/v1/orders/{order_id}",
            json={"status": "delivered"},
        )
        assert response.status_code == 400

    async def test_cancel_order(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test cancelling an order."""
        # Create order
        create_response = await async_client.post(
            "/api/v1/orders",
            json=sample_order_create,
        )
        order_id = create_response.json()["id"]

        # Cancel order
        response = await async_client.post(
            f"/api/v1/orders/{order_id}/cancel?reason=Customer%20request",
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "cancelled"

    async def test_delete_order(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test deleting an order."""
        # Create order
        create_response = await async_client.post(
            "/api/v1/orders",
            json=sample_order_create,
        )
        order_id = create_response.json()["id"]

        # Delete order
        response = await async_client.delete(f"/api/v1/orders/{order_id}")
        assert response.status_code == 204

        # Verify deleted
        get_response = await async_client.get(f"/api/v1/orders/{order_id}")
        assert get_response.status_code == 404

    async def test_get_customer_orders(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test getting orders for a specific customer."""
        customer_id = sample_order_create["customer_id"]

        # Create orders for customer
        await async_client.post("/api/v1/orders", json=sample_order_create)
        await async_client.post("/api/v1/orders", json=sample_order_create)

        # Get customer orders
        response = await async_client.get(f"/api/v1/orders/customer/{customer_id}")
        assert response.status_code == 200
        data = response.json()

        assert len(data["items"]) >= 2
        for order in data["items"]:
            assert order["customer_id"] == customer_id


class TestOrderValidation:
    """Tests for order input validation."""

    async def test_invalid_customer_id(self, async_client: AsyncClient, sample_address):
        """Test invalid customer ID format."""
        response = await async_client.post(
            "/api/v1/orders",
            json={
                "customer_id": "invalid-uuid",
                "items": [
                    {
                        "product_id": str(uuid4()),
                        "product_name": "Test",
                        "quantity": 1,
                        "unit_price": "10.00",
                    }
                ],
                "shipping_address": sample_address,
            },
        )
        assert response.status_code == 422

    async def test_negative_quantity(
        self,
        async_client: AsyncClient,
        sample_customer_id,
        sample_address,
    ):
        """Test negative quantity is rejected."""
        response = await async_client.post(
            "/api/v1/orders",
            json={
                "customer_id": str(sample_customer_id),
                "items": [
                    {
                        "product_id": str(uuid4()),
                        "product_name": "Test",
                        "quantity": -1,
                        "unit_price": "10.00",
                    }
                ],
                "shipping_address": sample_address,
            },
        )
        assert response.status_code == 422

    async def test_invalid_currency(
        self,
        async_client: AsyncClient,
        sample_order_create,
    ):
        """Test invalid currency code."""
        sample_order_create["currency"] = "INVALID"
        response = await async_client.post(
            "/api/v1/orders",
            json=sample_order_create,
        )
        assert response.status_code == 422
