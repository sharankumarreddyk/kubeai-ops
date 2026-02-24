"""JWT Authentication middleware and dependencies."""

import logging
from datetime import datetime, timezone
from functools import wraps
from typing import Callable, Optional

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import Settings, get_settings
from app.schemas import TokenPayload, UserInfo

logger = logging.getLogger(__name__)

# HTTP Bearer scheme for JWT tokens
bearer_scheme = HTTPBearer(auto_error=False)


class JWTAuthMiddleware(BaseHTTPMiddleware):
    """Middleware for JWT authentication on all routes."""

    # Paths that don't require authentication
    PUBLIC_PATHS = {
        "/",
        "/health",
        "/healthz",
        "/ready",
        "/readiness",
        "/live",
        "/liveness",
        "/metrics",
        "/docs",
        "/redoc",
        "/openapi.json",
    }

    def __init__(self, app, settings: Optional[Settings] = None):
        """Initialize the middleware."""
        super().__init__(app)
        self.settings = settings or get_settings()

    async def dispatch(self, request: Request, call_next):
        """Process the request."""
        # Skip authentication for public paths
        if self._is_public_path(request.url.path):
            return await call_next(request)

        # Skip authentication for OPTIONS requests (CORS preflight)
        if request.method == "OPTIONS":
            return await call_next(request)

        # Extract and validate token
        auth_header = request.headers.get("Authorization")
        if not auth_header:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={
                    "error": "authentication_required",
                    "message": "Authentication credentials were not provided",
                },
                headers={"WWW-Authenticate": "Bearer"},
            )

        try:
            # Parse Bearer token
            scheme, token = auth_header.split(" ", 1)
            if scheme.lower() != "bearer":
                raise ValueError("Invalid authentication scheme")

            # Decode and validate token
            payload = self._decode_token(token)

            # Attach user info to request state
            request.state.user = UserInfo(
                user_id=payload.sub,
                username=payload.username,
                email=payload.email,
                roles=payload.roles,
                permissions=payload.permissions,
            )
            request.state.token_payload = payload

        except jwt.ExpiredSignatureError:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={
                    "error": "token_expired",
                    "message": "Token has expired",
                },
                headers={"WWW-Authenticate": "Bearer"},
            )
        except jwt.InvalidTokenError as e:
            logger.warning(f"Invalid token: {e}")
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={
                    "error": "invalid_token",
                    "message": "Token is invalid",
                },
                headers={"WWW-Authenticate": "Bearer"},
            )
        except Exception as e:
            logger.error(f"Authentication error: {e}")
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={
                    "error": "authentication_failed",
                    "message": "Authentication failed",
                },
                headers={"WWW-Authenticate": "Bearer"},
            )

        return await call_next(request)

    def _is_public_path(self, path: str) -> bool:
        """Check if the path is public."""
        # Exact match
        if path in self.PUBLIC_PATHS:
            return True
        # Remove trailing slash and check
        if path.rstrip("/") in self.PUBLIC_PATHS:
            return True
        # Check if path starts with any public prefix
        for public_path in self.PUBLIC_PATHS:
            if path.startswith(f"{public_path}/"):
                return True
        return False

    def _decode_token(self, token: str) -> TokenPayload:
        """Decode and validate JWT token."""
        payload = jwt.decode(
            token,
            self.settings.jwt_secret_key,
            algorithms=[self.settings.jwt_algorithm],
            options={"require": ["exp", "sub", "iat"]},
        )
        return TokenPayload(
            sub=payload["sub"],
            username=payload.get("username", payload["sub"]),
            email=payload.get("email"),
            roles=payload.get("roles", []),
            permissions=payload.get("permissions", []),
            exp=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
            iat=datetime.fromtimestamp(payload["iat"], tz=timezone.utc),
            jti=payload.get("jti"),
        )


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> UserInfo:
    """Dependency to get the current authenticated user.

    This can be used as a FastAPI dependency for routes that require authentication.
    It works both with and without the JWTAuthMiddleware.

    Usage:
        @router.get("/protected")
        async def protected_route(user: UserInfo = Depends(get_current_user)):
            return {"user": user.username}
    """
    # Check if user is already attached by middleware
    if hasattr(request.state, "user"):
        return request.state.user

    # Otherwise, extract from credentials
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "iat"]},
        )
        return UserInfo(
            user_id=payload["sub"],
            username=payload.get("username", payload["sub"]),
            email=payload.get("email"),
            roles=payload.get("roles", []),
            permissions=payload.get("permissions", []),
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_roles(*required_roles: str) -> Callable:
    """Dependency factory for role-based access control.

    Usage:
        @router.get("/admin")
        async def admin_route(
            user: UserInfo = Depends(require_roles("admin", "superuser"))
        ):
            return {"message": "Welcome admin"}
    """

    async def role_checker(
        user: UserInfo = Depends(get_current_user),
    ) -> UserInfo:
        if not any(role in user.roles for role in required_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Required roles: {', '.join(required_roles)}",
            )
        return user

    return role_checker


def require_permissions(*required_permissions: str) -> Callable:
    """Dependency factory for permission-based access control.

    Usage:
        @router.post("/orders")
        async def create_order(
            user: UserInfo = Depends(require_permissions("orders:write"))
        ):
            return {"message": "Order created"}
    """

    async def permission_checker(
        user: UserInfo = Depends(get_current_user),
    ) -> UserInfo:
        if not all(perm in user.permissions for perm in required_permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Required permissions: {', '.join(required_permissions)}",
            )
        return user

    return permission_checker


def get_optional_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> Optional[UserInfo]:
    """Dependency to get the current user if authenticated, None otherwise.

    Usage:
        @router.get("/public-with-user")
        async def public_route(user: Optional[UserInfo] = Depends(get_optional_user)):
            if user:
                return {"message": f"Hello, {user.username}"}
            return {"message": "Hello, anonymous"}
    """
    # Check if user is already attached by middleware
    if hasattr(request.state, "user"):
        return request.state.user

    if not credentials:
        return None

    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "iat"]},
        )
        return UserInfo(
            user_id=payload["sub"],
            username=payload.get("username", payload["sub"]),
            email=payload.get("email"),
            roles=payload.get("roles", []),
            permissions=payload.get("permissions", []),
        )
    except jwt.InvalidTokenError:
        return None
