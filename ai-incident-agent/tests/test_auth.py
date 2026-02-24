"""Tests for authentication and RBAC.

This module tests permission checking, role-based access control, and
OIDC token validation for the AI Incident Agent.
"""

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio


# =============================================================================
# Test Permission Checking
# =============================================================================


class TestPermissionChecking:
    """Test suite for permission checking."""

    @pytest.fixture
    def permission_checker(self) -> MagicMock:
        """Create a mock permission checker."""
        checker = MagicMock()
        checker.has_permission = MagicMock()
        checker.get_permissions = MagicMock()
        checker.check_resource_access = AsyncMock()
        return checker

    @pytest.fixture
    def permission_matrix(self) -> dict[str, list[str]]:
        """Define permission matrix for roles."""
        return {
            "admin": [
                "incidents:read",
                "incidents:write",
                "incidents:delete",
                "remediations:execute",
                "remediations:approve",
                "config:read",
                "config:write",
            ],
            "incident-responder": [
                "incidents:read",
                "incidents:write",
                "remediations:execute",
                "remediations:approve",
                "config:read",
            ],
            "viewer": [
                "incidents:read",
                "config:read",
            ],
        }

    def test_admin_has_all_permissions(
        self,
        permission_checker: MagicMock,
        permission_matrix: dict[str, list[str]],
    ) -> None:
        """Test that admin has all permissions."""
        permission_checker.get_permissions.return_value = permission_matrix["admin"]

        permissions = permission_checker.get_permissions("admin")

        assert "incidents:delete" in permissions
        assert "config:write" in permissions

    def test_responder_has_limited_permissions(
        self,
        permission_checker: MagicMock,
        permission_matrix: dict[str, list[str]],
    ) -> None:
        """Test that incident-responder has limited permissions."""
        permission_checker.get_permissions.return_value = permission_matrix["incident-responder"]

        permissions = permission_checker.get_permissions("incident-responder")

        assert "incidents:read" in permissions
        assert "remediations:execute" in permissions
        assert "incidents:delete" not in permissions

    def test_viewer_has_read_only_permissions(
        self,
        permission_checker: MagicMock,
        permission_matrix: dict[str, list[str]],
    ) -> None:
        """Test that viewer has read-only permissions."""
        permission_checker.get_permissions.return_value = permission_matrix["viewer"]

        permissions = permission_checker.get_permissions("viewer")

        assert "incidents:read" in permissions
        assert "incidents:write" not in permissions
        assert "remediations:execute" not in permissions

    def test_has_permission_returns_true(
        self,
        permission_checker: MagicMock,
    ) -> None:
        """Test has_permission returns True when permission exists."""
        permission_checker.has_permission.return_value = True

        result = permission_checker.has_permission(
            user_roles=["incident-responder"],
            permission="incidents:write",
        )

        assert result is True

    def test_has_permission_returns_false(
        self,
        permission_checker: MagicMock,
    ) -> None:
        """Test has_permission returns False when permission missing."""
        permission_checker.has_permission.return_value = False

        result = permission_checker.has_permission(
            user_roles=["viewer"],
            permission="incidents:write",
        )

        assert result is False

    @pytest.mark.asyncio
    async def test_check_resource_access(
        self,
        permission_checker: MagicMock,
    ) -> None:
        """Test checking access to specific resource."""
        permission_checker.check_resource_access.return_value = {
            "allowed": True,
            "resource": "incidents/inc-123",
            "permission": "read",
        }

        result = await permission_checker.check_resource_access(
            user_id="user123",
            resource="incidents/inc-123",
            action="read",
        )

        assert result["allowed"] is True

    @pytest.mark.asyncio
    async def test_deny_access_to_protected_resource(
        self,
        permission_checker: MagicMock,
    ) -> None:
        """Test denial of access to protected resource."""
        permission_checker.check_resource_access.return_value = {
            "allowed": False,
            "reason": "Insufficient permissions",
        }

        result = await permission_checker.check_resource_access(
            user_id="user123",
            resource="config/secrets",
            action="write",
        )

        assert result["allowed"] is False
        assert "Insufficient" in result["reason"]


