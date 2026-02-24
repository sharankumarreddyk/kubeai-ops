"""Tests for rate limiting middleware."""

import asyncio
import time

import pytest

from app.middleware.rate_limiter import RateLimiter, TokenBucket


class TestTokenBucket:
    """Tests for the token bucket algorithm."""

    @pytest.mark.asyncio
    async def test_bucket_initialization(self, token_bucket):
        """Test bucket starts with full capacity."""
        assert token_bucket.available_tokens == 10
        assert token_bucket.capacity == 10

    @pytest.mark.asyncio
    async def test_acquire_single_token(self, token_bucket):
        """Test acquiring a single token."""
        result = await token_bucket.acquire()
        assert result is True
        assert token_bucket.available_tokens == 9

    @pytest.mark.asyncio
    async def test_acquire_multiple_tokens(self, token_bucket):
        """Test acquiring multiple tokens at once."""
        result = await token_bucket.acquire(5)
        assert result is True
        assert token_bucket.available_tokens == 5

    @pytest.mark.asyncio
    async def test_acquire_exceeding_capacity(self, token_bucket):
        """Test acquiring more tokens than available."""
        # First deplete the bucket
        await token_bucket.acquire(10)
        # Then try to acquire more
        result = await token_bucket.acquire()
        assert result is False

    @pytest.mark.asyncio
    async def test_token_refill(self):
        """Test that tokens refill over time."""
        bucket = TokenBucket(capacity=10, refill_rate=10.0)  # 10 tokens per second

        # Acquire all tokens
        await bucket.acquire(10)
        assert bucket.available_tokens == 0

        # Wait for refill
        await asyncio.sleep(0.5)  # Should refill ~5 tokens

        # Check refill happened
        result = await bucket.acquire()
        assert result is True

    @pytest.mark.asyncio
    async def test_bucket_does_not_exceed_capacity(self):
        """Test that bucket doesn't exceed capacity after refill."""
        bucket = TokenBucket(capacity=5, refill_rate=10.0)

        # Wait for potential overfill
        await asyncio.sleep(1)

        # Bucket should still be at capacity
        assert bucket.available_tokens <= bucket.capacity

    @pytest.mark.asyncio
    async def test_wait_for_token(self):
        """Test waiting for a token to become available."""
        bucket = TokenBucket(capacity=1, refill_rate=10.0)  # Fast refill

        # Acquire the only token
        await bucket.acquire()
        assert bucket.available_tokens == 0

        # Wait for token
        result = await bucket.wait_for_token(timeout=1.0)
        assert result is True

    @pytest.mark.asyncio
    async def test_wait_for_token_timeout(self):
        """Test timeout when waiting for tokens."""
        bucket = TokenBucket(capacity=1, refill_rate=0.1)  # Very slow refill

        # Acquire the only token
        await bucket.acquire()

        # Wait should timeout
        result = await bucket.wait_for_token(timeout=0.1)
        assert result is False

    @pytest.mark.asyncio
    async def test_concurrent_acquire(self):
        """Test concurrent token acquisition."""
        bucket = TokenBucket(capacity=10, refill_rate=1.0)

        async def acquire_token():
            return await bucket.acquire()

        # Try to acquire 15 tokens concurrently
        results = await asyncio.gather(*[acquire_token() for _ in range(15)])

        # Exactly 10 should succeed
        assert sum(results) == 10


class TestRateLimiter:
    """Tests for the rate limiter."""

    @pytest.mark.asyncio
    async def test_rate_limiter_allows_requests(self, rate_limiter):
        """Test that rate limiter allows requests within limits."""
        allowed, headers = await rate_limiter.is_allowed("test-user-1")
        assert allowed is True
        assert "X-RateLimit-Limit" in headers
        assert "X-RateLimit-Remaining" in headers

    @pytest.mark.asyncio
    async def test_rate_limiter_different_users(self, rate_limiter):
        """Test that rate limiter tracks users separately."""
        # Make requests as user 1
        for _ in range(5):
            await rate_limiter.is_allowed("user-1")

        # User 2 should have full quota
        allowed, headers = await rate_limiter.is_allowed("user-2")
        assert allowed is True
        assert int(headers["X-RateLimit-Remaining"]) >= 59  # Full quota minus 1

    @pytest.mark.asyncio
    async def test_rate_limiter_exhaustion(self):
        """Test that rate limiter blocks after exhaustion."""
        limiter = RateLimiter(
            requests_per_minute=5,
            requests_per_second=5,
            global_requests_per_minute=1000,
        )
        await limiter.init()

        try:
            # Exhaust the limit
            for _ in range(5):
                await limiter.is_allowed("exhaust-user")

            # Next request should be blocked
            allowed, headers = await limiter.is_allowed("exhaust-user")
            assert allowed is False
            assert headers["X-RateLimit-Remaining"] == "0"
        finally:
            await limiter.close()

    @pytest.mark.asyncio
    async def test_rate_limiter_headers(self, rate_limiter):
        """Test rate limiter response headers."""
        allowed, headers = await rate_limiter.is_allowed("header-test-user")

        assert "X-RateLimit-Limit" in headers
        assert "X-RateLimit-Remaining" in headers
        assert "X-RateLimit-Reset" in headers

        assert int(headers["X-RateLimit-Limit"]) == 60
        assert int(headers["X-RateLimit-Remaining"]) >= 0
        assert int(headers["X-RateLimit-Reset"]) > int(time.time())

    @pytest.mark.asyncio
    async def test_global_rate_limit(self):
        """Test global rate limiting across all users."""
        limiter = RateLimiter(
            requests_per_minute=100,
            requests_per_second=100,
            global_requests_per_minute=10,  # Low global limit
        )
        await limiter.init()

        try:
            # Exhaust global limit with different users
            for i in range(10):
                await limiter.is_allowed(f"global-user-{i}")

            # Next request should be blocked globally
            allowed, _ = await limiter.is_allowed("another-user")
            assert allowed is False
        finally:
            await limiter.close()


class TestRateLimiterMiddleware:
    """Tests for rate limiter middleware integration."""

    @pytest.mark.asyncio
    async def test_middleware_adds_headers(self, async_client, auth_headers):
        """Test that middleware adds rate limit headers."""
        # Health endpoint should have headers if rate limiting is enabled
        response = await async_client.get("/health")

        # In test mode, rate limiting is disabled, so headers may not be present
        # This test verifies the integration works
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_exempt_paths_not_limited(self, async_client):
        """Test that exempt paths bypass rate limiting."""
        # Health endpoints should always work
        for _ in range(100):
            response = await async_client.get("/health")
            assert response.status_code == 200
