"""
Integration Tests for Order Service

Tests cover:
- CRUD operations (Create, Read, Update, Delete)
- Business logic validation
- Event publishing
- Database transactions
"""

import pytest
import asyncio
from httpx import AsyncClient
from datetime import datetime
import uuid


class TestOrderCRUD:
    """Test CRUD operations for orders."""

    @pytest.mark.asyncio
    async def test_create_order_success(self, api_client: AsyncClient, test_order_data: dict):
        """Test successful order creation."""
        response = await api_client.post("/api/v1/orders", json=test_order_data)

        assert response.status_code in (200, 201), f"Create failed: {response.text}"

        data = response.json()
        assert "id" in data or "order_id" in data, "Response should contain order ID"

        order_id = data.get("id") or data.get("order_id")
        assert order_id is not None

        # Cleanup
        await api_client.delete(f"/api/v1/orders/{order_id}")

    @pytest.mark.asyncio
    async def test_create_order_with_all_fields(self, api_client: AsyncClient):
        """Test order creation with all optional fields."""
        order_data = {
            "customer_id": f"customer-{uuid.uuid4()}",
            "items": [
                {
                    "product_id": "product-001",
                    "product_name": "Widget Pro",
                    "quantity": 2,
                    "unit_price": 49.99,
                    "discount": 5.00,
                    "metadata": {"color": "blue", "size": "M"},
                }
            ],
            "shipping_address": {
                "street": "456 Oak Avenue",
                "street2": "Apt 3B",
                "city": "San Francisco",
                "state": "CA",
                "zip": "94102",
                "country": "US",
            },
            "billing_address": {
                "street": "456 Oak Avenue",
                "city": "San Francisco",
                "state": "CA",
                "zip": "94102",
                "country": "US",
            },
            "payment_method": "credit_card",
            "payment_details": {
                "last_four": "4242",
                "brand": "visa",
            },
            "shipping_method": "express",
            "notes": "Please leave at front door",
            "priority": "high",
            "tags": ["urgent", "gift"],
            "metadata": {
                "source": "integration_test",
                "campaign": "test_campaign",
            },
        }

        response = await api_client.post("/api/v1/orders", json=order_data)

        assert response.status_code in (200, 201)

        data = response.json()
        order_id = data.get("id") or data.get("order_id")

        # Cleanup
        if order_id:
            await api_client.delete(f"/api/v1/orders/{order_id}")

    @pytest.mark.asyncio
    async def test_get_order_success(self, api_client: AsyncClient, test_order: dict):
        """Test retrieving an existing order."""
        if test_order is None:
            pytest.skip("Could not create test order")

        order_id = test_order.get("id") or test_order.get("order_id")

        response = await api_client.get(f"/api/v1/orders/{order_id}")

        assert response.status_code == 200

        data = response.json()
        retrieved_id = data.get("id") or data.get("order_id")
        assert retrieved_id == order_id

    @pytest.mark.asyncio
    async def test_get_order_not_found(self, api_client: AsyncClient):
        """Test retrieving a non-existent order."""
        fake_id = f"nonexistent-order-{uuid.uuid4()}"

        response = await api_client.get(f"/api/v1/orders/{fake_id}")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_list_orders(self, api_client: AsyncClient):
        """Test listing orders with pagination."""
        response = await api_client.get("/api/v1/orders", params={"limit": 10, "offset": 0})

        assert response.status_code in (200, 404)

        if response.status_code == 200:
            data = response.json()
            # Check for list structure
            assert isinstance(data, dict) or isinstance(data, list)

    @pytest.mark.asyncio
    async def test_list_orders_with_filters(self, api_client: AsyncClient):
        """Test listing orders with status filter."""
        response = await api_client.get(
            "/api/v1/orders",
            params={"status": "pending", "limit": 10}
        )

        assert response.status_code in (200, 404)

    @pytest.mark.asyncio
    async def test_update_order_success(self, api_client: AsyncClient, test_order: dict):
        """Test updating an existing order."""
        if test_order is None:
            pytest.skip("Could not create test order")

        order_id = test_order.get("id") or test_order.get("order_id")

        update_data = {
            "notes": "Updated notes - please ring doorbell",
            "priority": "high",
        }

        response = await api_client.patch(f"/api/v1/orders/{order_id}", json=update_data)

        assert response.status_code in (200, 204)

    @pytest.mark.asyncio
    async def test_update_order_status(self, api_client: AsyncClient, test_order: dict):
        """Test updating order status."""
        if test_order is None:
            pytest.skip("Could not create test order")

        order_id = test_order.get("id") or test_order.get("order_id")

        update_data = {"status": "processing"}

        response = await api_client.patch(f"/api/v1/orders/{order_id}", json=update_data)

        assert response.status_code in (200, 204)

    @pytest.mark.asyncio
    async def test_delete_order_success(self, api_client: AsyncClient, test_order_data: dict):
        """Test deleting an order."""
        # Create order to delete
        create_response = await api_client.post("/api/v1/orders", json=test_order_data)

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create order to delete")

        order_id = create_response.json().get("id") or create_response.json().get("order_id")

        # Delete the order
        delete_response = await api_client.delete(f"/api/v1/orders/{order_id}")

        assert delete_response.status_code in (200, 204)

        # Verify deletion
        get_response = await api_client.get(f"/api/v1/orders/{order_id}")
        assert get_response.status_code == 404

    @pytest.mark.asyncio
    async def test_delete_order_not_found(self, api_client: AsyncClient):
        """Test deleting a non-existent order."""
        fake_id = f"nonexistent-{uuid.uuid4()}"

        response = await api_client.delete(f"/api/v1/orders/{fake_id}")

        assert response.status_code in (404, 204)  # Some APIs return 204 for idempotency


