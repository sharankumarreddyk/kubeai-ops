"""Rate limiting middleware using token bucket algorithm."""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class TokenBucket:
    """Token bucket implementation for rate limiting."""

    capacity: int  # Maximum tokens
    refill_rate: float  # Tokens added per second
    tokens: float = field(init=False)
    last_refill: float = field(init=False)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def __post_init__(self):
        """Initialize token count and timestamp."""
        self.tokens = float(self.capacity)
        self.last_refill = time.monotonic()

    async def acquire(self, tokens: int = 1) -> bool:
        """Try to acquire tokens from the bucket.

        Args:
            tokens: Number of tokens to acquire.

        Returns:
            True if tokens were acquired, False otherwise.
        """
        async with self.lock:
            self._refill()

            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            return False

    def _refill(self) -> None:
        """Refill tokens based on elapsed time."""
        now = time.monotonic()
        elapsed = now - self.last_refill
        tokens_to_add = elapsed * self.refill_rate
        self.tokens = min(self.capacity, self.tokens + tokens_to_add)
        self.last_refill = now

    @property
    def available_tokens(self) -> int:
        """Get the current number of available tokens."""
        return int(self.tokens)

    async def wait_for_token(self, timeout: float = 5.0) -> bool:
        """Wait for a token to become available.

        Args:
            timeout: Maximum time to wait in seconds.

        Returns:
            True if token was acquired, False on timeout.
        """
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            if await self.acquire():
                return True
            # Wait a bit before retrying
            wait_time = min(0.1, 1.0 / self.refill_rate)
            await asyncio.sleep(wait_time)
        return False


class RateLimiter:
    """Rate limiter with per-user and global limits."""

    def __init__(
        self,
        requests_per_minute: int = 60,
        requests_per_second: int = 10,
        global_requests_per_minute: int = 10000,
        redis_url: Optional[str] = None,
    ):
        """Initialize the rate limiter.

        Args:
            requests_per_minute: Max requests per minute per user.
            requests_per_second: Max requests per second per user.
            global_requests_per_minute: Global rate limit per minute.
            redis_url: Redis URL for distributed rate limiting.
        """
        self.requests_per_minute = requests_per_minute
        self.requests_per_second = requests_per_second
        self.global_requests_per_minute = global_requests_per_minute
        self.redis_url = redis_url

        # In-memory buckets (fallback when Redis is not available)
        self._user_buckets: dict[str, TokenBucket] = {}
        self._global_bucket = TokenBucket(
            capacity=global_requests_per_minute,
            refill_rate=global_requests_per_minute / 60.0,
        )

        # Redis client (optional)
        self._redis = None
        self._use_redis = False

        # Cleanup task
        self._cleanup_task: Optional[asyncio.Task] = None

    async def init(self) -> None:
        """Initialize the rate limiter (connect to Redis if configured)."""
        if self.redis_url:
            try:
                import redis.asyncio as redis

                self._redis = redis.from_url(
                    self.redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                )
                # Test connection
                await self._redis.ping()
                self._use_redis = True
                logger.info("Rate limiter connected to Redis")
            except Exception as e:
                logger.warning(f"Failed to connect to Redis, using in-memory: {e}")
                self._use_redis = False

        # Start cleanup task for in-memory buckets
        if not self._use_redis:
            self._cleanup_task = asyncio.create_task(self._cleanup_buckets())

    async def close(self) -> None:
        """Close the rate limiter."""
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass

        if self._redis:
            await self._redis.close()

    async def is_allowed(self, identifier: str) -> tuple[bool, dict]:
        """Check if a request is allowed.

        Args:
            identifier: User identifier (e.g., user_id, IP address).

        Returns:
            Tuple of (allowed, headers) where headers contains rate limit info.
        """
        if self._use_redis:
            return await self._check_redis(identifier)
        return await self._check_memory(identifier)

    async def _check_memory(self, identifier: str) -> tuple[bool, dict]:
        """Check rate limit using in-memory buckets."""
        # Check global limit first
        global_allowed = await self._global_bucket.acquire()
        if not global_allowed:
            return False, self._make_headers(
                0, self.global_requests_per_minute, 60
            )

        # Get or create user bucket
        if identifier not in self._user_buckets:
            self._user_buckets[identifier] = TokenBucket(
                capacity=self.requests_per_minute,
                refill_rate=self.requests_per_minute / 60.0,
            )

        bucket = self._user_buckets[identifier]
        allowed = await bucket.acquire()

        headers = self._make_headers(
            bucket.available_tokens,
            self.requests_per_minute,
            60,
        )

        return allowed, headers

    async def _check_redis(self, identifier: str) -> tuple[bool, dict]:
        """Check rate limit using Redis."""
        try:
            pipe = self._redis.pipeline()
            now = time.time()
            window_start = now - 60  # 1-minute window

            # User rate limiting using sliding window
            user_key = f"ratelimit:user:{identifier}"
            pipe.zremrangebyscore(user_key, 0, window_start)
            pipe.zadd(user_key, {str(now): now})
            pipe.zcard(user_key)
            pipe.expire(user_key, 120)

            # Global rate limiting
            global_key = "ratelimit:global"
            pipe.zremrangebyscore(global_key, 0, window_start)
            pipe.zadd(global_key, {f"{identifier}:{now}": now})
            pipe.zcard(global_key)
            pipe.expire(global_key, 120)

            results = await pipe.execute()

            user_count = results[2]
            global_count = results[6]

            # Check limits
            if global_count > self.global_requests_per_minute:
                return False, self._make_headers(0, self.global_requests_per_minute, 60)

            if user_count > self.requests_per_minute:
                return False, self._make_headers(0, self.requests_per_minute, 60)

            remaining = self.requests_per_minute - user_count
            return True, self._make_headers(remaining, self.requests_per_minute, 60)

        except Exception as e:
            logger.error(f"Redis rate limit check failed: {e}")
            # Fallback to in-memory
            return await self._check_memory(identifier)

    def _make_headers(
        self, remaining: int, limit: int, reset_seconds: int
    ) -> dict[str, str]:
        """Create rate limit headers."""
        return {
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": str(max(0, remaining)),
            "X-RateLimit-Reset": str(int(time.time()) + reset_seconds),
        }

    async def _cleanup_buckets(self) -> None:
        """Periodically clean up old buckets."""
        while True:
            try:
                await asyncio.sleep(300)  # Every 5 minutes

                # Remove buckets that haven't been used recently
                now = time.monotonic()
                stale_threshold = 600  # 10 minutes

                stale_keys = [
                    key
                    for key, bucket in self._user_buckets.items()
                    if now - bucket.last_refill > stale_threshold
                ]

                for key in stale_keys:
                    del self._user_buckets[key]

                if stale_keys:
                    logger.debug(f"Cleaned up {len(stale_keys)} stale rate limit buckets")

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in bucket cleanup: {e}")


