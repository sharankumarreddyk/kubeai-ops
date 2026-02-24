"""Circuit breaker middleware for fault tolerance."""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class CircuitState(str, Enum):
    """Circuit breaker states."""

    CLOSED = "closed"  # Normal operation
    OPEN = "open"  # Failing, reject requests
    HALF_OPEN = "half_open"  # Testing if service recovered


@dataclass
class CircuitBreaker:
    """Circuit breaker implementation."""

    name: str
    failure_threshold: int = 5
    recovery_timeout: int = 30  # seconds
    half_open_requests: int = 3

    # Internal state
    state: CircuitState = field(default=CircuitState.CLOSED)
    failure_count: int = field(default=0)
    success_count: int = field(default=0)
    last_failure_time: Optional[float] = field(default=None)
    half_open_successes: int = field(default=0)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def call(self, func: Callable, *args, **kwargs):
        """Execute a function with circuit breaker protection.

        Args:
            func: Async function to execute.
            *args: Function arguments.
            **kwargs: Function keyword arguments.

        Returns:
            The function result.

        Raises:
            CircuitBreakerOpenError: If circuit is open.
            Exception: If the function raises an exception.
        """
        async with self.lock:
            if not await self._can_execute():
                raise CircuitBreakerOpenError(
                    f"Circuit breaker '{self.name}' is open"
                )

        try:
            result = await func(*args, **kwargs)
            await self._record_success()
            return result
        except Exception as e:
            await self._record_failure()
            raise

    async def _can_execute(self) -> bool:
        """Check if we can execute a request."""
        if self.state == CircuitState.CLOSED:
            return True

        if self.state == CircuitState.OPEN:
            # Check if recovery timeout has passed
            if self.last_failure_time:
                elapsed = time.monotonic() - self.last_failure_time
                if elapsed >= self.recovery_timeout:
                    logger.info(
                        f"Circuit breaker '{self.name}' transitioning to half-open"
                    )
                    self.state = CircuitState.HALF_OPEN
                    self.half_open_successes = 0
                    return True
            return False

        if self.state == CircuitState.HALF_OPEN:
            # Allow limited requests in half-open state
            return True

        return False

    async def _record_success(self) -> None:
        """Record a successful call."""
        async with self.lock:
            self.success_count += 1

            if self.state == CircuitState.HALF_OPEN:
                self.half_open_successes += 1
                if self.half_open_successes >= self.half_open_requests:
                    logger.info(f"Circuit breaker '{self.name}' closing (recovered)")
                    self.state = CircuitState.CLOSED
                    self.failure_count = 0
                    self.half_open_successes = 0

    async def _record_failure(self) -> None:
        """Record a failed call."""
        async with self.lock:
            self.failure_count += 1
            self.last_failure_time = time.monotonic()

            if self.state == CircuitState.HALF_OPEN:
                logger.warning(f"Circuit breaker '{self.name}' re-opening (failure in half-open)")
                self.state = CircuitState.OPEN
                self.half_open_successes = 0
            elif self.failure_count >= self.failure_threshold:
                logger.warning(
                    f"Circuit breaker '{self.name}' opening "
                    f"(failures: {self.failure_count})"
                )
                self.state = CircuitState.OPEN

    async def reset(self) -> None:
        """Reset the circuit breaker to closed state."""
        async with self.lock:
            self.state = CircuitState.CLOSED
            self.failure_count = 0
            self.success_count = 0
            self.last_failure_time = None
            self.half_open_successes = 0
            logger.info(f"Circuit breaker '{self.name}' reset")

    def get_stats(self) -> dict:
        """Get circuit breaker statistics."""
        return {
            "name": self.name,
            "state": self.state.value,
            "failure_count": self.failure_count,
            "success_count": self.success_count,
            "failure_threshold": self.failure_threshold,
            "recovery_timeout": self.recovery_timeout,
        }


class CircuitBreakerOpenError(Exception):
    """Raised when circuit breaker is open."""

    pass


