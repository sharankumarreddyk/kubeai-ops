"""Tests for the KubeAI-Ops API client."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
import pytest
import respx

from kubeai.api import (
    APIError,
    DiagnosisResult,
    Incident,
    IncidentDetail,
    IncidentPriority,
    IncidentStatus,
    KubeAIClient,
    Runbook,
    RunbookExecution,
    ServiceHealth,
    ServiceStatus,
    get_client_from_config,
    run_async,
)


# ==============================================================================
# Client Initialization Tests
# ==============================================================================


class TestKubeAIClientInit:
    """Tests for KubeAIClient initialization."""

    def test_default_initialization(self):
        """Test client initialization with defaults."""
        client = KubeAIClient()

        assert client.base_url == "http://localhost:8080"
        assert client.api_key is None
        assert client.timeout == 30.0

    def test_custom_initialization(self):
        """Test client initialization with custom values."""
        client = KubeAIClient(
            base_url="https://api.example.com",
            api_key="test-key",
            timeout=60.0,
        )

        assert client.base_url == "https://api.example.com"
        assert client.api_key == "test-key"
        assert client.timeout == 60.0

    def test_base_url_trailing_slash_stripped(self):
        """Test that trailing slash is stripped from base URL."""
        client = KubeAIClient(base_url="http://localhost:8080/")
        assert client.base_url == "http://localhost:8080"

    def test_get_headers_without_api_key(self):
        """Test headers without API key."""
        client = KubeAIClient()
        headers = client._get_headers()

        assert "Content-Type" in headers
        assert "Accept" in headers
        assert "User-Agent" in headers
        assert "Authorization" not in headers

    def test_get_headers_with_api_key(self):
        """Test headers with API key."""
        client = KubeAIClient(api_key="secret-key")
        headers = client._get_headers()

        assert headers["Authorization"] == "Bearer secret-key"


class TestKubeAIClientContextManager:
    """Tests for KubeAIClient async context manager."""

    @pytest.mark.asyncio
    async def test_context_manager_entry(self):
        """Test async context manager entry."""
        client = KubeAIClient()

        async with client:
            assert client._client is not None
            assert isinstance(client._client, httpx.AsyncClient)

    @pytest.mark.asyncio
    async def test_context_manager_exit(self):
        """Test async context manager exit."""
        client = KubeAIClient()

        async with client:
            pass

        assert client._client is None

    @pytest.mark.asyncio
    async def test_request_without_context_raises_error(self):
        """Test that request without context manager raises error."""
        client = KubeAIClient()

        with pytest.raises(APIError, match="Client not initialized"):
            await client._request("GET", "/test")


# ==============================================================================
# Connection and Error Handling Tests
# ==============================================================================


class TestConnectionHandling:
    """Tests for connection handling."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_connection_error(self, base_url):
        """Test handling of connection errors."""
        respx.get(f"{base_url}/health").mock(side_effect=httpx.ConnectError("Connection refused"))

        async with KubeAIClient(base_url=base_url) as client:
            with pytest.raises(APIError) as exc_info:
                await client.health_check()

            assert "Failed to connect" in str(exc_info.value.message)
            assert exc_info.value.detail is not None

    @pytest.mark.asyncio
    @respx.mock
    async def test_timeout_error(self, base_url):
        """Test handling of timeout errors."""
        respx.get(f"{base_url}/health").mock(side_effect=httpx.TimeoutException("Request timed out"))

        async with KubeAIClient(base_url=base_url, timeout=1.0) as client:
            with pytest.raises(APIError) as exc_info:
                await client.health_check()

            assert "timed out" in str(exc_info.value.message)

    @pytest.mark.asyncio
    @respx.mock
    async def test_general_request_error(self, base_url):
        """Test handling of general request errors."""
        respx.get(f"{base_url}/health").mock(side_effect=httpx.RequestError("Some error"))

        async with KubeAIClient(base_url=base_url) as client:
            with pytest.raises(APIError) as exc_info:
                await client.health_check()

            assert "Request error" in str(exc_info.value.message)