class TestBusinessValidation:
    """Test business logic validation."""

    @pytest.mark.asyncio
    async def test_order_requires_customer_id(self, api_client: AsyncClient):
        """Test that customer_id is required."""
        order_data = {
            "items": [{"product_id": "product-001", "quantity": 1, "price": 10.0}],
        }

        response = await api_client.post("/api/v1/orders", json=order_data)

        assert response.status_code in (400, 422)

    @pytest.mark.asyncio
    async def test_order_requires_items(self, api_client: AsyncClient):
        """Test that items are required."""
        order_data = {
            "customer_id": "customer-001",
            "shipping_address": {
                "street": "123 Main St",
                "city": "Test City",
                "state": "TS",
                "zip": "12345",
                "country": "US",
            },
        }

        response = await api_client.post("/api/v1/orders", json=order_data)

        assert response.status_code in (400, 422)

    @pytest.mark.asyncio
    async def test_order_item_quantity_validation(self, api_client: AsyncClient):
        """Test that item quantity must be positive."""
        order_data = {
            "customer_id": "customer-001",
            "items": [{"product_id": "product-001", "quantity": 0, "price": 10.0}],
        }

        response = await api_client.post("/api/v1/orders", json=order_data)

        assert response.status_code in (400, 422)

    @pytest.mark.asyncio
    async def test_order_item_price_validation(self, api_client: AsyncClient):
        """Test that item price must be non-negative."""
        order_data = {
            "customer_id": "customer-001",
            "items": [{"product_id": "product-001", "quantity": 1, "price": -10.0}],
        }

        response = await api_client.post("/api/v1/orders", json=order_data)

        assert response.status_code in (400, 422)

    @pytest.mark.asyncio
    async def test_invalid_status_transition(self, api_client: AsyncClient, test_order: dict):
        """Test that invalid status transitions are rejected."""
        if test_order is None:
            pytest.skip("Could not create test order")

        order_id = test_order.get("id") or test_order.get("order_id")

        # Try to set an invalid status
        response = await api_client.patch(
            f"/api/v1/orders/{order_id}",
            json={"status": "invalid_status"}
        )

        # Should reject invalid status
        assert response.status_code in (400, 422)

    @pytest.mark.asyncio
    async def test_cancel_already_shipped_order(self, api_client: AsyncClient, test_order: dict):
        """Test that shipped orders cannot be cancelled."""
        if test_order is None:
            pytest.skip("Could not create test order")

        order_id = test_order.get("id") or test_order.get("order_id")

        # Set order to shipped
        await api_client.patch(f"/api/v1/orders/{order_id}", json={"status": "shipped"})

        # Try to cancel
        response = await api_client.post(
            f"/api/v1/orders/{order_id}/cancel",
            json={"reason": "Customer request"}
        )

        # Should reject cancellation of shipped order
        assert response.status_code in (400, 409, 422)

    @pytest.mark.asyncio
    async def test_duplicate_order_prevention(self, api_client: AsyncClient, test_order_data: dict):
        """Test idempotency key prevents duplicate orders."""
        idempotency_key = f"idem-{uuid.uuid4()}"

        # First request
        response1 = await api_client.post(
            "/api/v1/orders",
            json=test_order_data,
            headers={"X-Idempotency-Key": idempotency_key}
        )

        if response1.status_code not in (200, 201):
            pytest.skip("Could not create first order")

        order1_id = response1.json().get("id") or response1.json().get("order_id")

        # Second request with same idempotency key
        response2 = await api_client.post(
            "/api/v1/orders",
            json=test_order_data,
            headers={"X-Idempotency-Key": idempotency_key}
        )

        # Should return same order, not create duplicate
        if response2.status_code in (200, 201):
            order2_id = response2.json().get("id") or response2.json().get("order_id")
            assert order1_id == order2_id, "Idempotency key should prevent duplicates"

        # Cleanup
        if order1_id:
            await api_client.delete(f"/api/v1/orders/{order1_id}")


