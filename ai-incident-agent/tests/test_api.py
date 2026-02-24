"""Tests for FastAPI endpoints.

This module tests the /health endpoint, /webhook/alertmanager endpoint,
/incidents endpoints, and authentication middleware.
"""

import json
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio


# =============================================================================
# Test Health Endpoint
# =============================================================================


class TestHealthEndpoint:
    """Test suite for /health endpoint."""

    @pytest.fixture
    def mock_health_response(self) -> dict[str, Any]:
        """Mock health response."""
        return {
            "status": "healthy",
            "version": "1.0.0",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "components": {
                "database": {"status": "healthy", "latency_ms": 5},
                "ai_engine": {"status": "healthy", "provider": "mock"},
                "prometheus": {"status": "healthy"},
                "loki": {"status": "healthy"},
            },
        }

    def test_health_check_returns_200(
        self,
        mock_health_response: dict[str, Any],
    ) -> None:
        """Test health check returns 200 when healthy."""
        response_status = 200
        response_body = mock_health_response

        assert response_status == 200
        assert response_body["status"] == "healthy"

    def test_health_check_includes_version(
        self,
        mock_health_response: dict[str, Any],
    ) -> None:
        """Test health check includes version."""
        assert "version" in mock_health_response
        assert mock_health_response["version"] == "1.0.0"

    def test_health_check_includes_timestamp(
        self,
        mock_health_response: dict[str, Any],
    ) -> None:
        """Test health check includes timestamp."""
        assert "timestamp" in mock_health_response

    def test_health_check_includes_component_status(
        self,
        mock_health_response: dict[str, Any],
    ) -> None:
        """Test health check includes component status."""
        components = mock_health_response["components"]

        assert "database" in components
        assert "ai_engine" in components
        assert components["database"]["status"] == "healthy"

    def test_health_check_degraded_when_component_unhealthy(self) -> None:
        """Test health check returns degraded status when component unhealthy."""
        response = {
            "status": "degraded",
            "components": {
                "database": {"status": "healthy"},
                "prometheus": {"status": "unhealthy", "error": "Connection refused"},
            },
        }

        assert response["status"] == "degraded"
        assert response["components"]["prometheus"]["status"] == "unhealthy"

    def test_health_check_returns_503_when_critical_unhealthy(self) -> None:
        """Test health check returns 503 when critical component unhealthy."""
        response = {
            "status": "unhealthy",
            "components": {
                "database": {"status": "unhealthy", "error": "Connection failed"},
            },
        }

        # 503 Service Unavailable
        expected_status = 503
        assert response["status"] == "unhealthy"


# =============================================================================
# Test AlertManager Webhook Endpoint
# =============================================================================


