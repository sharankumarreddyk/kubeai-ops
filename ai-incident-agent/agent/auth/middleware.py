"""FastAPI Authentication Middleware for KubeAI-Ops.

This module provides:
- FastAPI dependency for authentication
- JWT token extraction and validation
- User and permission loading
- Request context management
- Authentication failure handling
"""

import logging
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, APIKeyHeader

from .models import AuthConfig, User, AuditOutcome
from .oidc import OIDCClient, TokenValidationError, get_oidc_client
from .rbac import RBACEngine, get_rbac_engine
from .tenancy import TenancyManager, TenantContext, get_tenancy_manager, set_tenant_context
from .audit import AuditLogger, get_audit_logger

logger = logging.getLogger(__name__)

# Security schemes
bearer_scheme = HTTPBearer(auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


@dataclass
class RequestContext:
    """Context for the current request.

    Contains user information, tenant context, and request metadata.
    """

    # Request identification
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    start_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # User context
    user: User | None = None
    is_authenticated: bool = False
    auth_method: str | None = None  # "bearer", "api_key", "none"

    # Tenant context
    tenant_context: TenantContext | None = None

    # Request metadata
    ip_address: str | None = None
    user_agent: str | None = None
    path: str | None = None
    method: str | None = None

    # Permissions cache for this request
    _permissions: set[str] | None = None

    @property
    def user_id(self) -> str | None:
        """Get the user ID if authenticated."""
        return self.user.id if self.user else None

    @property
    def user_email(self) -> str | None:
        """Get the user email if authenticated."""
        return self.user.email if self.user else None

    def get_elapsed_ms(self) -> int:
        """Get elapsed time since request start in milliseconds."""
        elapsed = datetime.now(timezone.utc) - self.start_time
        return int(elapsed.total_seconds() * 1000)

    def to_audit_dict(self) -> dict[str, Any]:
        """Convert to dictionary for audit logging."""
        return {
            "request_id": self.request_id,
            "user_id": self.user_id,
            "user_email": self.user_email,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "team_id": self.tenant_context.current_team_id if self.tenant_context else None,
            "namespace": self.tenant_context.current_namespace if self.tenant_context else None,
        }


# Context variable for request context
_request_context: ContextVar[RequestContext | None] = ContextVar(
    "request_context", default=None
)


def get_request_context() -> RequestContext | None:
    """Get the current request context."""
    return _request_context.get()


def set_request_context(context: RequestContext) -> None:
    """Set the current request context."""
    _request_context.set(context)


class UserStore:
    """In-memory user storage (can be replaced with database implementation)."""

    def __init__(self):
        self._users: dict[str, User] = {}
        self._users_by_email: dict[str, str] = {}
        self._users_by_external_id: dict[str, str] = {}
        self._api_keys: dict[str, str] = {}  # api_key -> user_id

    async def get(self, user_id: str) -> User | None:
        """Get user by ID."""
        return self._users.get(user_id)

    async def get_by_email(self, email: str) -> User | None:
        """Get user by email."""
        user_id = self._users_by_email.get(email.lower())
        if user_id:
            return self._users.get(user_id)
        return None

    async def get_by_external_id(self, external_id: str) -> User | None:
        """Get user by external (OIDC) ID."""
        user_id = self._users_by_external_id.get(external_id)
        if user_id:
            return self._users.get(user_id)
        return None

    async def get_by_api_key(self, api_key: str) -> User | None:
        """Get user by API key."""
        user_id = self._api_keys.get(api_key)
        if user_id:
            return self._users.get(user_id)
        return None

    async def save(self, user: User) -> None:
        """Save or update a user."""
        self._users[user.id] = user
        self._users_by_email[user.email.lower()] = user.id
        if user.external_id:
            self._users_by_external_id[user.external_id] = user.id

    async def create_api_key(self, user_id: str, api_key: str) -> None:
        """Associate an API key with a user."""
        self._api_keys[api_key] = user_id

    async def revoke_api_key(self, api_key: str) -> None:
        """Revoke an API key."""
        self._api_keys.pop(api_key, None)


# Global user store instance
_user_store: UserStore | None = None


def get_user_store() -> UserStore:
    """Get the global user store instance."""
    global _user_store
    if _user_store is None:
        _user_store = UserStore()
    return _user_store


class AuthenticationMiddleware:
    """FastAPI authentication middleware.

    Handles token validation, user loading, and context setup.
    """

    def __init__(
        self,
        config: AuthConfig | None = None,
        oidc_client: OIDCClient | None = None,
        rbac_engine: RBACEngine | None = None,
        tenancy_manager: TenancyManager | None = None,
        audit_logger: AuditLogger | None = None,
        user_store: UserStore | None = None,
    ):
        """Initialize authentication middleware.

        Args:
            config: Auth configuration
            oidc_client: OIDC client for token validation
            rbac_engine: RBAC engine for permissions
            tenancy_manager: Tenancy manager for context
            audit_logger: Audit logger
            user_store: User storage
        """
        self.config = config or AuthConfig()
        self.oidc_client = oidc_client
        self.rbac_engine = rbac_engine
        self.tenancy_manager = tenancy_manager
        self.audit_logger = audit_logger
        self.user_store = user_store or get_user_store()

    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP from request."""
        # Check for forwarded headers (reverse proxy)
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip
        return request.client.host if request.client else "unknown"

    async def _validate_bearer_token(self, token: str) -> User | None:
        """Validate a bearer token and return the user.

        Args:
            token: Bearer token

        Returns:
            User or None if validation fails
        """
        if not self.oidc_client:
            logger.warning("OIDC client not configured")
            return None

        try:
            claims = await self.oidc_client.validate_token(token)

            # Check if user exists
            external_id = claims.get("sub")
            user = await self.user_store.get_by_external_id(external_id) if external_id else None

            if not user:
                # Create user from claims
                rbac = self.rbac_engine or get_rbac_engine()
                user = self.oidc_client.map_claims_to_user(
                    claims,
                    group_role_mapping=rbac.config.group_mappings if rbac else None,
                )
                await self.user_store.save(user)
                logger.info(f"Created user from OIDC claims: {user.email}")

            # Update last login
            user.last_login_at = datetime.now(timezone.utc)

            return user

        except TokenValidationError as e:
            logger.warning(f"Token validation failed: {e}")
            return None

    async def _validate_api_key(self, api_key: str) -> User | None:
        """Validate an API key and return the user.

        Args:
            api_key: API key

        Returns:
            User or None if validation fails
        """
        return await self.user_store.get_by_api_key(api_key)

    async def authenticate(
        self,
        request: Request,
        bearer: HTTPAuthorizationCredentials | None = None,
        api_key: str | None = None,
    ) -> RequestContext:
        """Authenticate a request and create context.

        Args:
            request: FastAPI request
            bearer: Bearer token credentials
            api_key: API key from header

        Returns:
            RequestContext with authentication result
        """
        context = RequestContext(
            ip_address=self._get_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
            path=str(request.url.path),
            method=request.method,
        )

        # Skip auth if disabled
        if not self.config.enabled:
            context.is_authenticated = True
            context.auth_method = "none"
            set_request_context(context)
            return context

        user: User | None = None

        # Try bearer token first
        if bearer and bearer.credentials:
            user = await self._validate_bearer_token(bearer.credentials)
            if user:
                context.auth_method = "bearer"

        # Try API key if bearer failed and API keys are enabled
        if not user and api_key and self.config.api_key_enabled:
            user = await self._validate_api_key(api_key)
            if user:
                context.auth_method = "api_key"

        if user:
            context.user = user
            context.is_authenticated = True

            # Create tenant context
            if self.tenancy_manager:
                # Extract target scope from headers
                target_team = request.headers.get("X-Team-ID")
                target_namespace = request.headers.get("X-Namespace")
                target_cluster = request.headers.get("X-Cluster")

                try:
                    tenant_context = await self.tenancy_manager.create_context(
                        user,
                        request_id=context.request_id,
                        target_team_id=target_team,
                        target_namespace=target_namespace,
                        target_cluster=target_cluster,
                    )
                    context.tenant_context = tenant_context
                    set_tenant_context(tenant_context)
                except Exception as e:
                    logger.warning(f"Failed to create tenant context: {e}")

        set_request_context(context)
        return context

    async def require_auth(
        self,
        request: Request,
        bearer: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
        api_key: str | None = Depends(api_key_header),
    ) -> RequestContext:
        """Require authentication, raising HTTPException if not authenticated.

        Args:
            request: FastAPI request
            bearer: Bearer token credentials
            api_key: API key from header

        Returns:
            RequestContext

        Raises:
            HTTPException: If not authenticated
        """
        context = await self.authenticate(request, bearer, api_key)

        if not context.is_authenticated:
            # Log failed authentication attempt
            if self.audit_logger:
                await self.audit_logger.log_denied(
                    user_id="anonymous",
                    action="auth.login",
                    resource_type="system",
                    ip_address=context.ip_address,
                    user_agent=context.user_agent,
                    request_id=context.request_id,
                )

            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return context


# Global middleware instance
_auth_middleware: AuthenticationMiddleware | None = None


def get_auth_middleware() -> AuthenticationMiddleware:
    """Get the global auth middleware instance."""
    global _auth_middleware
    if _auth_middleware is None:
        _auth_middleware = AuthenticationMiddleware()
    return _auth_middleware


def initialize_auth_middleware(
    config: AuthConfig,
    oidc_client: OIDCClient | None = None,
    rbac_engine: RBACEngine | None = None,
    tenancy_manager: TenancyManager | None = None,
    audit_logger: AuditLogger | None = None,
) -> AuthenticationMiddleware:
    """Initialize the global auth middleware.

    Args:
        config: Auth configuration
        oidc_client: OIDC client
        rbac_engine: RBAC engine
        tenancy_manager: Tenancy manager
        audit_logger: Audit logger

    Returns:
        Initialized AuthenticationMiddleware
    """
    global _auth_middleware
    _auth_middleware = AuthenticationMiddleware(
        config=config,
        oidc_client=oidc_client or get_oidc_client(),
        rbac_engine=rbac_engine or get_rbac_engine(),
        tenancy_manager=tenancy_manager or get_tenancy_manager(),
        audit_logger=audit_logger or get_audit_logger(),
    )
    return _auth_middleware


# FastAPI dependencies


async def get_current_user(
    request: Request,
    bearer: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    api_key: str | None = Depends(api_key_header),
) -> User:
    """FastAPI dependency to get the current authenticated user.

    Args:
        request: FastAPI request
        bearer: Bearer token credentials
        api_key: API key from header

    Returns:
        Authenticated User

    Raises:
        HTTPException: If not authenticated
    """
    middleware = get_auth_middleware()
    context = await middleware.require_auth(request, bearer, api_key)
    return context.user


async def get_optional_user(
    request: Request,
    bearer: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    api_key: str | None = Depends(api_key_header),
) -> User | None:
    """FastAPI dependency to get the current user if authenticated.

    Args:
        request: FastAPI request
        bearer: Bearer token credentials
        api_key: API key from header

    Returns:
        User or None if not authenticated
    """
    middleware = get_auth_middleware()
    context = await middleware.authenticate(request, bearer, api_key)
    return context.user


async def get_auth_context(
    request: Request,
    bearer: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    api_key: str | None = Depends(api_key_header),
) -> RequestContext:
    """FastAPI dependency to get the full request context.

    Args:
        request: FastAPI request
        bearer: Bearer token credentials
        api_key: API key from header

    Returns:
        RequestContext
    """
    middleware = get_auth_middleware()
    return await middleware.require_auth(request, bearer, api_key)


async def get_optional_auth_context(
    request: Request,
    bearer: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    api_key: str | None = Depends(api_key_header),
) -> RequestContext:
    """FastAPI dependency to get request context without requiring auth.

    Args:
        request: FastAPI request
        bearer: Bearer token credentials
        api_key: API key from header

    Returns:
        RequestContext (may not be authenticated)
    """
    middleware = get_auth_middleware()
    return await middleware.authenticate(request, bearer, api_key)


def require_authenticated(
    context: RequestContext = Depends(get_auth_context),
) -> User:
    """FastAPI dependency that requires authentication.

    Args:
        context: Request context from auth

    Returns:
        Authenticated User

    Raises:
        HTTPException: If not authenticated
    """
    if not context.is_authenticated or not context.user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return context.user