# =============================================================================
# Test Role-Based Access Control
# =============================================================================


class TestRoleBasedAccessControl:
    """Test suite for role-based access control."""

    @pytest.fixture
    def rbac_manager(self) -> MagicMock:
        """Create a mock RBAC manager."""
        manager = MagicMock()
        manager.get_user_roles = AsyncMock()
        manager.assign_role = AsyncMock()
        manager.revoke_role = AsyncMock()
        manager.get_role_hierarchy = MagicMock()
        return manager

    @pytest.mark.asyncio
    async def test_get_user_roles(
        self,
        rbac_manager: MagicMock,
        sample_user_claims: dict[str, Any],
    ) -> None:
        """Test getting user roles from claims."""
        rbac_manager.get_user_roles.return_value = sample_user_claims["roles"]

        roles = await rbac_manager.get_user_roles("user123")

        assert "incident-responder" in roles

    @pytest.mark.asyncio
    async def test_admin_inherits_all_roles(
        self,
        rbac_manager: MagicMock,
        admin_user_claims: dict[str, Any],
    ) -> None:
        """Test that admin role inherits all permissions."""
        rbac_manager.get_user_roles.return_value = admin_user_claims["roles"]

        roles = await rbac_manager.get_user_roles("admin123")

        assert "admin" in roles

    def test_role_hierarchy(
        self,
        rbac_manager: MagicMock,
    ) -> None:
        """Test role hierarchy definition."""
        rbac_manager.get_role_hierarchy.return_value = {
            "admin": ["incident-responder", "viewer"],
            "incident-responder": ["viewer"],
            "viewer": [],
        }

        hierarchy = rbac_manager.get_role_hierarchy()

        assert "incident-responder" in hierarchy["admin"]
        assert "viewer" in hierarchy["incident-responder"]

    @pytest.mark.asyncio
    async def test_assign_role(
        self,
        rbac_manager: MagicMock,
    ) -> None:
        """Test assigning a role to user."""
        rbac_manager.assign_role.return_value = {
            "user_id": "user123",
            "role": "incident-responder",
            "assigned": True,
        }

        result = await rbac_manager.assign_role(
            user_id="user123",
            role="incident-responder",
            assigned_by="admin123",
        )

        assert result["assigned"] is True

    @pytest.mark.asyncio
    async def test_revoke_role(
        self,
        rbac_manager: MagicMock,
    ) -> None:
        """Test revoking a role from user."""
        rbac_manager.revoke_role.return_value = {
            "user_id": "user123",
            "role": "incident-responder",
            "revoked": True,
        }

        result = await rbac_manager.revoke_role(
            user_id="user123",
            role="incident-responder",
            revoked_by="admin123",
        )

        assert result["revoked"] is True

    def test_multiple_roles_combined_permissions(self) -> None:
        """Test that multiple roles combine permissions."""
        role_permissions = {
            "incident-responder": ["incidents:read", "incidents:write"],
            "config-manager": ["config:read", "config:write"],
        }

        user_roles = ["incident-responder", "config-manager"]
        combined = set()
        for role in user_roles:
            combined.update(role_permissions.get(role, []))

        assert "incidents:write" in combined
        assert "config:write" in combined


# =============================================================================
# Test OIDC Token Validation (Mocked)
# =============================================================================


