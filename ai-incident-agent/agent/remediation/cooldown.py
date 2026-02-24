"""Cooldown tracking for remediation actions."""

import asyncio
import json
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# Default cooldown periods per action type (in seconds)
DEFAULT_COOLDOWNS: dict[str, int] = {
    "restart_pod": 300,  # 5 minutes
    "restart_deployment": 900,  # 15 minutes
    "scale_deployment": 600,  # 10 minutes
    "rollback_deployment": 1800,  # 30 minutes
    "cordon_node": 600,  # 10 minutes
    "drain_node": 1800,  # 30 minutes
    "apply_resource_limits": 300,  # 5 minutes
}


class CooldownStorage(ABC):
    """Abstract base class for cooldown storage backends."""

    @abstractmethod
    async def get(self, key: str) -> dict[str, Any] | None:
        """Get cooldown data for a key."""
        pass

    @abstractmethod
    async def set(self, key: str, data: dict[str, Any], ttl: int) -> None:
        """Set cooldown data with TTL in seconds."""
        pass

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Delete cooldown data for a key."""
        pass

    @abstractmethod
    async def get_all_for_resource(self, resource_id: str) -> list[dict[str, Any]]:
        """Get all cooldown entries for a resource."""
        pass


class InMemoryCooldownStorage(CooldownStorage):
    """In-memory storage for cooldown data (for development/testing)."""

    def __init__(self) -> None:
        """Initialize in-memory storage."""
        self._data: dict[str, dict[str, Any]] = {}
        self._expiry: dict[str, datetime] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> dict[str, Any] | None:
        """Get cooldown data for a key."""
        async with self._lock:
            if key not in self._data:
                return None

            # Check expiry
            if key in self._expiry and datetime.now(timezone.utc) > self._expiry[key]:
                del self._data[key]
                del self._expiry[key]
                return None

            return self._data.get(key)

    async def set(self, key: str, data: dict[str, Any], ttl: int) -> None:
        """Set cooldown data with TTL in seconds."""
        async with self._lock:
            self._data[key] = data
            self._expiry[key] = datetime.now(timezone.utc) + timedelta(seconds=ttl)

    async def delete(self, key: str) -> None:
        """Delete cooldown data for a key."""
        async with self._lock:
            self._data.pop(key, None)
            self._expiry.pop(key, None)

    async def get_all_for_resource(self, resource_id: str) -> list[dict[str, Any]]:
        """Get all cooldown entries for a resource."""
        results = []
        async with self._lock:
            now = datetime.now(timezone.utc)
            keys_to_delete = []

            for key, data in self._data.items():
                # Check if this key is for the given resource
                if key.startswith(f"cooldown:{resource_id}:"):
                    # Check expiry
                    if key in self._expiry and now > self._expiry[key]:
                        keys_to_delete.append(key)
                    else:
                        results.append(data)

            # Clean up expired keys
            for key in keys_to_delete:
                del self._data[key]
                del self._expiry[key]

        return results


class RedisCooldownStorage(CooldownStorage):
    """Redis-based storage for cooldown data."""

    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        db: int = 0,
        password: str | None = None,
        key_prefix: str = "incident-agent:cooldown",
    ) -> None:
        """Initialize Redis storage.

        Args:
            host: Redis host
            port: Redis port
            db: Redis database number
            password: Redis password
            key_prefix: Prefix for all keys
        """
        self.host = host
        self.port = port
        self.db = db
        self.password = password
        self.key_prefix = key_prefix
        self._redis: Any = None

    async def _get_client(self) -> Any:
        """Get or create Redis client."""
        if self._redis is None:
            try:
                import redis.asyncio as redis

                self._redis = redis.Redis(
                    host=self.host,
                    port=self.port,
                    db=self.db,
                    password=self.password,
                    decode_responses=True,
                )
            except ImportError:
                raise ImportError(
                    "redis package is required for RedisCooldownStorage. "
                    "Install with: pip install redis"
                )
        return self._redis

    def _make_key(self, key: str) -> str:
        """Create full Redis key with prefix."""
        return f"{self.key_prefix}:{key}"

    async def get(self, key: str) -> dict[str, Any] | None:
        """Get cooldown data for a key."""
        client = await self._get_client()
        full_key = self._make_key(key)
        data = await client.get(full_key)
        if data:
            return json.loads(data)
        return None

    async def set(self, key: str, data: dict[str, Any], ttl: int) -> None:
        """Set cooldown data with TTL in seconds."""
        client = await self._get_client()
        full_key = self._make_key(key)
        await client.setex(full_key, ttl, json.dumps(data))

    async def delete(self, key: str) -> None:
        """Delete cooldown data for a key."""
        client = await self._get_client()
        full_key = self._make_key(key)
        await client.delete(full_key)

    async def get_all_for_resource(self, resource_id: str) -> list[dict[str, Any]]:
        """Get all cooldown entries for a resource."""
        client = await self._get_client()
        pattern = self._make_key(f"cooldown:{resource_id}:*")
        results = []

        async for key in client.scan_iter(match=pattern):
            data = await client.get(key)
            if data:
                results.append(json.loads(data))

        return results

    async def close(self) -> None:
        """Close Redis connection."""
        if self._redis:
            await self._redis.close()
            self._redis = None


class CooldownManager:
    """Manages cooldown periods for remediation actions."""

    def __init__(
        self,
        storage: CooldownStorage | None = None,
        cooldowns: dict[str, int] | None = None,
    ) -> None:
        """Initialize CooldownManager.

        Args:
            storage: Storage backend for cooldown data
            cooldowns: Custom cooldown periods (action_type -> seconds)
        """
        self.storage = storage or InMemoryCooldownStorage()
        self.cooldowns = {**DEFAULT_COOLDOWNS, **(cooldowns or {})}
        self.logger = logger.bind(component="cooldown_manager")

    def _make_key(self, resource_id: str, action_type: str) -> str:
        """Create a unique key for resource+action combination."""
        return f"cooldown:{resource_id}:{action_type}"

    def _get_cooldown_seconds(self, action_type: str) -> int:
        """Get cooldown period for an action type."""
        return self.cooldowns.get(action_type, 300)  # Default 5 minutes

    async def is_in_cooldown(self, resource_id: str, action_type: str) -> bool:
        """Check if an action is in cooldown for a resource.

        Args:
            resource_id: Unique identifier for the resource (e.g., namespace/deployment)
            action_type: Type of action (e.g., restart_pod, scale_deployment)

        Returns:
            True if action is in cooldown, False otherwise
        """
        key = self._make_key(resource_id, action_type)
        data = await self.storage.get(key)

        if data is None:
            return False

        # Double-check expiry time
        expires_at = datetime.fromisoformat(data["expires_at"])
        if datetime.now(timezone.utc) >= expires_at:
            await self.storage.delete(key)
            return False

        self.logger.debug(
            "Action in cooldown",
            resource_id=resource_id,
            action_type=action_type,
            expires_at=expires_at.isoformat(),
        )
        return True

    async def get_cooldown_info(
        self, resource_id: str, action_type: str
    ) -> dict[str, Any] | None:
        """Get detailed cooldown information.

        Args:
            resource_id: Unique identifier for the resource
            action_type: Type of action

        Returns:
            Cooldown info dict or None if not in cooldown
        """
        key = self._make_key(resource_id, action_type)
        data = await self.storage.get(key)

        if data is None:
            return None

        expires_at = datetime.fromisoformat(data["expires_at"])
        now = datetime.now(timezone.utc)

        if now >= expires_at:
            await self.storage.delete(key)
            return None

        remaining_seconds = (expires_at - now).total_seconds()
        return {
            **data,
            "remaining_seconds": remaining_seconds,
        }

    async def start_cooldown(
        self,
        resource_id: str,
        action_type: str,
        incident_id: str | None = None,
        custom_duration: int | None = None,
    ) -> datetime:
        """Start a cooldown period for an action.

        Args:
            resource_id: Unique identifier for the resource
            action_type: Type of action
            incident_id: Associated incident ID
            custom_duration: Custom cooldown duration in seconds

        Returns:
            Datetime when cooldown expires
        """
        duration = custom_duration or self._get_cooldown_seconds(action_type)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=duration)

        key = self._make_key(resource_id, action_type)
        data = {
            "resource_id": resource_id,
            "action_type": action_type,
            "incident_id": incident_id,
            "started_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
            "duration_seconds": duration,
        }

        await self.storage.set(key, data, duration)

        self.logger.info(
            "Started cooldown",
            resource_id=resource_id,
            action_type=action_type,
            duration_seconds=duration,
            expires_at=expires_at.isoformat(),
        )

        return expires_at

    async def clear_cooldown(self, resource_id: str, action_type: str) -> bool:
        """Clear a cooldown period (for manual override).

        Args:
            resource_id: Unique identifier for the resource
            action_type: Type of action

        Returns:
            True if cooldown was cleared, False if not found
        """
        key = self._make_key(resource_id, action_type)
        data = await self.storage.get(key)

        if data is None:
            return False

        await self.storage.delete(key)

        self.logger.info(
            "Cleared cooldown",
            resource_id=resource_id,
            action_type=action_type,
        )

        return True

    async def get_resource_history(self, resource_id: str) -> list[dict[str, Any]]:
        """Get all active cooldowns for a resource.

        Args:
            resource_id: Unique identifier for the resource

        Returns:
            List of active cooldown entries
        """
        return await self.storage.get_all_for_resource(resource_id)

    async def can_execute(self, resource_id: str, action_type: str) -> tuple[bool, str]:
        """Check if an action can be executed (not in cooldown).

        Args:
            resource_id: Unique identifier for the resource
            action_type: Type of action

        Returns:
            Tuple of (can_execute, reason)
        """
        if await self.is_in_cooldown(resource_id, action_type):
            info = await self.get_cooldown_info(resource_id, action_type)
            if info:
                remaining = int(info.get("remaining_seconds", 0))
                return (
                    False,
                    f"Action '{action_type}' is in cooldown for resource '{resource_id}'. "
                    f"Remaining: {remaining} seconds.",
                )
        return True, "Action allowed"
