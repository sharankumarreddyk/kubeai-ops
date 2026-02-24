"""OIDC/SSO Integration for KubeAI-Ops.

This module provides:
- Support for common OIDC providers (Okta, Auth0, Keycloak, Google)
- JWT token validation
- Claims mapping to roles/permissions
- Group-to-team mapping
- Token refresh handling
- Logout/session management
"""

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import time
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Any
from urllib.parse import urlencode

import aiohttp
from jose import jwt, jwk, JWTError
from jose.exceptions import JWKError

from .models import OIDCConfig, User, UserRole, PermissionScope

logger = logging.getLogger(__name__)


class OIDCError(Exception):
    """Base exception for OIDC errors."""

    pass


class TokenValidationError(OIDCError):
    """Raised when token validation fails."""

    def __init__(self, message: str, error_code: str | None = None):
        self.error_code = error_code
        super().__init__(message)


class TokenExpiredError(TokenValidationError):
    """Raised when token has expired."""

    def __init__(self):
        super().__init__("Token has expired", "token_expired")


class InvalidTokenError(TokenValidationError):
    """Raised when token is invalid."""

    def __init__(self, reason: str = "Invalid token"):
        super().__init__(reason, "invalid_token")


class ProviderError(OIDCError):
    """Raised when there's an error communicating with the OIDC provider."""

    pass


class OIDCProvider(str, Enum):
    """Supported OIDC providers."""

    OKTA = "okta"
    AUTH0 = "auth0"
    KEYCLOAK = "keycloak"
    GOOGLE = "google"
    AZURE_AD = "azure_ad"
    GENERIC = "generic"


class JWKSCache:
    """Cache for JWKS (JSON Web Key Sets)."""

    def __init__(self, ttl_seconds: int = 3600):
        self._cache: dict[str, tuple[dict[str, Any], datetime]] = {}
        self._ttl = ttl_seconds
        self._lock = asyncio.Lock()

    async def get(self, issuer: str) -> dict[str, Any] | None:
        """Get cached JWKS for an issuer."""
        async with self._lock:
            if issuer not in self._cache:
                return None
            jwks, cached_at = self._cache[issuer]
            age = (datetime.now(timezone.utc) - cached_at).total_seconds()
            if age > self._ttl:
                del self._cache[issuer]
                return None
            return jwks

    async def set(self, issuer: str, jwks: dict[str, Any]) -> None:
        """Cache JWKS for an issuer."""
        async with self._lock:
            self._cache[issuer] = (jwks, datetime.now(timezone.utc))

    async def invalidate(self, issuer: str) -> None:
        """Invalidate cached JWKS for an issuer."""
        async with self._lock:
            self._cache.pop(issuer, None)


class Session:
    """User session data."""

    def __init__(
        self,
        session_id: str,
        user_id: str,
        access_token: str,
        refresh_token: str | None = None,
        id_token: str | None = None,
        expires_at: datetime | None = None,
        created_at: datetime | None = None,
    ):
        self.session_id = session_id
        self.user_id = user_id
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.id_token = id_token
        self.expires_at = expires_at
        self.created_at = created_at or datetime.now(timezone.utc)
        self.last_activity = self.created_at

    def is_expired(self) -> bool:
        """Check if the session has expired."""
        if self.expires_at is None:
            return False
        return datetime.now(timezone.utc) >= self.expires_at

    def needs_refresh(self, buffer_seconds: int = 60) -> bool:
        """Check if the session needs token refresh."""
        if self.expires_at is None:
            return False
        buffer = timedelta(seconds=buffer_seconds)
        return datetime.now(timezone.utc) >= (self.expires_at - buffer)

    def update_activity(self) -> None:
        """Update last activity timestamp."""
        self.last_activity = datetime.now(timezone.utc)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "session_id": self.session_id,
            "user_id": self.user_id,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "created_at": self.created_at.isoformat(),
            "last_activity": self.last_activity.isoformat(),
        }