class CircuitBreakerRegistry:
    """Registry for managing multiple circuit breakers."""

    def __init__(self):
        """Initialize the registry."""
        self._breakers: dict[str, CircuitBreaker] = {}
        self._lock = asyncio.Lock()

    async def get_or_create(
        self,
        name: str,
        failure_threshold: int = 5,
        recovery_timeout: int = 30,
        half_open_requests: int = 3,
    ) -> CircuitBreaker:
        """Get or create a circuit breaker by name."""
        async with self._lock:
            if name not in self._breakers:
                self._breakers[name] = CircuitBreaker(
                    name=name,
                    failure_threshold=failure_threshold,
                    recovery_timeout=recovery_timeout,
                    half_open_requests=half_open_requests,
                )
            return self._breakers[name]

    def get(self, name: str) -> Optional[CircuitBreaker]:
        """Get a circuit breaker by name."""
        return self._breakers.get(name)

    def get_all_stats(self) -> list[dict]:
        """Get statistics for all circuit breakers."""
        return [cb.get_stats() for cb in self._breakers.values()]

    async def reset_all(self) -> None:
        """Reset all circuit breakers."""
        for cb in self._breakers.values():
            await cb.reset()


# Global registry
_registry = CircuitBreakerRegistry()


def get_circuit_breaker_registry() -> CircuitBreakerRegistry:
    """Get the global circuit breaker registry."""
    return _registry


class CircuitBreakerMiddleware(BaseHTTPMiddleware):
    """Middleware for circuit breaker pattern based on upstream service."""

    # Service path mappings
    SERVICE_PATHS = {
        "/api/v1/orders": "order-service",
        "/api/v1/notifications": "notification-service",
    }

    def __init__(
        self,
        app,
        registry: Optional[CircuitBreakerRegistry] = None,
        settings: Optional[Settings] = None,
    ):
        """Initialize the middleware."""
        super().__init__(app)
        self.settings = settings or get_settings()
        self.registry = registry or get_circuit_breaker_registry()

    async def dispatch(self, request: Request, call_next):
        """Process the request with circuit breaker protection."""
        # Skip if circuit breaker is disabled
        if not self.settings.circuit_breaker_enabled:
            return await call_next(request)

        # Find the service for this path
        service_name = self._get_service_name(request.url.path)
        if not service_name:
            return await call_next(request)

        # Get or create circuit breaker for the service
        cb = await self.registry.get_or_create(
            name=service_name,
            failure_threshold=self.settings.circuit_breaker_failure_threshold,
            recovery_timeout=self.settings.circuit_breaker_recovery_timeout,
            half_open_requests=self.settings.circuit_breaker_half_open_requests,
        )

        # Check circuit state
        try:
            async with cb.lock:
                if not await cb._can_execute():
                    return JSONResponse(
                        status_code=503,
                        content={
                            "error": "service_unavailable",
                            "message": f"Service '{service_name}' is temporarily unavailable",
                            "circuit_state": cb.state.value,
                        },
                        headers={"Retry-After": str(cb.recovery_timeout)},
                    )
        except Exception:
            pass

        # Execute the request
        try:
            response = await call_next(request)

            # Record result based on response status
            if response.status_code >= 500:
                await cb._record_failure()
            else:
                await cb._record_success()

            # Add circuit breaker headers
            response.headers["X-Circuit-Breaker-State"] = cb.state.value

            return response

        except Exception as e:
            await cb._record_failure()
            raise

    def _get_service_name(self, path: str) -> Optional[str]:
        """Get the service name for a path."""
        for prefix, service in self.SERVICE_PATHS.items():
            if path.startswith(prefix):
                return service
        return None


def circuit_breaker(
    name: str,
    failure_threshold: int = 5,
    recovery_timeout: int = 30,
) -> Callable:
    """Decorator for adding circuit breaker to individual functions.

    Usage:
        @circuit_breaker("external-api", failure_threshold=3)
        async def call_external_api():
            async with httpx.AsyncClient() as client:
                return await client.get("https://api.example.com")
    """
    registry = get_circuit_breaker_registry()

    def decorator(func: Callable) -> Callable:
        async def wrapper(*args, **kwargs):
            cb = await registry.get_or_create(
                name=name,
                failure_threshold=failure_threshold,
                recovery_timeout=recovery_timeout,
            )
            return await cb.call(func, *args, **kwargs)

        return wrapper

    return decorator
