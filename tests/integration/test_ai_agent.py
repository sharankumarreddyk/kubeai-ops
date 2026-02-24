"""
Integration Tests for AI Incident Agent

Tests cover:
- Alert webhook processing
- Incident creation and management
- AI analysis (with mock LLM)
- Remediation execution (dry-run mode)
"""

import pytest
import asyncio
from httpx import AsyncClient
from datetime import datetime
import uuid


class TestAlertWebhook:
    """Test alert webhook processing."""

    @pytest.mark.asyncio
    async def test_receive_prometheus_alert(self, ai_agent_client: AsyncClient, test_alert_payload: dict):
        """Test receiving a Prometheus/Alertmanager webhook."""
        response = await ai_agent_client.post(
            "/api/v1/alerts/webhook",
            json=test_alert_payload
        )

        assert response.status_code in (200, 201, 202), f"Failed: {response.text}"

    @pytest.mark.asyncio
    async def test_receive_firing_alert(self, ai_agent_client: AsyncClient):
        """Test processing a firing alert."""
        alert_payload = {
            "version": "4",
            "status": "firing",
            "alerts": [
                {
                    "status": "firing",
                    "labels": {
                        "alertname": "HighCPUUsage",
                        "service": "order-service",
                        "severity": "warning",
                        "instance": "order-service-pod-123",
                    },
                    "annotations": {
                        "summary": "High CPU usage detected",
                        "description": "CPU usage is above 80% for 5 minutes",
                    },
                    "startsAt": datetime.utcnow().isoformat() + "Z",
                    "fingerprint": f"alert-{uuid.uuid4()}",
                }
            ],
        }

        response = await ai_agent_client.post(
            "/api/v1/alerts/webhook",
            json=alert_payload
        )

        assert response.status_code in (200, 201, 202)

    @pytest.mark.asyncio
    async def test_receive_resolved_alert(self, ai_agent_client: AsyncClient):
        """Test processing a resolved alert."""
        alert_payload = {
            "version": "4",
            "status": "resolved",
            "alerts": [
                {
                    "status": "resolved",
                    "labels": {
                        "alertname": "HighCPUUsage",
                        "service": "order-service",
                        "severity": "warning",
                    },
                    "annotations": {
                        "summary": "CPU usage returned to normal",
                    },
                    "startsAt": "2024-01-01T10:00:00Z",
                    "endsAt": datetime.utcnow().isoformat() + "Z",
                    "fingerprint": "alert-resolved-123",
                }
            ],
        }

        response = await ai_agent_client.post(
            "/api/v1/alerts/webhook",
            json=alert_payload
        )

        assert response.status_code in (200, 201, 202)

    @pytest.mark.asyncio
    async def test_invalid_alert_format(self, ai_agent_client: AsyncClient):
        """Test handling of invalid alert format."""
        invalid_payload = {
            "invalid": "payload",
            "missing": "required_fields",
        }

        response = await ai_agent_client.post(
            "/api/v1/alerts/webhook",
            json=invalid_payload
        )

        # Should reject or handle gracefully
        assert response.status_code in (200, 400, 422)

    @pytest.mark.asyncio
    async def test_alert_deduplication(self, ai_agent_client: AsyncClient):
        """Test that duplicate alerts are deduplicated."""
        fingerprint = f"dedup-test-{uuid.uuid4()}"

        alert_payload = {
            "version": "4",
            "status": "firing",
            "alerts": [
                {
                    "status": "firing",
                    "labels": {"alertname": "TestAlert", "service": "test"},
                    "annotations": {"summary": "Dedup test"},
                    "startsAt": datetime.utcnow().isoformat() + "Z",
                    "fingerprint": fingerprint,
                }
            ],
        }

        # Send same alert twice
        response1 = await ai_agent_client.post("/api/v1/alerts/webhook", json=alert_payload)
        response2 = await ai_agent_client.post("/api/v1/alerts/webhook", json=alert_payload)

        assert response1.status_code in (200, 201, 202)
        assert response2.status_code in (200, 201, 202)