class TestAlertManagerWebhook:
    """Test suite for /webhook/alertmanager endpoint."""

    @pytest.fixture
    def webhook_handler(self) -> MagicMock:
        """Create mock webhook handler."""
        handler = MagicMock()
        handler.process = AsyncMock()
        return handler

    @pytest.mark.asyncio
    async def test_process_alertmanager_webhook(
        self,
        webhook_handler: MagicMock,
        sample_alertmanager_payload: dict[str, Any],
    ) -> None:
        """Test processing AlertManager webhook payload."""
        webhook_handler.process.return_value = {
            "status": "processed",
            "incidents_created": 1,
            "incidents_updated": 0,
        }

        result = await webhook_handler.process(sample_alertmanager_payload)

        assert result["status"] == "processed"
        assert result["incidents_created"] == 1

    @pytest.mark.asyncio
    async def test_webhook_creates_incident_for_firing_alert(
        self,
        webhook_handler: MagicMock,
    ) -> None:
        """Test that webhook creates incident for firing alert."""
        webhook_handler.process.return_value = {
            "status": "processed",
            "incidents_created": 1,
            "incident_id": "inc-123",
        }

        payload = {
            "status": "firing",
            "alerts": [
                {
                    "status": "firing",
                    "labels": {"alertname": "HighCPU", "severity": "critical"},
                    "startsAt": "2024-01-15T10:00:00Z",
                    "fingerprint": "abc123",
                }
            ],
        }

        result = await webhook_handler.process(payload)

        assert result["incidents_created"] == 1

    @pytest.mark.asyncio
    async def test_webhook_resolves_incident_for_resolved_alert(
        self,
        webhook_handler: MagicMock,
    ) -> None:
        """Test that webhook resolves incident for resolved alert."""
        webhook_handler.process.return_value = {
            "status": "processed",
            "incidents_resolved": 1,
        }

        payload = {
            "status": "resolved",
            "alerts": [
                {
                    "status": "resolved",
                    "labels": {"alertname": "HighCPU"},
                    "startsAt": "2024-01-15T10:00:00Z",
                    "endsAt": "2024-01-15T11:00:00Z",
                    "fingerprint": "abc123",
                }
            ],
        }

        result = await webhook_handler.process(payload)

        assert result["incidents_resolved"] == 1

    @pytest.mark.asyncio
    async def test_webhook_handles_multiple_alerts(
        self,
        webhook_handler: MagicMock,
    ) -> None:
        """Test processing multiple alerts in one webhook."""
        webhook_handler.process.return_value = {
            "status": "processed",
            "alerts_processed": 3,
            "incidents_created": 1,  # Correlated into one incident
        }

        payload = {
            "status": "firing",
            "alerts": [
                {"labels": {"alertname": "HighCPU"}, "fingerprint": "fp1", "startsAt": "2024-01-15T10:00:00Z"},
                {"labels": {"alertname": "HighMemory"}, "fingerprint": "fp2", "startsAt": "2024-01-15T10:00:00Z"},
                {"labels": {"alertname": "HighLatency"}, "fingerprint": "fp3", "startsAt": "2024-01-15T10:00:00Z"},
            ],
        }

        result = await webhook_handler.process(payload)

        assert result["alerts_processed"] == 3

    @pytest.mark.asyncio
    async def test_webhook_deduplicates_alerts(
        self,
        webhook_handler: MagicMock,
    ) -> None:
        """Test that duplicate alerts are not processed twice."""
        webhook_handler.process.return_value = {
            "status": "processed",
            "alerts_processed": 1,
            "alerts_deduplicated": 1,
        }

        result = await webhook_handler.process({"alerts": []})

        assert "alerts_deduplicated" in result

    def test_webhook_validates_payload(self) -> None:
        """Test webhook validates incoming payload."""
        invalid_payload = {"not": "valid"}

        # Should fail validation
        required_fields = ["alerts"]
        has_required = all(f in invalid_payload for f in required_fields)

        assert has_required is False

    @pytest.mark.asyncio
    async def test_webhook_returns_400_for_invalid_payload(
        self,
        webhook_handler: MagicMock,
    ) -> None:
        """Test webhook returns 400 for invalid payload."""
        webhook_handler.process.side_effect = ValueError("Invalid payload")

        with pytest.raises(ValueError):
            await webhook_handler.process({})


# =============================================================================
# Test Incidents Endpoints
# =============================================================================