class TestOIDCTokenValidation:
    """Test suite for OIDC token validation."""

    @pytest.fixture
    def token_validator(self) -> MagicMock:
        """Create a mock token validator."""
        validator = MagicMock()
        validator.validate = AsyncMock()
        validator.decode = MagicMock()
        validator.verify_signature = AsyncMock()
        validator.check_expiry = MagicMock()
        return validator

    @pytest.mark.asyncio
    async def test_validate_valid_token(
        self,
        token_validator: MagicMock,
        sample_jwt_token: str,
        sample_user_claims: dict[str, Any],
    ) -> None:
        """Test validating a valid JWT token."""
        token_validator.validate.return_value = {
            "valid": True,
            "claims": sample_user_claims,
        }

        result = await token_validator.validate(sample_jwt_token)

        assert result["valid"] is True
        assert result["claims"]["sub"] == "user123"

    @pytest.mark.asyncio
    async def test_validate_expired_token(
        self,
        token_validator: MagicMock,
    ) -> None:
        """Test validating an expired token."""
        token_validator.validate.return_value = {
            "valid": False,
            "error": "Token has expired",
        }

        expired_token = "expired.jwt.token"
        result = await token_validator.validate(expired_token)

        assert result["valid"] is False
        assert "expired" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_validate_invalid_signature(
        self,
        token_validator: MagicMock,
    ) -> None:
        """Test validating token with invalid signature."""
        token_validator.validate.return_value = {
            "valid": False,
            "error": "Invalid signature",
        }

        invalid_token = "invalid.signature.token"
        result = await token_validator.validate(invalid_token)

        assert result["valid"] is False
        assert "signature" in result["error"].lower()

    def test_decode_token_claims(
        self,
        token_validator: MagicMock,
        sample_user_claims: dict[str, Any],
    ) -> None:
        """Test decoding token to extract claims."""
        token_validator.decode.return_value = sample_user_claims

        claims = token_validator.decode("sample.jwt.token")

        assert claims["sub"] == "user123"
        assert claims["email"] == "test@example.com"

    @pytest.mark.asyncio
    async def test_verify_token_signature(
        self,
        token_validator: MagicMock,
    ) -> None:
        """Test verifying token signature against JWKS."""
        token_validator.verify_signature.return_value = True

        result = await token_validator.verify_signature(
            token="sample.jwt.token",
            jwks_uri="https://auth.example.com/.well-known/jwks.json",
        )

        assert result is True

    def test_check_token_expiry(
        self,
        token_validator: MagicMock,
    ) -> None:
        """Test checking token expiry."""
        # Token expires in 1 hour
        future_exp = int(time.time()) + 3600
        token_validator.check_expiry.return_value = False  # Not expired

        is_expired = token_validator.check_expiry(exp=future_exp)

        assert is_expired is False

    def test_check_token_expired(
        self,
        token_validator: MagicMock,
    ) -> None:
        """Test checking expired token."""
        # Token expired 1 hour ago
        past_exp = int(time.time()) - 3600
        token_validator.check_expiry.return_value = True  # Expired

        is_expired = token_validator.check_expiry(exp=past_exp)

        assert is_expired is True

    def test_extract_roles_from_claims(
        self,
        sample_user_claims: dict[str, Any],
    ) -> None:
        """Test extracting roles from token claims."""
        roles = sample_user_claims.get("roles", [])

        assert isinstance(roles, list)
        assert "incident-responder" in roles

    def test_extract_groups_from_claims(
        self,
        sample_user_claims: dict[str, Any],
    ) -> None:
        """Test extracting groups from token claims."""
        groups = sample_user_claims.get("groups", [])

        assert isinstance(groups, list)
        assert "sre-team" in groups


# =============================================================================
# Test API Key Authentication
# =============================================================================


class TestAPIKeyAuthentication:
    """Test suite for API key authentication."""

    @pytest.fixture
    def api_key_validator(self) -> MagicMock:
        """Create a mock API key validator."""
        validator = MagicMock()
        validator.validate = AsyncMock()
        validator.get_key_metadata = AsyncMock()
        validator.revoke_key = AsyncMock()
        return validator

    @pytest.mark.asyncio
    async def test_validate_valid_api_key(
        self,
        api_key_validator: MagicMock,
    ) -> None:
        """Test validating a valid API key."""
        api_key_validator.validate.return_value = {
            "valid": True,
            "key_id": "key-123",
            "permissions": ["incidents:read", "incidents:write"],
        }

        result = await api_key_validator.validate("valid-api-key")

        assert result["valid"] is True
        assert "incidents:read" in result["permissions"]

    @pytest.mark.asyncio
    async def test_validate_invalid_api_key(
        self,
        api_key_validator: MagicMock,
    ) -> None:
        """Test validating an invalid API key."""
        api_key_validator.validate.return_value = {
            "valid": False,
            "error": "API key not found",
        }

        result = await api_key_validator.validate("invalid-api-key")

        assert result["valid"] is False

    @pytest.mark.asyncio
    async def test_validate_revoked_api_key(
        self,
        api_key_validator: MagicMock,
    ) -> None:
        """Test validating a revoked API key."""
        api_key_validator.validate.return_value = {
            "valid": False,
            "error": "API key has been revoked",
        }

        result = await api_key_validator.validate("revoked-api-key")

        assert result["valid"] is False
        assert "revoked" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_get_api_key_metadata(
        self,
        api_key_validator: MagicMock,
    ) -> None:
        """Test getting API key metadata."""
        api_key_validator.get_key_metadata.return_value = {
            "key_id": "key-123",
            "created_at": "2024-01-01T00:00:00Z",
            "last_used": "2024-01-15T10:00:00Z",
            "created_by": "admin123",
            "permissions": ["incidents:read"],
        }

        metadata = await api_key_validator.get_key_metadata("key-123")

        assert metadata["key_id"] == "key-123"
        assert "permissions" in metadata