class SessionManager:
    """Manages user sessions."""

    def __init__(
        self,
        session_timeout_minutes: int = 480,
        max_sessions_per_user: int = 5,
    ):
        self._sessions: dict[str, Session] = {}
        self._user_sessions: dict[str, list[str]] = {}
        self._session_timeout = timedelta(minutes=session_timeout_minutes)
        self._max_sessions = max_sessions_per_user
        self._lock = asyncio.Lock()

    async def create_session(
        self,
        user_id: str,
        access_token: str,
        refresh_token: str | None = None,
        id_token: str | None = None,
        token_expires_in: int | None = None,
    ) -> Session:
        """Create a new session for a user.

        Args:
            user_id: User ID
            access_token: OAuth access token
            refresh_token: OAuth refresh token
            id_token: OIDC ID token
            token_expires_in: Token expiration time in seconds

        Returns:
            Created Session
        """
        session_id = secrets.token_urlsafe(32)
        expires_at = None
        if token_expires_in:
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=token_expires_in)

        session = Session(
            session_id=session_id,
            user_id=user_id,
            access_token=access_token,
            refresh_token=refresh_token,
            id_token=id_token,
            expires_at=expires_at,
        )

        async with self._lock:
            # Clean up old sessions for user
            if user_id in self._user_sessions:
                user_session_ids = self._user_sessions[user_id]
                while len(user_session_ids) >= self._max_sessions:
                    oldest_id = user_session_ids.pop(0)
                    self._sessions.pop(oldest_id, None)

            # Store new session
            self._sessions[session_id] = session
            if user_id not in self._user_sessions:
                self._user_sessions[user_id] = []
            self._user_sessions[user_id].append(session_id)

        logger.debug(f"Created session {session_id} for user {user_id}")
        return session

    async def get_session(self, session_id: str) -> Session | None:
        """Get a session by ID.

        Args:
            session_id: Session ID

        Returns:
            Session or None if not found/expired
        """
        async with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            if session.is_expired():
                await self._remove_session_internal(session_id)
                return None
            session.update_activity()
            return session

    async def update_session(
        self,
        session_id: str,
        access_token: str | None = None,
        refresh_token: str | None = None,
        expires_at: datetime | None = None,
    ) -> Session | None:
        """Update a session with new tokens.

        Args:
            session_id: Session ID
            access_token: New access token
            refresh_token: New refresh token
            expires_at: New expiration time

        Returns:
            Updated Session or None if not found
        """
        async with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None

            if access_token:
                session.access_token = access_token
            if refresh_token:
                session.refresh_token = refresh_token
            if expires_at:
                session.expires_at = expires_at

            session.update_activity()
            return session

    async def _remove_session_internal(self, session_id: str) -> None:
        """Remove a session (internal, no lock)."""
        session = self._sessions.pop(session_id, None)
        if session:
            user_sessions = self._user_sessions.get(session.user_id, [])
            if session_id in user_sessions:
                user_sessions.remove(session_id)

    async def remove_session(self, session_id: str) -> None:
        """Remove a session.

        Args:
            session_id: Session ID to remove
        """
        async with self._lock:
            await self._remove_session_internal(session_id)

    async def remove_user_sessions(self, user_id: str) -> int:
        """Remove all sessions for a user.

        Args:
            user_id: User ID

        Returns:
            Number of sessions removed
        """
        async with self._lock:
            session_ids = self._user_sessions.pop(user_id, [])
            for sid in session_ids:
                self._sessions.pop(sid, None)
            return len(session_ids)

    async def cleanup_expired(self) -> int:
        """Clean up expired sessions.

        Returns:
            Number of sessions cleaned up
        """
        async with self._lock:
            expired_ids = [
                sid for sid, session in self._sessions.items() if session.is_expired()
            ]
            for sid in expired_ids:
                await self._remove_session_internal(sid)
            return len(expired_ids)