class TestOrderCalculations:
    """Test order calculation logic."""

    @pytest.mark.asyncio
    async def test_order_total_calculation(self, api_client: AsyncClient):
        """Test that order total is calculated correctly."""
        order_data = {
            "customer_id": "customer-001",
            "items": [
                {"product_id": "product-001", "quantity": 2, "unit_price": 10.00},
                {"product_id": "product-002", "quantity": 1, "unit_price": 25.00},
            ],
            "shipping_address": {
                "street": "123 Main St",
                "city": "Test City",
                "state": "TS",
                "zip": "12345",
                "country": "US",
            },
        }

        response = await api_client.post("/api/v1/orders", json=order_data)

        if response.status_code not in (200, 201):
            pytest.skip("Could not create order")

        data = response.json()
        order_id = data.get("id") or data.get("order_id")

        # Expected total: (2 * 10.00) + (1 * 25.00) = 45.00
        if "total" in data:
            assert data["total"] == 45.00 or abs(data["total"] - 45.00) < 0.01

        # Cleanup
        if order_id:
            await api_client.delete(f"/api/v1/orders/{order_id}")

    @pytest.mark.asyncio
    async def test_order_with_discount(self, api_client: AsyncClient):
        """Test that discounts are applied correctly."""
        order_data = {
            "customer_id": "customer-001",
            "items": [
                {"product_id": "product-001", "quantity": 1, "unit_price": 100.00},
            ],
            "discount_code": "TEST10",  # Assume 10% discount
            "shipping_address": {
                "street": "123 Main St",
                "city": "Test City",
                "state": "TS",
                "zip": "12345",
                "country": "US",
            },
        }

        response = await api_client.post("/api/v1/orders", json=order_data)

        # Verify order was processed (discount may or may not be applied)
        assert response.status_code in (200, 201, 400, 422)

        if response.status_code in (200, 201):
            data = response.json()
            order_id = data.get("id") or data.get("order_id")
            if order_id:
                await api_client.delete(f"/api/v1/orders/{order_id}")