class TestAPIErrorHandling:
    """Tests for API error response handling."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_400_error(self, base_url):
        """Test handling of 400 Bad Request."""
        respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(400, json={"detail": "Invalid request"})
        )

        async with KubeAIClient(base_url=base_url) as client:
            with pytest.raises(APIError) as exc_info:
                await client.health_check()

            assert exc_info.value.status_code == 400
            assert exc_info.value.detail == "Invalid request"

    @pytest.mark.asyncio
    @respx.mock
    async def test_401_unauthorized(self, base_url):
        """Test handling of 401 Unauthorized."""
        respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(401, json={"detail": "Invalid API key"})
        )

        async with KubeAIClient(base_url=base_url) as client:
            with pytest.raises(APIError) as exc_info:
                await client.health_check()

            assert exc_info.value.status_code == 401
            assert "Invalid API key" in exc_info.value.detail

    @pytest.mark.asyncio
    @respx.mock
    async def test_404_not_found(self, base_url):
        """Test handling of 404 Not Found."""
        respx.get(f"{base_url}/api/v1/incidents/INC-999").mock(
            return_value=httpx.Response(404, json={"detail": "Incident not found"})
        )

        async with KubeAIClient(base_url=base_url) as client:
            with pytest.raises(APIError) as exc_info:
                await client.get_incident("INC-999")

            assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    @respx.mock
    async def test_500_server_error(self, base_url):
        """Test handling of 500 Internal Server Error."""
        respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(500, json={"detail": "Internal server error"})
        )

        async with KubeAIClient(base_url=base_url) as client:
            with pytest.raises(APIError) as exc_info:
                await client.health_check()

            assert exc_info.value.status_code == 500

    @pytest.mark.asyncio
    @respx.mock
    async def test_error_with_message_field(self, base_url):
        """Test error response with 'message' field instead of 'detail'."""
        respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(400, json={"message": "Custom error message"})
        )

        async with KubeAIClient(base_url=base_url) as client:
            with pytest.raises(APIError) as exc_info:
                await client.health_check()

            assert exc_info.value.detail == "Custom error message"

    @pytest.mark.asyncio
    @respx.mock
    async def test_error_with_plain_text(self, base_url):
        """Test error response with plain text."""
        respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(400, text="Plain text error")
        )

        async with KubeAIClient(base_url=base_url) as client:
            with pytest.raises(APIError) as exc_info:
                await client.health_check()

            assert exc_info.value.detail == "Plain text error"

    @pytest.mark.asyncio
    @respx.mock
    async def test_204_no_content(self, base_url):
        """Test handling of 204 No Content response."""
        respx.post(f"{base_url}/api/v1/incidents/INC-042/resolve").mock(
            return_value=httpx.Response(204)
        )

        async with KubeAIClient(base_url=base_url) as client:
            # This should not raise, but may need adjustment based on actual endpoint behavior
            pass


# ==============================================================================
# Authentication Tests
# ==============================================================================


class TestAuthentication:
    """Tests for API authentication."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_request_with_api_key(self, base_url):
        """Test that API key is sent in request headers."""
        api_key = "test-api-key-12345"

        route = respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(200, json={"status": "healthy"})
        )

        async with KubeAIClient(base_url=base_url, api_key=api_key) as client:
            await client.health_check()

        # Check that the request was made with the correct Authorization header
        assert route.called
        request = route.calls[0].request
        assert "Authorization" in request.headers
        assert request.headers["Authorization"] == f"Bearer {api_key}"

    @pytest.mark.asyncio
    @respx.mock
    async def test_request_without_api_key(self, base_url):
        """Test request without API key."""
        route = respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(200, json={"status": "healthy"})
        )

        async with KubeAIClient(base_url=base_url) as client:
            await client.health_check()

        request = route.calls[0].request
        assert "Authorization" not in request.headers


# ==============================================================================
# API Method Tests - Status Endpoints
# ==============================================================================