class OIDCClient:
    """OIDC client for authentication and token management."""

    def __init__(self, config: OIDCConfig):
        """Initialize OIDC client.

        Args:
            config: OIDC configuration
        """
        self.config = config
        self._jwks_cache = JWKSCache()
        self._discovery_cache: dict[str, Any] | None = None
        self._session: aiohttp.ClientSession | None = None
        self._lock = asyncio.Lock()

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create HTTP session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def discover(self) -> dict[str, Any]:
        """Discover OIDC provider configuration.

        Returns:
            OpenID Connect discovery document

        Raises:
            ProviderError: If discovery fails
        """
        if self._discovery_cache:
            return self._discovery_cache

        discovery_url = f"{self.config.issuer.rstrip('/')}/.well-known/openid-configuration"

        try:
            session = await self._get_session()
            async with session.get(discovery_url) as response:
                if response.status != 200:
                    raise ProviderError(
                        f"Failed to fetch OIDC discovery: {response.status}"
                    )
                self._discovery_cache = await response.json()

                # Update config with discovered endpoints
                if not self.config.jwks_uri:
                    self.config.jwks_uri = self._discovery_cache.get("jwks_uri")
                if not self.config.authorization_endpoint:
                    self.config.authorization_endpoint = self._discovery_cache.get(
                        "authorization_endpoint"
                    )
                if not self.config.token_endpoint:
                    self.config.token_endpoint = self._discovery_cache.get(
                        "token_endpoint"
                    )
                if not self.config.userinfo_endpoint:
                    self.config.userinfo_endpoint = self._discovery_cache.get(
                        "userinfo_endpoint"
                    )
                if not self.config.end_session_endpoint:
                    self.config.end_session_endpoint = self._discovery_cache.get(
                        "end_session_endpoint"
                    )

                return self._discovery_cache

        except aiohttp.ClientError as e:
            raise ProviderError(f"Failed to discover OIDC provider: {e}")

    async def get_jwks(self) -> dict[str, Any]:
        """Get JWKS (JSON Web Key Set) from provider.

        Returns:
            JWKS document

        Raises:
            ProviderError: If fetching JWKS fails
        """
        # Check cache
        cached = await self._jwks_cache.get(self.config.issuer)
        if cached:
            return cached

        # Ensure we have the JWKS URI
        if not self.config.jwks_uri:
            await self.discover()

        if not self.config.jwks_uri:
            raise ProviderError("JWKS URI not configured")

        try:
            session = await self._get_session()
            async with session.get(self.config.jwks_uri) as response:
                if response.status != 200:
                    raise ProviderError(f"Failed to fetch JWKS: {response.status}")
                jwks = await response.json()
                await self._jwks_cache.set(self.config.issuer, jwks)
                return jwks

        except aiohttp.ClientError as e:
            raise ProviderError(f"Failed to fetch JWKS: {e}")

    def _get_signing_key(self, jwks: dict[str, Any], kid: str) -> dict[str, Any]:
        """Get the signing key from JWKS by key ID.

        Args:
            jwks: JWKS document
            kid: Key ID from token header

        Returns:
            Signing key

        Raises:
            InvalidTokenError: If key not found
        """
        for key in jwks.get("keys", []):
            if key.get("kid") == kid:
                return key
        raise InvalidTokenError(f"Signing key '{kid}' not found in JWKS")

    async def validate_token(
        self,
        token: str,
        verify_audience: bool = True,
    ) -> dict[str, Any]:
        """Validate a JWT token.

        Args:
            token: JWT token to validate
            verify_audience: Whether to verify the audience claim

        Returns:
            Decoded token claims

        Raises:
            TokenValidationError: If validation fails
        """
        try:
            # Decode header to get key ID
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")

            if not kid:
                raise InvalidTokenError("Token missing 'kid' header")

            # Get JWKS and find signing key
            jwks = await self.get_jwks()
            signing_key = self._get_signing_key(jwks, kid)

            # Build verification options
            options = {
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": True,
                "verify_aud": verify_audience,
            }

            # Determine audience
            audience = self.config.audience or self.config.client_id

            # Verify and decode token
            claims = jwt.decode(
                token,
                signing_key,
                algorithms=["RS256", "RS384", "RS512", "ES256", "ES384", "ES512"],
                issuer=self.config.issuer,
                audience=audience if verify_audience else None,
                options=options,
            )

            return claims

        except jwt.ExpiredSignatureError:
            raise TokenExpiredError()
        except JWTError as e:
            raise InvalidTokenError(str(e))
        except JWKError as e:
            raise InvalidTokenError(f"JWK error: {e}")

    def get_authorization_url(
        self,
        redirect_uri: str,
        state: str | None = None,
        nonce: str | None = None,
        additional_params: dict[str, str] | None = None,
    ) -> str:
        """Generate authorization URL for login.

        Args:
            redirect_uri: OAuth callback URL
            state: State parameter for CSRF protection
            nonce: Nonce for ID token validation
            additional_params: Additional query parameters

        Returns:
            Authorization URL
        """
        if not self.config.authorization_endpoint:
            raise OIDCError("Authorization endpoint not configured")

        state = state or secrets.token_urlsafe(32)
        nonce = nonce or secrets.token_urlsafe(32)

        params = {
            "client_id": self.config.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(self.config.scopes),
            "state": state,
            "nonce": nonce,
        }

        if additional_params:
            params.update(additional_params)

        return f"{self.config.authorization_endpoint}?{urlencode(params)}"

    async def exchange_code(
        self,
        code: str,
        redirect_uri: str,
    ) -> dict[str, Any]:
        """Exchange authorization code for tokens.

        Args:
            code: Authorization code
            redirect_uri: OAuth callback URL

        Returns:
            Token response

        Raises:
            ProviderError: If token exchange fails
        """
        if not self.config.token_endpoint:
            await self.discover()

        if not self.config.token_endpoint:
            raise OIDCError("Token endpoint not configured")

        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self.config.client_id,
        }

        if self.config.client_secret:
            data["client_secret"] = self.config.client_secret

        try:
            session = await self._get_session()
            async with session.post(
                self.config.token_endpoint,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            ) as response:
                if response.status != 200:
                    error_body = await response.text()
                    raise ProviderError(f"Token exchange failed: {error_body}")
                return await response.json()

        except aiohttp.ClientError as e:
            raise ProviderError(f"Token exchange failed: {e}")

    async def refresh_token(self, refresh_token: str) -> dict[str, Any]:
        """Refresh access token using refresh token.

        Args:
            refresh_token: Refresh token

        Returns:
            New token response

        Raises:
            ProviderError: If refresh fails
        """
        if not self.config.token_endpoint:
            await self.discover()

        if not self.config.token_endpoint:
            raise OIDCError("Token endpoint not configured")

        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.config.client_id,
        }

        if self.config.client_secret:
            data["client_secret"] = self.config.client_secret

        try:
            session = await self._get_session()
            async with session.post(
                self.config.token_endpoint,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            ) as response:
                if response.status != 200:
                    error_body = await response.text()
                    raise ProviderError(f"Token refresh failed: {error_body}")
                return await response.json()

        except aiohttp.ClientError as e:
            raise ProviderError(f"Token refresh failed: {e}")

    async def get_userinfo(self, access_token: str) -> dict[str, Any]:
        """Get user info from OIDC provider.

        Args:
            access_token: Access token

        Returns:
            User info

        Raises:
            ProviderError: If request fails
        """
        if not self.config.userinfo_endpoint:
            await self.discover()

        if not self.config.userinfo_endpoint:
            raise OIDCError("Userinfo endpoint not configured")

        try:
            session = await self._get_session()
            async with session.get(
                self.config.userinfo_endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
            ) as response:
                if response.status != 200:
                    raise ProviderError(f"Userinfo request failed: {response.status}")
                return await response.json()

        except aiohttp.ClientError as e:
            raise ProviderError(f"Userinfo request failed: {e}")

    def get_logout_url(
        self,
        id_token_hint: str | None = None,
        post_logout_redirect_uri: str | None = None,
    ) -> str | None:
        """Get logout URL for the provider.

        Args:
            id_token_hint: ID token for logout hint
            post_logout_redirect_uri: URL to redirect after logout

        Returns:
            Logout URL or None if not supported
        """
        if not self.config.end_session_endpoint:
            return None

        params = {}
        if id_token_hint:
            params["id_token_hint"] = id_token_hint
        if post_logout_redirect_uri:
            params["post_logout_redirect_uri"] = post_logout_redirect_uri

        if params:
            return f"{self.config.end_session_endpoint}?{urlencode(params)}"
        return self.config.end_session_endpoint

    def map_claims_to_user(
        self,
        claims: dict[str, Any],
        group_role_mapping: dict[str, str] | None = None,
    ) -> User:
        """Map OIDC claims to a User object.

        Args:
            claims: Token claims
            group_role_mapping: Mapping from groups to roles

        Returns:
            User object
        """
        mapping = self.config.claims_mapping

        # Extract basic user info
        email = claims.get(mapping.get("email", "email"), "")
        name = claims.get(mapping.get("name", "name"), email.split("@")[0] if email else "")
        groups = claims.get(mapping.get("groups", "groups"), [])

        # Handle groups that might be a string
        if isinstance(groups, str):
            groups = [groups]

        # Create user roles based on group mapping
        roles: list[UserRole] = []
        if group_role_mapping:
            for group in groups:
                if group in group_role_mapping:
                    role_name = group_role_mapping[group]
                    roles.append(
                        UserRole(
                            role_name=role_name,
                            scope=PermissionScope.GLOBAL
                            if role_name == "super-admin"
                            else PermissionScope.TEAM,
                        )
                    )

        # Extract subject as external ID
        external_id = claims.get("sub", "")

        user = User(
            email=email,
            name=name,
            external_id=external_id,
            provider=self.config.issuer,
            groups=groups,
            roles=roles,
            is_active=True,
        )

        return user

    async def close(self) -> None:
        """Close HTTP session."""
        if self._session:
            await self._session.close()


# Global OIDC client instance
_oidc_client: OIDCClient | None = None


def get_oidc_client() -> OIDCClient | None:
    """Get the global OIDC client instance."""
    return _oidc_client


def initialize_oidc(config: OIDCConfig) -> OIDCClient:
    """Initialize the global OIDC client.

    Args:
        config: OIDC configuration

    Returns:
        Initialized OIDCClient
    """
    global _oidc_client
    _oidc_client = OIDCClient(config)
    return _oidc_client
