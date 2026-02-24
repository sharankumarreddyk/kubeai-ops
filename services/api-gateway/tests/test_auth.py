"""Tests for authentication middleware and dependencies."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi import status


class TestJWTAuthentication:
    """Tests for JWT authentication."""

    @pytest.mark.asyncio
    async def test_valid_token_authentication(
        self,
        async_client,
        auth_headers,
    ):
        """Test authentication with valid token."""
        response = await async_client.get("/health", headers=auth_headers)
        assert response.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_expired_token_rejection(
        self,
        async_client,
        expired_auth_headers,
    ):
        """Test rejection of expired token."""
        # Health endpoint is public, so we need to test against a protected endpoint
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"items": [], "total": 0, "page": 1, "page_size": 20, "total_pages": 0, "has_next": False, "has_previous": False}

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client_class.return_value.__aenter__.return_value.request.return_value = mock_response
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.get(
                "/api/v1/orders",
                headers=expired_auth_headers,
            )

            # Should get 401 for expired token
            assert response.status_code == status.HTTP_401_UNAUTHORIZED
            data = response.json()
            assert "expired" in data["detail"].lower()

    @pytest.mark.asyncio
    async def test_missing_token_rejection(
        self,
        async_client,
    ):
        """Test rejection when no token is provided."""
        response = await async_client.get("/api/v1/orders")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_invalid_token_format(
        self,
        async_client,
    ):
        """Test rejection of malformed token."""
        response = await async_client.get(
            "/api/v1/orders",
            headers={"Authorization": "Bearer invalid.token.here"},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_wrong_auth_scheme(
        self,
        async_client,
        create_token,
        test_user,
    ):
        """Test rejection of wrong authentication scheme."""
        token = create_token(test_user)
        response = await async_client.get(
            "/api/v1/orders",
            headers={"Authorization": f"Basic {token}"},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_public_endpoints_no_auth(
        self,
        async_client,
    ):
        """Test that public endpoints don't require authentication."""
        public_endpoints = ["/", "/health", "/healthz", "/ready", "/live"]

        for endpoint in public_endpoints:
            response = await async_client.get(endpoint)
            assert response.status_code == status.HTTP_200_OK, f"Failed for {endpoint}"


class TestRoleBasedAccess:
    """Tests for role-based access control."""

    @pytest.mark.asyncio
    async def test_admin_can_delete(
        self,
        async_client,
        admin_auth_headers,
    ):
        """Test that admin can perform delete operations."""
        mock_response = MagicMock()
        mock_response.status_code = 204

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client_class.return_value.__aenter__.return_value.request.return_value = mock_response
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.delete(
                "/api/v1/orders/00000000-0000-0000-0000-000000000001",
                headers=admin_auth_headers,
            )

            assert response.status_code == status.HTTP_204_NO_CONTENT

    @pytest.mark.asyncio
    async def test_user_cannot_delete(
        self,
        async_client,
        auth_headers,
    ):
        """Test that regular user cannot perform delete operations."""
        response = await async_client.delete(
            "/api/v1/orders/00000000-0000-0000-0000-000000000001",
            headers=auth_headers,
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_user_can_read(
        self,
        async_client,
        auth_headers,
    ):
        """Test that regular user can perform read operations."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "items": [],
            "total": 0,
            "page": 1,
            "page_size": 20,
            "total_pages": 0,
            "has_next": False,
            "has_previous": False,
        }

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client_class.return_value.__aenter__.return_value.request.return_value = mock_response
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.get(
                "/api/v1/orders",
                headers=auth_headers,
            )

            assert response.status_code == status.HTTP_200_OK


class TestTokenPayload:
    """Tests for JWT token payload handling."""

    @pytest.mark.asyncio
    async def test_token_with_all_claims(
        self,
        async_client,
        create_token,
        test_user,
    ):
        """Test token with all standard claims."""
        token = create_token(test_user)
        headers = {"Authorization": f"Bearer {token}"}

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "items": [],
            "total": 0,
            "page": 1,
            "page_size": 20,
            "total_pages": 0,
            "has_next": False,
            "has_previous": False,
        }

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client_class.return_value.__aenter__.return_value.request.return_value = mock_response
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.get(
                "/api/v1/orders",
                headers=headers,
            )

            assert response.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_token_expiration_boundary(
        self,
        async_client,
        create_token,
        test_user,
    ):
        """Test token at expiration boundary."""
        # Token expiring in 1 second should still work
        token = create_token(test_user, expires_delta=timedelta(seconds=1))
        headers = {"Authorization": f"Bearer {token}"}

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "items": [],
            "total": 0,
            "page": 1,
            "page_size": 20,
            "total_pages": 0,
            "has_next": False,
            "has_previous": False,
        }

        with patch("httpx.AsyncClient") as mock_client_class:
            mock_client_class.return_value.__aenter__.return_value.request.return_value = mock_response
            mock_client_class.return_value.__aexit__.return_value = None

            response = await async_client.get(
                "/api/v1/orders",
                headers=headers,
            )

            # Should still work as token hasn't expired yet
            assert response.status_code == status.HTTP_200_OK