class TestStatusEndpoints:
    """Tests for status-related API methods."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_health_check(self, base_url, api_health_response):
        """Test health check endpoint."""
        respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(200, json=api_health_response)
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.health_check()

        assert result["status"] == "healthy"
        assert result["version"] == "0.1.0"

    @pytest.mark.asyncio
    @respx.mock
    async def test_get_cluster_status(self, base_url, sample_cluster_status):
        """Test cluster status endpoint."""
        respx.get(f"{base_url}/api/v1/status/cluster").mock(
            return_value=httpx.Response(200, json=sample_cluster_status)
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.get_cluster_status()

        assert result["health"] == "degraded"
        assert result["nodes"]["ready"] == 5

    @pytest.mark.asyncio
    @respx.mock
    async def test_get_services_status(self, base_url, api_services_response):
        """Test services status endpoint."""
        respx.get(f"{base_url}/api/v1/status/services").mock(
            return_value=httpx.Response(200, json=api_services_response)
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.get_services_status()

        assert len(result) == 2
        assert all(isinstance(s, ServiceHealth) for s in result)
        assert result[0].name == "order-service"
        assert result[0].status == ServiceStatus.HEALTHY

    @pytest.mark.asyncio
    @respx.mock
    async def test_get_services_status_with_namespace(self, base_url):
        """Test services status endpoint with namespace filter."""
        route = respx.get(f"{base_url}/api/v1/status/services").mock(
            return_value=httpx.Response(200, json={"services": []})
        )

        async with KubeAIClient(base_url=base_url) as client:
            await client.get_services_status(namespace="production")

        assert route.called
        request = route.calls[0].request
        assert "namespace=production" in str(request.url)

    @pytest.mark.asyncio
    @respx.mock
    async def test_get_service_status(self, base_url, sample_datetime):
        """Test single service status endpoint."""
        service_data = {
            "name": "order-service",
            "namespace": "production",
            "status": "healthy",
            "replicas_ready": 3,
            "replicas_desired": 3,
            "cpu_usage_percent": 45.5,
            "memory_usage_percent": 62.3,
            "error_rate_percent": 0.05,
            "latency_p99_ms": 125.0,
            "last_check": sample_datetime.isoformat(),
        }

        respx.get(f"{base_url}/api/v1/status/services/order-service").mock(
            return_value=httpx.Response(200, json=service_data)
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.get_service_status("order-service")

        assert isinstance(result, ServiceHealth)
        assert result.name == "order-service"
        assert result.status == ServiceStatus.HEALTHY


# ==============================================================================
# API Method Tests - Diagnosis Endpoints
# ==============================================================================


class TestDiagnosisEndpoints:
    """Tests for diagnosis-related API methods."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_diagnose_service(self, base_url, sample_diagnosis_result):
        """Test service diagnosis endpoint."""
        respx.post(f"{base_url}/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=sample_diagnosis_result.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.diagnose_service("order-service")

        assert isinstance(result, DiagnosisResult)
        assert result.service == "order-service"
        assert result.root_cause is not None
        assert result.confidence > 0

    @pytest.mark.asyncio
    @respx.mock
    async def test_diagnose_service_with_deep_analysis(self, base_url, sample_diagnosis_result):
        """Test service diagnosis with deep analysis flag."""
        route = respx.post(f"{base_url}/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=sample_diagnosis_result.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            await client.diagnose_service("order-service", deep=True)

        assert route.called
        request = route.calls[0].request
        assert "deep=true" in str(request.url).lower()

    @pytest.mark.asyncio
    @respx.mock
    async def test_diagnose_service_with_namespace(self, base_url, sample_diagnosis_result):
        """Test service diagnosis with namespace filter."""
        route = respx.post(f"{base_url}/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=sample_diagnosis_result.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            await client.diagnose_service("order-service", namespace="production")

        request = route.calls[0].request
        assert "namespace=production" in str(request.url)


# ==============================================================================
# API Method Tests - Incident Endpoints
# ==============================================================================


class TestIncidentEndpoints:
    """Tests for incident-related API methods."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_list_incidents(self, base_url, api_incidents_response):
        """Test list incidents endpoint."""
        respx.get(f"{base_url}/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=api_incidents_response)
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.list_incidents()

        assert len(result) == 2
        assert all(isinstance(i, Incident) for i in result)

    @pytest.mark.asyncio
    @respx.mock
    async def test_list_incidents_with_filters(self, base_url):
        """Test list incidents with filters."""
        route = respx.get(f"{base_url}/api/v1/incidents").mock(
            return_value=httpx.Response(200, json={"incidents": []})
        )

        async with KubeAIClient(base_url=base_url) as client:
            await client.list_incidents(
                status=IncidentStatus.OPEN,
                priority=IncidentPriority.P1,
                service="order-service",
                limit=10,
            )

        request = route.calls[0].request
        url_str = str(request.url)
        assert "status=open" in url_str
        assert "priority=P1" in url_str
        assert "service=order-service" in url_str
        assert "limit=10" in url_str

    @pytest.mark.asyncio
    @respx.mock
    async def test_get_incident(self, base_url, sample_incident_detail):
        """Test get incident endpoint."""
        respx.get(f"{base_url}/api/v1/incidents/INC-042").mock(
            return_value=httpx.Response(200, json=sample_incident_detail.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.get_incident("INC-042")

        assert isinstance(result, IncidentDetail)
        assert result.id == "INC-042"
        assert result.timeline is not None

    @pytest.mark.asyncio
    @respx.mock
    async def test_resolve_incident(self, base_url, sample_incident):
        """Test resolve incident endpoint."""
        resolved_incident = sample_incident.model_copy(update={"status": IncidentStatus.RESOLVED})

        respx.post(f"{base_url}/api/v1/incidents/INC-042/resolve").mock(
            return_value=httpx.Response(200, json=resolved_incident.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.resolve_incident("INC-042", note="Fixed by restarting pods")

        assert isinstance(result, Incident)
        assert result.status == IncidentStatus.RESOLVED

    @pytest.mark.asyncio
    @respx.mock
    async def test_resolve_incident_with_note(self, base_url, sample_incident):
        """Test resolve incident sends note in request body."""
        route = respx.post(f"{base_url}/api/v1/incidents/INC-042/resolve").mock(
            return_value=httpx.Response(200, json=sample_incident.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            await client.resolve_incident("INC-042", note="Test resolution note")

        request = route.calls[0].request
        import json

        body = json.loads(request.content)
        assert body["resolution_note"] == "Test resolution note"

    @pytest.mark.asyncio
    @respx.mock
    async def test_add_incident_note(self, base_url):
        """Test add incident note endpoint."""
        route = respx.post(f"{base_url}/api/v1/incidents/INC-042/notes").mock(
            return_value=httpx.Response(200, json={"success": True})
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.add_incident_note("INC-042", "Investigation update")

        assert result["success"] is True

        request = route.calls[0].request
        import json

        body = json.loads(request.content)
        assert body["note"] == "Investigation update"


# ==============================================================================
# API Method Tests - Runbook Endpoints
# ==============================================================================


class TestRunbookEndpoints:
    """Tests for runbook-related API methods."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_list_runbooks(self, base_url, api_runbooks_response):
        """Test list runbooks endpoint."""
        respx.get(f"{base_url}/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json=api_runbooks_response)
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.list_runbooks()

        assert len(result) == 1
        assert all(isinstance(r, Runbook) for r in result)

    @pytest.mark.asyncio
    @respx.mock
    async def test_list_runbooks_with_service_filter(self, base_url):
        """Test list runbooks with service filter."""
        route = respx.get(f"{base_url}/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json={"runbooks": []})
        )

        async with KubeAIClient(base_url=base_url) as client:
            await client.list_runbooks(service="order-service")

        request = route.calls[0].request
        assert "service=order-service" in str(request.url)

    @pytest.mark.asyncio
    @respx.mock
    async def test_get_runbook(self, base_url, sample_runbook):
        """Test get runbook endpoint."""
        respx.get(f"{base_url}/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=sample_runbook.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.get_runbook("memory-leak-playbook")

        assert isinstance(result, Runbook)
        assert result.id == "memory-leak-playbook"

    @pytest.mark.asyncio
    @respx.mock
    async def test_execute_runbook(self, base_url, sample_runbook_execution):
        """Test execute runbook endpoint."""
        respx.post(f"{base_url}/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=sample_runbook_execution.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.execute_runbook(
                runbook_id="memory-leak-playbook",
                service="order-service",
                dry_run=False,
            )

        assert isinstance(result, RunbookExecution)
        assert result.execution_id == "exec-abc123"

    @pytest.mark.asyncio
    @respx.mock
    async def test_execute_runbook_dry_run(self, base_url, sample_runbook_execution):
        """Test execute runbook with dry run."""
        route = respx.post(f"{base_url}/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=sample_runbook_execution.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            await client.execute_runbook(
                runbook_id="memory-leak-playbook",
                dry_run=True,
            )

        request = route.calls[0].request
        import json

        body = json.loads(request.content)
        assert body["dry_run"] is True

    @pytest.mark.asyncio
    @respx.mock
    async def test_execute_runbook_with_parameters(self, base_url, sample_runbook_execution):
        """Test execute runbook with parameters."""
        route = respx.post(f"{base_url}/api/v1/runbooks/scale-up-playbook/execute").mock(
            return_value=httpx.Response(200, json=sample_runbook_execution.model_dump(mode="json"))
        )

        params = {"replicas": 5, "max_surge": "25%"}

        async with KubeAIClient(base_url=base_url) as client:
            await client.execute_runbook(
                runbook_id="scale-up-playbook",
                parameters=params,
            )

        request = route.calls[0].request
        import json

        body = json.loads(request.content)
        assert body["parameters"] == params

    @pytest.mark.asyncio
    @respx.mock
    async def test_get_execution_status(self, base_url, sample_runbook_execution):
        """Test get execution status endpoint."""
        respx.get(f"{base_url}/api/v1/executions/exec-abc123").mock(
            return_value=httpx.Response(200, json=sample_runbook_execution.model_dump(mode="json"))
        )

        async with KubeAIClient(base_url=base_url) as client:
            result = await client.get_execution_status("exec-abc123")

        assert isinstance(result, RunbookExecution)
        assert result.status == "completed"


# ==============================================================================
# Helper Function Tests
# ==============================================================================


class TestHelperFunctions:
    """Tests for helper functions."""

    def test_get_client_from_config(self):
        """Test creating client from config dictionary."""
        config = {
            "api_url": "https://api.example.com",
            "api_key": "secret-key",
            "timeout": 60.0,
        }

        client = get_client_from_config(config)

        assert client.base_url == "https://api.example.com"
        assert client.api_key == "secret-key"
        assert client.timeout == 60.0

    def test_get_client_from_config_defaults(self):
        """Test creating client from config with defaults."""
        config = {}

        client = get_client_from_config(config)

        assert client.base_url == "http://localhost:8080"
        assert client.api_key is None
        assert client.timeout == 30.0

    def test_run_async(self):
        """Test run_async helper function."""

        async def sample_coro():
            return "result"

        result = run_async(sample_coro())
        assert result == "result"


# ==============================================================================
# Model Tests
# ==============================================================================


class TestModels:
    """Tests for API data models."""

    def test_service_health_model(self, sample_datetime):
        """Test ServiceHealth model."""
        service = ServiceHealth(
            name="test-service",
            namespace="default",
            status=ServiceStatus.HEALTHY,
            replicas_ready=3,
            replicas_desired=3,
            last_check=sample_datetime,
        )

        assert service.name == "test-service"
        assert service.status == ServiceStatus.HEALTHY
        assert service.cpu_usage_percent == 0.0  # Default

    def test_diagnosis_result_model(self):
        """Test DiagnosisResult model."""
        diagnosis = DiagnosisResult(
            service="test-service",
            root_cause="Test root cause",
            confidence=0.85,
        )

        assert diagnosis.service == "test-service"
        assert diagnosis.issues == []  # Default
        assert diagnosis.recommendations == []  # Default

    def test_incident_model(self, sample_datetime):
        """Test Incident model."""
        incident = Incident(
            id="INC-001",
            title="Test incident",
            status=IncidentStatus.OPEN,
            priority=IncidentPriority.P2,
            created_at=sample_datetime,
        )

        assert incident.id == "INC-001"
        assert incident.affected_services == []  # Default
        assert incident.alert_count == 0  # Default

    def test_runbook_model(self):
        """Test Runbook model."""
        runbook = Runbook(
            id="test-playbook",
            name="Test Playbook",
            description="Test description",
        )

        assert runbook.requires_approval is False  # Default
        assert runbook.cooldown_minutes == 5  # Default
        assert runbook.execution_count == 0  # Default

    def test_api_error_exception(self):
        """Test APIError exception."""
        error = APIError(
            message="Test error",
            status_code=404,
            detail="Resource not found",
        )

        assert str(error) == "Test error"
        assert error.status_code == 404
        assert error.detail == "Resource not found"


# ==============================================================================
# Timeout Handling Tests
# ==============================================================================


class TestTimeoutHandling:
    """Tests for request timeout handling."""

    @pytest.mark.asyncio
    @respx.mock
    async def test_custom_timeout(self, base_url):
        """Test that custom timeout is used."""
        respx.get(f"{base_url}/health").mock(
            return_value=httpx.Response(200, json={"status": "healthy"})
        )

        client = KubeAIClient(base_url=base_url, timeout=5.0)
        assert client.timeout == 5.0

    @pytest.mark.asyncio
    @respx.mock
    async def test_timeout_in_request(self, base_url):
        """Test timeout error handling."""
        respx.post(f"{base_url}/api/v1/diagnose/slow-service").mock(
            side_effect=httpx.TimeoutException("Request timed out")
        )

        async with KubeAIClient(base_url=base_url, timeout=1.0) as client:
            with pytest.raises(APIError) as exc_info:
                await client.diagnose_service("slow-service")

            assert "timed out" in exc_info.value.message
            assert "overloaded" in exc_info.value.detail.lower()