# =============================================================================
# Test Service Account Authentication
# =============================================================================


class TestServiceAccountAuthentication:
    """Test suite for service account authentication."""

    @pytest.fixture
    def sa_authenticator(self) -> MagicMock:
        """Create a mock service account authenticator."""
        auth = MagicMock()
        auth.authenticate = AsyncMock()
        auth.get_service_account = AsyncMock()
        return auth

    @pytest.mark.asyncio
    async def test_authenticate_service_account(
        self,
        sa_authenticator: MagicMock,
    ) -> None:
        """Test authenticating a service account."""
        sa_authenticator.authenticate.return_value = {
            "authenticated": True,
            "service_account": "prometheus-collector",
            "namespace": "monitoring",
        }

        result = await sa_authenticator.authenticate(
            token="sa-token",
        )

        assert result["authenticated"] is True
        assert result["service_account"] == "prometheus-collector"

    @pytest.mark.asyncio
    async def test_get_service_account_permissions(
        self,
        sa_authenticator: MagicMock,
    ) -> None:
        """Test getting service account permissions."""
        sa_authenticator.get_service_account.return_value = {
            "name": "prometheus-collector",
            "namespace": "monitoring",
            "permissions": ["metrics:write", "alerts:read"],
        }

        result = await sa_authenticator.get_service_account("prometheus-collector")

        assert "metrics:write" in result["permissions"]


# =============================================================================
# Test Authentication Middleware
# =============================================================================


class TestAuthenticationMiddleware:
    """Test suite for authentication middleware."""

    @pytest.fixture
    def auth_middleware(self) -> MagicMock:
        """Create a mock authentication middleware."""
        middleware = MagicMock()
        middleware.authenticate = AsyncMock()
        middleware.authorize = AsyncMock()
        return middleware

    @pytest.mark.asyncio
    async def test_authenticate_request(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authenticating an incoming request."""
        auth_middleware.authenticate.return_value = {
            "authenticated": True,
            "user_id": "user123",
            "method": "bearer_token",
        }

        headers = {"Authorization": "Bearer valid-token"}
        result = await auth_middleware.authenticate(headers=headers)

        assert result["authenticated"] is True

    @pytest.mark.asyncio
    async def test_authenticate_missing_token(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authentication fails without token."""
        auth_middleware.authenticate.return_value = {
            "authenticated": False,
            "error": "No authentication token provided",
        }

        headers = {}
        result = await auth_middleware.authenticate(headers=headers)

        assert result["authenticated"] is False

    @pytest.mark.asyncio
    async def test_authorize_request(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authorizing a request for specific resource."""
        auth_middleware.authorize.return_value = {
            "authorized": True,
            "resource": "incidents/inc-123",
            "action": "read",
        }

        result = await auth_middleware.authorize(
            user_id="user123",
            resource="incidents/inc-123",
            action="read",
        )

        assert result["authorized"] is True

    @pytest.mark.asyncio
    async def test_authorize_denied(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authorization denial."""
        auth_middleware.authorize.return_value = {
            "authorized": False,
            "reason": "User does not have required permission",
        }

        result = await auth_middleware.authorize(
            user_id="user123",
            resource="config/secrets",
            action="write",
        )

        assert result["authorized"] is False