class RateLimiterMiddleware(BaseHTTPMiddleware):
    """Middleware for rate limiting requests."""

    # Paths exempt from rate limiting
    EXEMPT_PATHS = {
        "/health",
        "/healthz",
        "/ready",
        "/readiness",
        "/live",
        "/liveness",
        "/metrics",
    }

    def __init__(
        self,
        app,
        rate_limiter: Optional[RateLimiter] = None,
        settings: Optional[Settings] = None,
    ):
        """Initialize the middleware."""
        super().__init__(app)
        self.settings = settings or get_settings()

        if rate_limiter:
            self.rate_limiter = rate_limiter
        else:
            self.rate_limiter = RateLimiter(
                requests_per_minute=self.settings.rate_limit_requests_per_minute,
                requests_per_second=self.settings.rate_limit_requests_per_second,
                global_requests_per_minute=self.settings.rate_limit_global_requests_per_minute,
                redis_url=self.settings.redis_url,
            )

    async def dispatch(self, request: Request, call_next):
        """Process the request with rate limiting."""
        # Skip if rate limiting is disabled
        if not self.settings.rate_limit_enabled:
            return await call_next(request)

        # Skip exempt paths
        if request.url.path in self.EXEMPT_PATHS:
            return await call_next(request)

        # Get identifier (prefer user_id, fall back to IP)
        identifier = self._get_identifier(request)

        # Check rate limit
        allowed, headers = await self.rate_limiter.is_allowed(identifier)

        if not allowed:
            logger.warning(
                f"Rate limit exceeded for {identifier}",
                extra={"path": request.url.path, "method": request.method},
            )
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": "rate_limit_exceeded",
                    "message": "Too many requests. Please slow down.",
                },
                headers=headers,
            )

        # Add rate limit headers to response
        response = await call_next(request)
        for key, value in headers.items():
            response.headers[key] = value

        return response

    def _get_identifier(self, request: Request) -> str:
        """Get the identifier for rate limiting."""
        # Try to get user_id from request state (set by auth middleware)
        if hasattr(request.state, "user"):
            return f"user:{request.state.user.user_id}"

        # Fall back to client IP
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            # Get the first IP in the chain
            return f"ip:{forwarded_for.split(',')[0].strip()}"

        if request.client:
            return f"ip:{request.client.host}"

        return "ip:unknown"


def rate_limit(
    requests_per_minute: int = 60,
    requests_per_second: int = 10,
) -> Callable:
    """Decorator for rate limiting individual endpoints.

    Usage:
        @router.get("/expensive")
        @rate_limit(requests_per_minute=10)
        async def expensive_operation():
            return {"result": "expensive"}
    """
    # Per-endpoint rate limiters
    limiters: dict[str, TokenBucket] = {}

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(request: Request, *args, **kwargs):
            # Get identifier
            identifier = getattr(request.state, "user", None)
            if identifier:
                key = f"{func.__name__}:{identifier.user_id}"
            else:
                key = f"{func.__name__}:{request.client.host if request.client else 'unknown'}"

            # Get or create limiter
            if key not in limiters:
                limiters[key] = TokenBucket(
                    capacity=requests_per_minute,
                    refill_rate=requests_per_minute / 60.0,
                )

            if not await limiters[key].acquire():
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded for this endpoint",
                )

            return await func(request, *args, **kwargs)

        return wrapper

    return decorator