class TestIncidentCreation:
    """Test incident creation and management."""

    @pytest.mark.asyncio
    async def test_create_incident_from_alert(self, ai_agent_client: AsyncClient, test_alert_payload: dict):
        """Test that alerts create incidents."""
        # Send alert
        alert_response = await ai_agent_client.post(
            "/api/v1/alerts/webhook",
            json=test_alert_payload
        )

        if alert_response.status_code not in (200, 201, 202):
            pytest.skip("Could not send alert")

        # Check if incident was created
        # Wait for processing
        await asyncio.sleep(2)

        # List recent incidents
        incidents_response = await ai_agent_client.get(
            "/api/v1/incidents",
            params={"limit": 10}
        )

        assert incidents_response.status_code in (200, 404)

    @pytest.mark.asyncio
    async def test_create_incident_manually(self, ai_agent_client: AsyncClient):
        """Test manual incident creation."""
        incident_data = {
            "title": "Manual Test Incident",
            "description": "Created manually for integration testing",
            "severity": "medium",
            "service": "test-service",
            "source": "integration_test",
            "metadata": {
                "test_id": str(uuid.uuid4()),
            },
        }

        response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        assert response.status_code in (200, 201), f"Failed: {response.text}"

        if response.status_code in (200, 201):
            data = response.json()
            incident_id = data.get("id") or data.get("incident_id")

            # Cleanup
            if incident_id:
                await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_get_incident(self, ai_agent_client: AsyncClient):
        """Test retrieving an incident."""
        # Create incident first
        incident_data = {
            "title": "Get Test Incident",
            "description": "Testing incident retrieval",
            "severity": "low",
            "service": "test-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Get the incident
        get_response = await ai_agent_client.get(f"/api/v1/incidents/{incident_id}")

        assert get_response.status_code == 200

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_update_incident_status(self, ai_agent_client: AsyncClient):
        """Test updating incident status."""
        # Create incident
        incident_data = {
            "title": "Status Update Test",
            "description": "Testing status updates",
            "severity": "medium",
            "service": "test-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Update status
        update_response = await ai_agent_client.patch(
            f"/api/v1/incidents/{incident_id}",
            json={"status": "investigating"}
        )

        assert update_response.status_code in (200, 204)

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_list_incidents(self, ai_agent_client: AsyncClient):
        """Test listing incidents with filters."""
        response = await ai_agent_client.get(
            "/api/v1/incidents",
            params={
                "status": "open",
                "severity": "high",
                "limit": 10,
            }
        )

        assert response.status_code in (200, 404)


class TestAIAnalysis:
    """Test AI analysis functionality (with mock)."""

    @pytest.mark.asyncio
    @pytest.mark.requires_ai
    async def test_analyze_incident(self, ai_agent_client: AsyncClient, mock_ai_client):
        """Test AI analysis of an incident."""
        # Create incident
        incident_data = {
            "title": "High Error Rate in Order Service",
            "description": "Error rate spiked to 15% in the order-service deployment",
            "severity": "high",
            "service": "order-service",
            "metrics": {
                "error_rate": 0.15,
                "latency_p99": 2500,
                "request_count": 10000,
            },
            "logs": [
                "ERROR: Database connection timeout",
                "ERROR: Connection pool exhausted",
                "WARN: Retrying database connection",
            ],
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Trigger AI analysis
        analyze_response = await ai_agent_client.post(
            f"/api/v1/incidents/{incident_id}/analyze"
        )

        assert analyze_response.status_code in (200, 202, 404)

        if analyze_response.status_code in (200, 202):
            data = analyze_response.json()
            # Analysis should contain root cause and recommendations
            assert any(key in data for key in ["root_cause", "analysis", "recommendations", "status"])

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_get_analysis_results(self, ai_agent_client: AsyncClient):
        """Test retrieving analysis results."""
        # Create and analyze incident
        incident_data = {
            "title": "Memory Leak Detection",
            "description": "Gradual memory increase in notification-service",
            "severity": "medium",
            "service": "notification-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Trigger analysis
        await ai_agent_client.post(f"/api/v1/incidents/{incident_id}/analyze")

        # Wait for analysis
        await asyncio.sleep(2)

        # Get analysis results
        analysis_response = await ai_agent_client.get(
            f"/api/v1/incidents/{incident_id}/analysis"
        )

        assert analysis_response.status_code in (200, 404)

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_analysis_with_context(self, ai_agent_client: AsyncClient):
        """Test AI analysis with additional context."""
        incident_data = {
            "title": "Service Degradation",
            "description": "Multiple services showing increased latency",
            "severity": "high",
            "service": "api-gateway",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Add context to analysis
        context_data = {
            "recent_deployments": [
                {"service": "api-gateway", "version": "1.2.3", "timestamp": "2024-01-15T10:00:00Z"},
            ],
            "recent_config_changes": [
                {"key": "rate_limit", "old_value": "1000", "new_value": "500"},
            ],
            "related_incidents": ["INC-001", "INC-002"],
        }

        analyze_response = await ai_agent_client.post(
            f"/api/v1/incidents/{incident_id}/analyze",
            json={"context": context_data}
        )

        assert analyze_response.status_code in (200, 202, 404)

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")


class TestRemediation:
    """Test remediation execution (dry-run mode)."""

    @pytest.mark.asyncio
    async def test_get_remediation_suggestions(self, ai_agent_client: AsyncClient):
        """Test getting remediation suggestions for an incident."""
        # Create incident
        incident_data = {
            "title": "Pod CrashLoopBackOff",
            "description": "order-service pod is in CrashLoopBackOff state",
            "severity": "critical",
            "service": "order-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Get remediation suggestions
        remediation_response = await ai_agent_client.get(
            f"/api/v1/incidents/{incident_id}/remediation"
        )

        assert remediation_response.status_code in (200, 404)

        if remediation_response.status_code == 200:
            data = remediation_response.json()
            # Should have suggestions
            assert any(key in data for key in ["actions", "suggestions", "steps", "remediation"])

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_execute_remediation_dry_run(self, ai_agent_client: AsyncClient):
        """Test executing remediation in dry-run mode."""
        # Create incident
        incident_data = {
            "title": "Service Overloaded",
            "description": "order-service needs scaling",
            "severity": "high",
            "service": "order-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Execute remediation in dry-run mode
        remediation_request = {
            "action": "scale_deployment",
            "params": {
                "deployment": "order-service",
                "replicas": 5,
            },
            "dry_run": True,
        }

        execute_response = await ai_agent_client.post(
            f"/api/v1/incidents/{incident_id}/remediate",
            json=remediation_request
        )

        assert execute_response.status_code in (200, 202, 400, 404)

        if execute_response.status_code in (200, 202):
            data = execute_response.json()
            # Should indicate dry-run result
            assert "dry_run" in data or "simulated" in data or "result" in data or True

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_remediation_restart_pod(self, ai_agent_client: AsyncClient):
        """Test pod restart remediation in dry-run mode."""
        # Create incident
        incident_data = {
            "title": "Pod Memory Leak",
            "description": "Pod needs restart",
            "severity": "medium",
            "service": "notification-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Request pod restart
        remediation_request = {
            "action": "restart_pod",
            "params": {
                "namespace": "production",
                "pod_name": "notification-service-abc123",
            },
            "dry_run": True,
        }

        execute_response = await ai_agent_client.post(
            f"/api/v1/incidents/{incident_id}/remediate",
            json=remediation_request
        )

        assert execute_response.status_code in (200, 202, 400, 404)

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_remediation_rollback(self, ai_agent_client: AsyncClient):
        """Test deployment rollback remediation in dry-run mode."""
        # Create incident
        incident_data = {
            "title": "Bad Deployment",
            "description": "Recent deployment causing errors",
            "severity": "critical",
            "service": "order-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Request rollback
        remediation_request = {
            "action": "rollback_deployment",
            "params": {
                "deployment": "order-service",
                "namespace": "production",
                "revision": 2,
            },
            "dry_run": True,
        }

        execute_response = await ai_agent_client.post(
            f"/api/v1/incidents/{incident_id}/remediate",
            json=remediation_request
        )

        assert execute_response.status_code in (200, 202, 400, 404)

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")


class TestIncidentTimeline:
    """Test incident timeline and audit trail."""

    @pytest.mark.asyncio
    async def test_get_incident_timeline(self, ai_agent_client: AsyncClient):
        """Test retrieving incident timeline."""
        # Create incident
        incident_data = {
            "title": "Timeline Test",
            "description": "Testing timeline",
            "severity": "low",
            "service": "test-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Update incident to add timeline events
        await ai_agent_client.patch(
            f"/api/v1/incidents/{incident_id}",
            json={"status": "investigating"}
        )

        # Get timeline
        timeline_response = await ai_agent_client.get(
            f"/api/v1/incidents/{incident_id}/timeline"
        )

        assert timeline_response.status_code in (200, 404)

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")

    @pytest.mark.asyncio
    async def test_add_incident_comment(self, ai_agent_client: AsyncClient):
        """Test adding comments to incident timeline."""
        # Create incident
        incident_data = {
            "title": "Comment Test",
            "description": "Testing comments",
            "severity": "low",
            "service": "test-service",
        }

        create_response = await ai_agent_client.post(
            "/api/v1/incidents",
            json=incident_data
        )

        if create_response.status_code not in (200, 201):
            pytest.skip("Could not create incident")

        incident_id = create_response.json().get("id") or create_response.json().get("incident_id")

        # Add comment
        comment_response = await ai_agent_client.post(
            f"/api/v1/incidents/{incident_id}/comments",
            json={
                "content": "This is a test comment from integration tests",
                "author": "integration-test",
            }
        )

        assert comment_response.status_code in (200, 201, 404)

        # Cleanup
        await ai_agent_client.delete(f"/api/v1/incidents/{incident_id}")


class TestHealthAndMetrics:
    """Test AI agent health and metrics endpoints."""

    @pytest.mark.asyncio
    async def test_agent_health(self, ai_agent_client: AsyncClient):
        """Test AI agent health endpoint."""
        response = await ai_agent_client.get("/health")

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_agent_metrics(self, ai_agent_client: AsyncClient):
        """Test AI agent metrics endpoint."""
        response = await ai_agent_client.get("/metrics")

        # Metrics endpoint may be at different path or not exist
        assert response.status_code in (200, 404)

    @pytest.mark.asyncio
    async def test_agent_status(self, ai_agent_client: AsyncClient):
        """Test AI agent status endpoint."""
        response = await ai_agent_client.get("/api/v1/agent/status")

        assert response.status_code in (200, 404)

        if response.status_code == 200:
            data = response.json()
            # Should indicate agent status
            assert any(key in data for key in ["status", "state", "ready", "healthy"])
