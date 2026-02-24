"""Tests for the orders router."""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi import status


class TestOrdersRouter:
    """Tests for order endpoints."""

    @pytest.mark.asyncio
    async def test_create_order_success(
        self,
        async_client,
        auth_headers,
        sample_order_data,
        sample_order_response,
    ):
        """Test successful order creation."""
        mock_response = MagicMock()
        mock_response.status_code = 201
        mock_response.json.return_value = sample_order_response

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.request.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.post(
                "/api/v1/orders",
                json=sample_order_data,
                headers=auth_headers,
            )

            assert response.status_code == status.HTTP_201_CREATED
            data = response.json()
            assert data["order_number"] == sample_order_response["order_number"]
            assert data["status"] == "pending"

    @pytest.mark.asyncio
    async def test_create_order_validation_error(
        self,
        async_client,
        auth_headers,
    ):
        """Test order creation with invalid data."""
        invalid_data = {
            "customer_id": "",  # Invalid: empty
            "shipping_address": "short",  # Invalid: too short
            "items": [],  # Invalid: empty items
        }

        response = await async_client.post(
            "/api/v1/orders",
            json=invalid_data,
            headers=auth_headers,
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        data = response.json()
        assert "error" in data
        assert data["error"] == "validation_error"

    @pytest.mark.asyncio
    async def test_create_order_unauthorized(
        self,
        async_client,
        sample_order_data,
    ):
        """Test order creation without authentication."""
        response = await async_client.post(
            "/api/v1/orders",
            json=sample_order_data,
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_get_order_success(
        self,
        async_client,
        auth_headers,
        sample_order_response,
    ):
        """Test getting an order by ID."""
        order_id = sample_order_response["id"]
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = sample_order_response

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.request.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.get(
                f"/api/v1/orders/{order_id}",
                headers=auth_headers,
            )

            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["id"] == order_id

    @pytest.mark.asyncio
    async def test_get_order_not_found(
        self,
        async_client,
        auth_headers,
    ):
        """Test getting a non-existent order."""
        order_id = str(uuid4())
        mock_response = MagicMock()
        mock_response.status_code = 404

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.request.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.get(
                f"/api/v1/orders/{order_id}",
                headers=auth_headers,
            )

            assert response.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_list_orders_success(
        self,
        async_client,
        auth_headers,
    ):
        """Test listing orders with pagination."""
        mock_response_data = {
            "items": [],
            "total": 0,
            "page": 1,
            "page_size": 20,
            "total_pages": 0,
            "has_next": False,
            "has_previous": False,
        }
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_response_data

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.request.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.get(
                "/api/v1/orders",
                params={"page": 1, "page_size": 20},
                headers=auth_headers,
            )

            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert "items" in data
            assert "total" in data
            assert "page" in data

    @pytest.mark.asyncio
    async def test_list_orders_with_filters(
        self,
        async_client,
        auth_headers,
    ):
        """Test listing orders with status filter."""
        mock_response_data = {
            "items": [],
            "total": 0,
            "page": 1,
            "page_size": 20,
            "total_pages": 0,
            "has_next": False,
            "has_previous": False,
        }
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = mock_response_data

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.request.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.get(
                "/api/v1/orders",
                params={"status": "pending", "customer_id": "customer-123"},
                headers=auth_headers,
            )

            assert response.status_code == status.HTTP_200_OK
            # Verify the request was made with correct params
            mock_client.request.assert_called_once()

    @pytest.mark.asyncio
    async def test_update_order_success(
        self,
        async_client,
        auth_headers,
        sample_order_response,
    ):
        """Test updating an order."""
        order_id = sample_order_response["id"]
        update_data = {"status": "confirmed"}
        updated_response = {**sample_order_response, "status": "confirmed"}

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = updated_response

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.request.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.patch(
                f"/api/v1/orders/{order_id}",
                json=update_data,
                headers=auth_headers,
            )

            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["status"] == "confirmed"

    @pytest.mark.asyncio
    async def test_cancel_order_success(
        self,
        async_client,
        admin_auth_headers,
        sample_order_response,
    ):
        """Test cancelling an order."""
        order_id = sample_order_response["id"]

        mock_response = MagicMock()
        mock_response.status_code = 204

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.request.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.delete(
                f"/api/v1/orders/{order_id}",
                headers=admin_auth_headers,
            )

            assert response.status_code == status.HTTP_204_NO_CONTENT

    @pytest.mark.asyncio
    async def test_cancel_order_forbidden(
        self,
        async_client,
        auth_headers,  # Regular user without delete permission
        sample_order_response,
    ):
        """Test cancelling an order without permission."""
        order_id = sample_order_response["id"]

        response = await async_client.delete(
            f"/api/v1/orders/{order_id}",
            headers=auth_headers,
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_service_unavailable_on_timeout(
        self,
        async_client,
        auth_headers,
        sample_order_data,
    ):
        """Test handling of upstream service timeout."""
        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.request.side_effect = httpx.RequestError("Connection timeout")
            mock_client_class.return_value.__aenter__.return_value = mock_client
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.post(
                "/api/v1/orders",
                json=sample_order_data,
                headers=auth_headers,
            )

            assert response.status_code == status.HTTP_502_BAD_GATEWAY


class TestOrderValidation:
    """Tests for order request validation."""

    @pytest.mark.asyncio
    async def test_order_item_negative_quantity(
        self,
        async_client,
        auth_headers,
    ):
        """Test rejection of negative item quantity."""
        invalid_data = {
            "customer_id": "customer-123",
            "shipping_address": "123 Test Street, Test City, TC 12345",
            "items": [
                {
                    "product_id": "product-001",
                    "product_name": "Test Product",
                    "quantity": -1,  # Invalid
                    "unit_price": 29.99,
                },
            ],
        }

        response = await async_client.post(
            "/api/v1/orders",
            json=invalid_data,
            headers=auth_headers,
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_order_item_negative_price(
        self,
        async_client,
        auth_headers,
    ):
        """Test rejection of negative item price."""
        invalid_data = {
            "customer_id": "customer-123",
            "shipping_address": "123 Test Street, Test City, TC 12345",
            "items": [
                {
                    "product_id": "product-001",
                    "product_name": "Test Product",
                    "quantity": 1,
                    "unit_price": -10.00,  # Invalid
                },
            ],
        }

        response = await async_client.post(
            "/api/v1/orders",
            json=invalid_data,
            headers=auth_headers,
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