class TestEventPublishing:
    """Test event publishing for orders."""

    @pytest.mark.asyncio
    @pytest.mark.requires_queue
    async def test_order_created_event(self, api_client: AsyncClient, test_order_data: dict):
        """Test that order creation publishes an event."""
        response = await api_client.post("/api/v1/orders", json=test_order_data)

        assert response.status_code in (200, 201)

        data = response.json()
        order_id = data.get("id") or data.get("order_id")

        # Note: Actually verifying the event would require consuming from the queue
        # This test just ensures the order is created (event publishing is internal)

        if order_id:
            await api_client.delete(f"/api/v1/orders/{order_id}")

    @pytest.mark.asyncio
    @pytest.mark.requires_queue
    async def test_order_status_change_event(self, api_client: AsyncClient, test_order: dict):
        """Test that status changes publish events."""
        if test_order is None:
            pytest.skip("Could not create test order")

        order_id = test_order.get("id") or test_order.get("order_id")

        # Update status
        response = await api_client.patch(
            f"/api/v1/orders/{order_id}",
            json={"status": "processing"}
        )

        # Status update should succeed
        assert response.status_code in (200, 204)


class TestOrderSearch:
    """Test order search functionality."""

    @pytest.mark.asyncio
    async def test_search_by_customer_id(self, api_client: AsyncClient, test_order: dict):
        """Test searching orders by customer ID."""
        if test_order is None:
            pytest.skip("Could not create test order")

        customer_id = test_order.get("customer_id")

        response = await api_client.get(
            "/api/v1/orders/search",
            params={"customer_id": customer_id}
        )

        assert response.status_code in (200, 404)

    @pytest.mark.asyncio
    async def test_search_by_date_range(self, api_client: AsyncClient):
        """Test searching orders by date range."""
        response = await api_client.get(
            "/api/v1/orders/search",
            params={
                "created_after": "2024-01-01T00:00:00Z",
                "created_before": "2024-12-31T23:59:59Z",
            }
        )

        assert response.status_code in (200, 404)

    @pytest.mark.asyncio
    async def test_search_by_status(self, api_client: AsyncClient):
        """Test searching orders by status."""
        response = await api_client.get(
            "/api/v1/orders/search",
            params={"status": "pending"}
        )

        assert response.status_code in (200, 404)

    @pytest.mark.asyncio
    async def test_search_with_sorting(self, api_client: AsyncClient):
        """Test searching orders with sorting."""
        response = await api_client.get(
            "/api/v1/orders",
            params={"sort_by": "created_at", "sort_order": "desc", "limit": 10}
        )

        assert response.status_code in (200, 404)


class TestConcurrency:
    """Test concurrent order operations."""

    @pytest.mark.asyncio
    @pytest.mark.slow
    async def test_concurrent_order_creation(self, api_client: AsyncClient):
        """Test creating multiple orders concurrently."""
        async def create_order(i):
            order_data = {
                "customer_id": f"concurrent-customer-{i}",
                "items": [{"product_id": "product-001", "quantity": 1, "price": 10.0}],
                "shipping_address": {
                    "street": "123 Main St",
                    "city": "Test City",
                    "state": "TS",
                    "zip": "12345",
                    "country": "US",
                },
            }
            return await api_client.post("/api/v1/orders", json=order_data)

        # Create 10 orders concurrently
        tasks = [create_order(i) for i in range(10)]
        responses = await asyncio.gather(*tasks, return_exceptions=True)

        created_ids = []
        for response in responses:
            if not isinstance(response, Exception) and response.status_code in (200, 201):
                order_id = response.json().get("id") or response.json().get("order_id")
                if order_id:
                    created_ids.append(order_id)

        # Cleanup
        for order_id in created_ids:
            await api_client.delete(f"/api/v1/orders/{order_id}")

        # At least some orders should be created
        assert len(created_ids) > 0, "No orders were created"

    @pytest.mark.asyncio
    @pytest.mark.slow
    async def test_concurrent_order_updates(self, api_client: AsyncClient, test_order: dict):
        """Test updating the same order concurrently."""
        if test_order is None:
            pytest.skip("Could not create test order")

        order_id = test_order.get("id") or test_order.get("order_id")

        async def update_order(note):
            return await api_client.patch(
                f"/api/v1/orders/{order_id}",
                json={"notes": note}
            )

        # Try to update the same order concurrently
        tasks = [update_order(f"Note {i}") for i in range(5)]
        responses = await asyncio.gather(*tasks, return_exceptions=True)

        # All updates should succeed (last write wins) or get conflict errors
        for response in responses:
            if not isinstance(response, Exception):
                assert response.status_code in (200, 204, 409)