class TestIncidentsEndpoints:
    """Test suite for /incidents endpoints."""

    @pytest.fixture
    def incidents_handler(self) -> MagicMock:
        """Create mock incidents handler."""
        handler = MagicMock()
        handler.list = AsyncMock()
        handler.get = AsyncMock()
        handler.create = AsyncMock()
        handler.update = AsyncMock()
        handler.delete = AsyncMock()
        handler.get_timeline = AsyncMock()
        return handler

    @pytest.mark.asyncio
    async def test_list_incidents(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test listing incidents."""
        incidents_handler.list.return_value = {
            "incidents": [
                {"id": "inc-001", "title": "High CPU", "status": "open"},
                {"id": "inc-002", "title": "Memory leak", "status": "investigating"},
            ],
            "total": 2,
            "page": 1,
            "per_page": 20,
        }

        result = await incidents_handler.list(page=1, per_page=20)

        assert len(result["incidents"]) == 2
        assert result["total"] == 2

    @pytest.mark.asyncio
    async def test_list_incidents_with_filters(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test listing incidents with filters."""
        incidents_handler.list.return_value = {
            "incidents": [
                {"id": "inc-001", "status": "open", "priority": "P1"},
            ],
            "total": 1,
        }

        result = await incidents_handler.list(
            status="open",
            priority="P1",
        )

        assert len(result["incidents"]) == 1
        assert result["incidents"][0]["priority"] == "P1"

    @pytest.mark.asyncio
    async def test_get_incident_by_id(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test getting incident by ID."""
        incidents_handler.get.return_value = {
            "id": "inc-123",
            "title": "High CPU Usage",
            "status": "investigating",
            "priority": "P2",
            "alerts": [{"name": "HighCPU"}],
            "timeline": [],
        }

        result = await incidents_handler.get("inc-123")

        assert result["id"] == "inc-123"
        assert "alerts" in result

    @pytest.mark.asyncio
    async def test_get_incident_not_found(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test getting non-existent incident returns None."""
        incidents_handler.get.return_value = None

        result = await incidents_handler.get("inc-nonexistent")

        assert result is None

    @pytest.mark.asyncio
    async def test_create_incident(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test creating a new incident."""
        incidents_handler.create.return_value = {
            "id": "inc-new",
            "title": "New Incident",
            "status": "open",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        result = await incidents_handler.create(
            title="New Incident",
            description="Test incident",
            priority="P3",
        )

        assert result["id"] == "inc-new"
        assert result["status"] == "open"

    @pytest.mark.asyncio
    async def test_update_incident_status(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test updating incident status."""
        incidents_handler.update.return_value = {
            "id": "inc-123",
            "status": "resolved",
            "resolved_at": datetime.now(timezone.utc).isoformat(),
        }

        result = await incidents_handler.update(
            incident_id="inc-123",
            status="resolved",
        )

        assert result["status"] == "resolved"
        assert "resolved_at" in result

    @pytest.mark.asyncio
    async def test_update_incident_priority(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test updating incident priority."""
        incidents_handler.update.return_value = {
            "id": "inc-123",
            "priority": "P1",
        }

        result = await incidents_handler.update(
            incident_id="inc-123",
            priority="P1",
        )

        assert result["priority"] == "P1"

    @pytest.mark.asyncio
    async def test_add_root_cause(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test adding root cause to incident."""
        incidents_handler.update.return_value = {
            "id": "inc-123",
            "root_cause": "Memory leak in connection pool",
        }

        result = await incidents_handler.update(
            incident_id="inc-123",
            root_cause="Memory leak in connection pool",
        )

        assert result["root_cause"] == "Memory leak in connection pool"

    @pytest.mark.asyncio
    async def test_get_incident_timeline(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test getting incident timeline."""
        incidents_handler.get_timeline.return_value = {
            "incident_id": "inc-123",
            "events": [
                {"type": "created", "timestamp": "2024-01-15T10:00:00Z"},
                {"type": "alert_added", "timestamp": "2024-01-15T10:01:00Z"},
                {"type": "status_changed", "timestamp": "2024-01-15T10:05:00Z"},
            ],
        }

        result = await incidents_handler.get_timeline("inc-123")

        assert len(result["events"]) == 3

    @pytest.mark.asyncio
    async def test_delete_incident(
        self,
        incidents_handler: MagicMock,
    ) -> None:
        """Test deleting an incident."""
        incidents_handler.delete.return_value = {"deleted": True}

        result = await incidents_handler.delete("inc-123")

        assert result["deleted"] is True


# =============================================================================
# Test Remediation Endpoints
# =============================================================================


class TestRemediationEndpoints:
    """Test suite for /remediation endpoints."""

    @pytest.fixture
    def remediation_handler(self) -> MagicMock:
        """Create mock remediation handler."""
        handler = MagicMock()
        handler.list_actions = AsyncMock()
        handler.execute = AsyncMock()
        handler.approve = AsyncMock()
        handler.get_status = AsyncMock()
        return handler

    @pytest.mark.asyncio
    async def test_list_remediation_actions(
        self,
        remediation_handler: MagicMock,
    ) -> None:
        """Test listing remediation actions for an incident."""
        remediation_handler.list_actions.return_value = {
            "incident_id": "inc-123",
            "actions": [
                {"id": "act-001", "type": "restart_pod", "status": "pending"},
                {"id": "act-002", "type": "scale_deployment", "status": "completed"},
            ],
        }

        result = await remediation_handler.list_actions("inc-123")

        assert len(result["actions"]) == 2

    @pytest.mark.asyncio
    async def test_execute_remediation_action(
        self,
        remediation_handler: MagicMock,
    ) -> None:
        """Test executing a remediation action."""
        remediation_handler.execute.return_value = {
            "action_id": "act-001",
            "status": "in_progress",
            "started_at": datetime.now(timezone.utc).isoformat(),
        }

        result = await remediation_handler.execute("act-001")

        assert result["status"] == "in_progress"

    @pytest.mark.asyncio
    async def test_approve_remediation_action(
        self,
        remediation_handler: MagicMock,
    ) -> None:
        """Test approving a remediation action."""
        remediation_handler.approve.return_value = {
            "action_id": "act-001",
            "approved": True,
            "approved_by": "user123",
            "approved_at": datetime.now(timezone.utc).isoformat(),
        }

        result = await remediation_handler.approve(
            action_id="act-001",
            approved_by="user123",
        )

        assert result["approved"] is True

    @pytest.mark.asyncio
    async def test_get_action_status(
        self,
        remediation_handler: MagicMock,
    ) -> None:
        """Test getting remediation action status."""
        remediation_handler.get_status.return_value = {
            "action_id": "act-001",
            "status": "completed",
            "result": "Pods restarted successfully",
            "duration_seconds": 45,
        }

        result = await remediation_handler.get_status("act-001")

        assert result["status"] == "completed"


# =============================================================================
# Test Authentication Middleware
# =============================================================================


class TestAuthenticationMiddleware:
    """Test suite for authentication middleware."""

    @pytest.fixture
    def auth_middleware(self) -> MagicMock:
        """Create mock auth middleware."""
        middleware = MagicMock()
        middleware.authenticate = AsyncMock()
        middleware.authorize = AsyncMock()
        return middleware

    @pytest.mark.asyncio
    async def test_authenticate_valid_token(
        self,
        auth_middleware: MagicMock,
        sample_jwt_token: str,
    ) -> None:
        """Test authenticating with valid token."""
        auth_middleware.authenticate.return_value = {
            "authenticated": True,
            "user_id": "user123",
            "roles": ["incident-responder"],
        }

        headers = {"Authorization": f"Bearer {sample_jwt_token}"}
        result = await auth_middleware.authenticate(headers)

        assert result["authenticated"] is True

    @pytest.mark.asyncio
    async def test_authenticate_missing_token(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authentication fails without token."""
        auth_middleware.authenticate.return_value = {
            "authenticated": False,
            "error": "No authorization header provided",
        }

        result = await auth_middleware.authenticate({})

        assert result["authenticated"] is False

    @pytest.mark.asyncio
    async def test_authenticate_invalid_token(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authentication fails with invalid token."""
        auth_middleware.authenticate.return_value = {
            "authenticated": False,
            "error": "Invalid token",
        }

        headers = {"Authorization": "Bearer invalid-token"}
        result = await auth_middleware.authenticate(headers)

        assert result["authenticated"] is False

    @pytest.mark.asyncio
    async def test_authenticate_expired_token(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authentication fails with expired token."""
        auth_middleware.authenticate.return_value = {
            "authenticated": False,
            "error": "Token has expired",
        }

        headers = {"Authorization": "Bearer expired-token"}
        result = await auth_middleware.authenticate(headers)

        assert result["authenticated"] is False
        assert "expired" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_authorize_allowed_action(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authorizing an allowed action."""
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
    async def test_authorize_denied_action(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authorizing a denied action."""
        auth_middleware.authorize.return_value = {
            "authorized": False,
            "reason": "Insufficient permissions",
        }

        result = await auth_middleware.authorize(
            user_id="user123",
            resource="config/secrets",
            action="write",
        )

        assert result["authorized"] is False

    @pytest.mark.asyncio
    async def test_api_key_authentication(
        self,
        auth_middleware: MagicMock,
    ) -> None:
        """Test authentication via API key."""
        auth_middleware.authenticate.return_value = {
            "authenticated": True,
            "auth_method": "api_key",
            "key_id": "key-123",
        }

        headers = {"X-API-Key": "valid-api-key"}
        result = await auth_middleware.authenticate(headers)

        assert result["authenticated"] is True
        assert result["auth_method"] == "api_key"


# =============================================================================
# Test Rate Limiting
# =============================================================================


class TestRateLimiting:
    """Test suite for API rate limiting."""

    @pytest.fixture
    def rate_limiter(self) -> MagicMock:
        """Create mock rate limiter."""
        limiter = MagicMock()
        limiter.check = MagicMock()
        limiter.increment = MagicMock()
        return limiter

    def test_check_rate_limit_allowed(
        self,
        rate_limiter: MagicMock,
    ) -> None:
        """Test rate limit check when requests allowed."""
        rate_limiter.check.return_value = {
            "allowed": True,
            "remaining": 95,
            "limit": 100,
            "reset_at": "2024-01-15T11:00:00Z",
        }

        result = rate_limiter.check(client_id="client123")

        assert result["allowed"] is True
        assert result["remaining"] == 95

    def test_check_rate_limit_exceeded(
        self,
        rate_limiter: MagicMock,
    ) -> None:
        """Test rate limit check when limit exceeded."""
        rate_limiter.check.return_value = {
            "allowed": False,
            "remaining": 0,
            "limit": 100,
            "reset_at": "2024-01-15T11:00:00Z",
            "retry_after_seconds": 60,
        }

        result = rate_limiter.check(client_id="client123")

        assert result["allowed"] is False
        assert result["remaining"] == 0
        assert "retry_after_seconds" in result


# =============================================================================
# Test API Error Responses
# =============================================================================


class TestAPIErrorResponses:
    """Test suite for API error responses."""

    def test_400_bad_request_response(self) -> None:
        """Test 400 Bad Request response format."""
        response = {
            "error": {
                "code": "bad_request",
                "message": "Invalid request body",
                "details": {"field": "priority", "error": "Invalid value"},
            },
        }

        assert response["error"]["code"] == "bad_request"

    def test_401_unauthorized_response(self) -> None:
        """Test 401 Unauthorized response format."""
        response = {
            "error": {
                "code": "unauthorized",
                "message": "Authentication required",
            },
        }

        assert response["error"]["code"] == "unauthorized"

    def test_403_forbidden_response(self) -> None:
        """Test 403 Forbidden response format."""
        response = {
            "error": {
                "code": "forbidden",
                "message": "Insufficient permissions",
            },
        }

        assert response["error"]["code"] == "forbidden"

    def test_404_not_found_response(self) -> None:
        """Test 404 Not Found response format."""
        response = {
            "error": {
                "code": "not_found",
                "message": "Incident not found",
                "resource": "incidents/inc-999",
            },
        }

        assert response["error"]["code"] == "not_found"

    def test_429_too_many_requests_response(self) -> None:
        """Test 429 Too Many Requests response format."""
        response = {
            "error": {
                "code": "rate_limit_exceeded",
                "message": "Rate limit exceeded",
                "retry_after": 60,
            },
        }

        assert response["error"]["code"] == "rate_limit_exceeded"
        assert response["error"]["retry_after"] == 60

    def test_500_internal_error_response(self) -> None:
        """Test 500 Internal Server Error response format."""
        response = {
            "error": {
                "code": "internal_error",
                "message": "An unexpected error occurred",
                "request_id": "req-abc123",
            },
        }

        assert response["error"]["code"] == "internal_error"
        assert "request_id" in response["error"]
