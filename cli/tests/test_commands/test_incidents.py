"""Tests for the kubeai incidents command."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import respx
from typer.testing import CliRunner

from kubeai.api import APIError, Incident, IncidentDetail, IncidentPriority, IncidentStatus
from kubeai.main import app


# ==============================================================================
# Incidents List Command Tests
# ==============================================================================


class TestIncidentsListCommand:
    """Tests for the incidents list command."""

    @respx.mock
    def test_incidents_list_success(self, cli_runner, sample_datetime):
        """Test successful incidents list command."""
        incidents_response = {
            "incidents": [
                {
                    "id": "INC-042",
                    "title": "High error rate in order-service",
                    "status": "investigating",
                    "priority": "P1",
                    "affected_services": ["order-service", "payment-service"],
                    "created_at": sample_datetime.isoformat(),
                    "updated_at": sample_datetime.isoformat(),
                    "alert_count": 5,
                },
                {
                    "id": "INC-041",
                    "title": "API gateway latency spike",
                    "status": "mitigating",
                    "priority": "P2",
                    "affected_services": ["api-gateway"],
                    "created_at": sample_datetime.isoformat(),
                    "alert_count": 3,
                },
            ]
        }

        respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(app, ["incidents", "list"])

        assert result.exit_code == 0
        assert "INC-042" in result.stdout
        assert "INC-041" in result.stdout
        # Title may be wrapped across lines in table output
        assert "High error" in result.stdout
        assert "P1" in result.stdout

    @respx.mock
    def test_incidents_list_empty(self, cli_runner):
        """Test incidents list with no incidents."""
        respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json={"incidents": []})
        )

        result = cli_runner.invoke(app, ["incidents", "list"])

        assert result.exit_code == 0
        assert "No incidents found" in result.stdout

    @respx.mock
    def test_incidents_list_api_error(self, cli_runner):
        """Test incidents list with API error."""
        respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(500, json={"detail": "Internal server error"})
        )

        result = cli_runner.invoke(app, ["incidents", "list"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout


# ==============================================================================
# Incidents List Status Filter Tests
# ==============================================================================


class TestIncidentsListStatusFilter:
    """Tests for status filtering in incidents list."""

    @respx.mock
    def test_incidents_list_status_open(self, cli_runner, sample_datetime):
        """Test incidents list with status=open filter."""
        incidents_response = {
            "incidents": [
                {
                    "id": "INC-042",
                    "title": "High error rate",
                    "status": "open",
                    "priority": "P1",
                    "affected_services": ["order-service"],
                    "created_at": sample_datetime.isoformat(),
                    "alert_count": 5,
                },
            ]
        }

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(app, ["incidents", "list", "--status", "open"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "status=open" in str(request.url)

    @respx.mock
    def test_incidents_list_status_investigating(self, cli_runner, sample_datetime):
        """Test incidents list with status=investigating filter."""
        incidents_response = {"incidents": []}

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(
            app, ["incidents", "list", "--status", "investigating"]
        )

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "status=investigating" in str(request.url)

    @respx.mock
    def test_incidents_list_status_resolved(self, cli_runner, sample_datetime):
        """Test incidents list with status=resolved filter."""
        incidents_response = {"incidents": []}

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(app, ["incidents", "list", "--status", "resolved"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "status=resolved" in str(request.url)

    @respx.mock
    def test_incidents_list_status_short_flag(self, cli_runner):
        """Test incidents list with -s status flag."""
        incidents_response = {"incidents": []}

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(app, ["incidents", "list", "-s", "open"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "status=open" in str(request.url)

    def test_incidents_list_invalid_status(self, cli_runner):
        """Test incidents list with invalid status."""
        result = cli_runner.invoke(app, ["incidents", "list", "--status", "invalid"])

        assert result.exit_code == 1
        assert "Invalid status" in result.stdout


# ==============================================================================
# Incidents List Priority Filter Tests
# ==============================================================================


class TestIncidentsListPriorityFilter:
    """Tests for priority filtering in incidents list."""

    @respx.mock
    def test_incidents_list_priority_p1(self, cli_runner, sample_datetime):
        """Test incidents list with priority=P1 filter."""
        incidents_response = {
            "incidents": [
                {
                    "id": "INC-042",
                    "title": "Critical incident",
                    "status": "open",
                    "priority": "P1",
                    "affected_services": ["order-service"],
                    "created_at": sample_datetime.isoformat(),
                    "alert_count": 10,
                },
            ]
        }

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(app, ["incidents", "list", "--priority", "P1"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "priority=P1" in str(request.url)

    @respx.mock
    def test_incidents_list_priority_lowercase(self, cli_runner):
        """Test incidents list with lowercase priority."""
        incidents_response = {"incidents": []}

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(app, ["incidents", "list", "--priority", "p2"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "priority=P2" in str(request.url)

    @respx.mock
    def test_incidents_list_priority_short_flag(self, cli_runner):
        """Test incidents list with -P priority flag."""
        incidents_response = {"incidents": []}

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(app, ["incidents", "list", "-P", "P3"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "priority=P3" in str(request.url)

    def test_incidents_list_invalid_priority(self, cli_runner):
        """Test incidents list with invalid priority."""
        result = cli_runner.invoke(app, ["incidents", "list", "--priority", "P5"])

        assert result.exit_code == 1
        assert "Invalid priority" in result.stdout


# ==============================================================================
# Incidents List Service Filter Tests
# ==============================================================================


class TestIncidentsListServiceFilter:
    """Tests for service filtering in incidents list."""

    @respx.mock
    def test_incidents_list_service_filter(self, cli_runner, sample_datetime):
        """Test incidents list with service filter."""
        incidents_response = {
            "incidents": [
                {
                    "id": "INC-042",
                    "title": "Order service issue",
                    "status": "open",
                    "priority": "P1",
                    "affected_services": ["order-service"],
                    "created_at": sample_datetime.isoformat(),
                    "alert_count": 5,
                },
            ]
        }

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(
            app, ["incidents", "list", "--service", "order-service"]
        )

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "service=order-service" in str(request.url)


# ==============================================================================
# Incidents List Combined Filters Tests
# ==============================================================================


class TestIncidentsListCombinedFilters:
    """Tests for combined filtering in incidents list."""

    @respx.mock
    def test_incidents_list_all_filters(self, cli_runner, sample_datetime):
        """Test incidents list with all filters combined."""
        incidents_response = {"incidents": []}

        route = respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(
            app,
            [
                "incidents",
                "list",
                "--status",
                "open",
                "--priority",
                "P1",
                "--service",
                "order-service",
                "--limit",
                "10",
            ],
        )

        assert result.exit_code == 0
        request = route.calls[0].request
        url_str = str(request.url)
        assert "status=open" in url_str
        assert "priority=P1" in url_str
        assert "service=order-service" in url_str
        assert "limit=10" in url_str


# ==============================================================================
# Incidents Get Command Tests
# ==============================================================================


class TestIncidentsGetCommand:
    """Tests for the incidents get command."""

    @respx.mock
    def test_incidents_get_success(self, cli_runner, sample_datetime):
        """Test successful incidents get command."""
        incident_response = {
            "id": "INC-042",
            "title": "High error rate in order-service",
            "status": "investigating",
            "priority": "P1",
            "affected_services": ["order-service", "payment-service"],
            "affected_namespaces": ["production"],
            "created_at": sample_datetime.isoformat(),
            "updated_at": sample_datetime.isoformat(),
            "description": "Multiple pods experiencing high error rates",
            "timeline": [
                {
                    "timestamp": sample_datetime.isoformat(),
                    "event_type": "created",
                    "description": "Incident created",
                    "actor": "ai-agent",
                },
            ],
            "log_findings": ["OOM errors detected"],
            "root_cause": "Memory leak",
            "remediation_action": "Rolling restart",
            "alert_count": 5,
        }

        respx.get("http://localhost:8080/api/v1/incidents/INC-042").mock(
            return_value=httpx.Response(200, json=incident_response)
        )

        result = cli_runner.invoke(app, ["incidents", "get", "INC-042"])

        assert result.exit_code == 0
        assert "INC-042" in result.stdout
        assert "High error rate" in result.stdout
        assert "P1" in result.stdout
        assert "INVESTIGATING" in result.stdout

    @respx.mock
    def test_incidents_get_not_found(self, cli_runner):
        """Test incidents get with non-existent incident."""
        respx.get("http://localhost:8080/api/v1/incidents/INC-999").mock(
            return_value=httpx.Response(404, json={"detail": "Incident not found"})
        )

        result = cli_runner.invoke(app, ["incidents", "get", "INC-999"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout

    @respx.mock
    def test_incidents_get_with_timeline(self, cli_runner, sample_datetime):
        """Test incidents get with timeline flag."""
        incident_response = {
            "id": "INC-042",
            "title": "High error rate",
            "status": "investigating",
            "priority": "P1",
            "affected_services": ["order-service"],
            "affected_namespaces": ["production"],
            "created_at": sample_datetime.isoformat(),
            "description": "Issue description",
            "timeline": [
                {
                    "timestamp": sample_datetime.isoformat(),
                    "event_type": "created",
                    "description": "Incident created",
                    "actor": "ai-agent",
                },
                {
                    "timestamp": sample_datetime.isoformat(),
                    "event_type": "alert_added",
                    "description": "High memory alert added",
                    "actor": "prometheus",
                },
            ],
            "log_findings": [],
            "alert_count": 2,
        }

        respx.get("http://localhost:8080/api/v1/incidents/INC-042").mock(
            return_value=httpx.Response(200, json=incident_response)
        )

        result = cli_runner.invoke(app, ["incidents", "get", "INC-042", "--timeline"])

        assert result.exit_code == 0
        assert "Timeline" in result.stdout or "created" in result.stdout.lower()

    @respx.mock
    def test_incidents_get_json_output(self, cli_runner, sample_datetime):
        """Test incidents get with JSON output."""
        incident_response = {
            "id": "INC-042",
            "title": "High error rate",
            "status": "investigating",
            "priority": "P1",
            "affected_services": ["order-service"],
            "affected_namespaces": [],
            "created_at": sample_datetime.isoformat(),
            "description": "",
            "timeline": [],
            "log_findings": [],
            "alert_count": 5,
        }

        respx.get("http://localhost:8080/api/v1/incidents/INC-042").mock(
            return_value=httpx.Response(200, json=incident_response)
        )

        result = cli_runner.invoke(app, ["incidents", "get", "INC-042", "-o", "json"])

        assert result.exit_code == 0
        # Output should be JSON-like
        assert "INC-042" in result.stdout


# ==============================================================================
# Incidents Resolve Command Tests
# ==============================================================================


class TestIncidentsResolveCommand:
    """Tests for the incidents resolve command."""

    @respx.mock
    def test_incidents_resolve_success(self, cli_runner, sample_datetime):
        """Test successful incidents resolve command."""
        # First get incident details
        incident_response = {
            "id": "INC-042",
            "title": "High error rate",
            "status": "investigating",
            "priority": "P1",
            "affected_services": ["order-service"],
            "affected_namespaces": [],
            "created_at": sample_datetime.isoformat(),
            "description": "",
            "timeline": [],
            "log_findings": [],
            "alert_count": 5,
        }

        resolved_response = {
            "id": "INC-042",
            "title": "High error rate",
            "status": "resolved",
            "priority": "P1",
            "affected_services": ["order-service"],
            "created_at": sample_datetime.isoformat(),
            "resolved_at": sample_datetime.isoformat(),
            "alert_count": 5,
        }

        respx.get("http://localhost:8080/api/v1/incidents/INC-042").mock(
            return_value=httpx.Response(200, json=incident_response)
        )
        respx.post("http://localhost:8080/api/v1/incidents/INC-042/resolve").mock(
            return_value=httpx.Response(200, json=resolved_response)
        )

        result = cli_runner.invoke(
            app,
            ["incidents", "resolve", "INC-042", "--note", "Fixed by restart", "--force"],
        )

        assert result.exit_code == 0
        assert "resolved" in result.stdout.lower() or "SUCCESS" in result.stdout

    @respx.mock
    def test_incidents_resolve_already_resolved(self, cli_runner, sample_datetime):
        """Test resolve already resolved incident."""
        incident_response = {
            "id": "INC-042",
            "title": "High error rate",
            "status": "resolved",
            "priority": "P1",
            "affected_services": ["order-service"],
            "affected_namespaces": [],
            "created_at": sample_datetime.isoformat(),
            "resolved_at": sample_datetime.isoformat(),
            "description": "",
            "timeline": [],
            "log_findings": [],
            "alert_count": 5,
        }

        respx.get("http://localhost:8080/api/v1/incidents/INC-042").mock(
            return_value=httpx.Response(200, json=incident_response)
        )

        result = cli_runner.invoke(
            app, ["incidents", "resolve", "INC-042", "--force"]
        )

        assert result.exit_code == 0
        assert "already resolved" in result.stdout.lower()

    @respx.mock
    def test_incidents_resolve_not_found(self, cli_runner):
        """Test resolve non-existent incident."""
        respx.get("http://localhost:8080/api/v1/incidents/INC-999").mock(
            return_value=httpx.Response(404, json={"detail": "Incident not found"})
        )

        result = cli_runner.invoke(
            app, ["incidents", "resolve", "INC-999", "--force"]
        )

        assert result.exit_code == 1
        assert "ERROR" in result.stdout

    @respx.mock
    def test_incidents_resolve_with_note(self, cli_runner, sample_datetime):
        """Test resolve with resolution note."""
        incident_response = {
            "id": "INC-042",
            "title": "High error rate",
            "status": "investigating",
            "priority": "P1",
            "affected_services": ["order-service"],
            "affected_namespaces": [],
            "created_at": sample_datetime.isoformat(),
            "description": "",
            "timeline": [],
            "log_findings": [],
            "alert_count": 5,
        }

        resolved_response = {
            "id": "INC-042",
            "title": "High error rate",
            "status": "resolved",
            "priority": "P1",
            "affected_services": ["order-service"],
            "created_at": sample_datetime.isoformat(),
            "alert_count": 5,
        }

        respx.get("http://localhost:8080/api/v1/incidents/INC-042").mock(
            return_value=httpx.Response(200, json=incident_response)
        )
        route = respx.post("http://localhost:8080/api/v1/incidents/INC-042/resolve").mock(
            return_value=httpx.Response(200, json=resolved_response)
        )

        result = cli_runner.invoke(
            app,
            [
                "incidents",
                "resolve",
                "INC-042",
                "--note",
                "Fixed by scaling up replicas",
                "--force",
            ],
        )

        assert result.exit_code == 0
        # Verify note was sent
        request = route.calls[0].request
        body = json.loads(request.content)
        assert body["resolution_note"] == "Fixed by scaling up replicas"


# ==============================================================================
# Incidents Note Command Tests
# ==============================================================================


class TestIncidentsNoteCommand:
    """Tests for the incidents note command."""

    @respx.mock
    def test_incidents_note_success(self, cli_runner):
        """Test successful incidents note command."""
        respx.post("http://localhost:8080/api/v1/incidents/INC-042/notes").mock(
            return_value=httpx.Response(200, json={"success": True})
        )

        result = cli_runner.invoke(
            app, ["incidents", "note", "INC-042", "Investigation update"]
        )

        assert result.exit_code == 0
        assert "Note added" in result.stdout or "SUCCESS" in result.stdout

    @respx.mock
    def test_incidents_note_sends_note(self, cli_runner):
        """Test that note command sends note in request body."""
        route = respx.post("http://localhost:8080/api/v1/incidents/INC-042/notes").mock(
            return_value=httpx.Response(200, json={"success": True})
        )

        result = cli_runner.invoke(
            app, ["incidents", "note", "INC-042", "Testing database connection"]
        )

        assert result.exit_code == 0
        request = route.calls[0].request
        body = json.loads(request.content)
        assert body["note"] == "Testing database connection"

    @respx.mock
    def test_incidents_note_api_error(self, cli_runner):
        """Test incidents note with API error."""
        respx.post("http://localhost:8080/api/v1/incidents/INC-042/notes").mock(
            return_value=httpx.Response(404, json={"detail": "Incident not found"})
        )

        result = cli_runner.invoke(
            app, ["incidents", "note", "INC-042", "Some note"]
        )

        assert result.exit_code == 1
        assert "ERROR" in result.stdout


# ==============================================================================
# Incidents Watch Command Tests
# ==============================================================================


class TestIncidentsWatchCommand:
    """Tests for the incidents watch command."""

    @respx.mock
    def test_incidents_watch_interrupted(self, cli_runner, sample_datetime):
        """Test incidents watch can be interrupted."""
        incidents_response = {
            "incidents": [
                {
                    "id": "INC-042",
                    "title": "High error rate",
                    "status": "investigating",
                    "priority": "P1",
                    "affected_services": ["order-service"],
                    "created_at": sample_datetime.isoformat(),
                    "alert_count": 5,
                },
            ]
        }

        respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        # Mock asyncio.sleep to raise KeyboardInterrupt
        with patch("asyncio.sleep", side_effect=KeyboardInterrupt):
            result = cli_runner.invoke(app, ["incidents", "watch"])

        assert result.exit_code == 0

    @respx.mock
    def test_incidents_watch_specific(self, cli_runner, sample_datetime):
        """Test watching specific incident."""
        incident_response = {
            "id": "INC-042",
            "title": "High error rate",
            "status": "investigating",
            "priority": "P1",
            "affected_services": ["order-service"],
            "affected_namespaces": [],
            "created_at": sample_datetime.isoformat(),
            "description": "",
            "timeline": [],
            "log_findings": [],
            "alert_count": 5,
        }

        respx.get("http://localhost:8080/api/v1/incidents/INC-042").mock(
            return_value=httpx.Response(200, json=incident_response)
        )

        with patch("asyncio.sleep", side_effect=KeyboardInterrupt):
            result = cli_runner.invoke(app, ["incidents", "watch", "INC-042"])

        assert result.exit_code == 0


# ==============================================================================
# Incidents Stats Command Tests
# ==============================================================================


class TestIncidentsStatsCommand:
    """Tests for the incidents stats command."""

    def test_incidents_stats_coming_soon(self, cli_runner):
        """Test incidents stats command shows coming soon."""
        result = cli_runner.invoke(app, ["incidents", "stats"])

        assert result.exit_code == 0
        assert "coming soon" in result.stdout.lower()

    def test_incidents_stats_with_days(self, cli_runner):
        """Test incidents stats with days option."""
        result = cli_runner.invoke(app, ["incidents", "stats", "--days", "30"])

        assert result.exit_code == 0


# ==============================================================================
# JSON Output Tests
# ==============================================================================


class TestIncidentsJSONOutput:
    """Tests for JSON output format in incidents commands."""

    @respx.mock
    def test_incidents_list_json_output(self, cli_runner, sample_datetime):
        """Test incidents list with JSON output."""
        incidents_response = {
            "incidents": [
                {
                    "id": "INC-042",
                    "title": "High error rate",
                    "status": "investigating",
                    "priority": "P1",
                    "affected_services": ["order-service"],
                    "created_at": sample_datetime.isoformat(),
                    "alert_count": 5,
                },
            ]
        }

        respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(app, ["incidents", "list", "-o", "json"])

        assert result.exit_code == 0
        assert "INC-042" in result.stdout


# ==============================================================================
# Profile Tests
# ==============================================================================


class TestIncidentsWithProfile:
    """Tests for incidents commands with configuration profiles."""

    @respx.mock
    def test_incidents_list_with_profile(self, cli_runner, mock_config_file, sample_datetime):
        """Test incidents list with custom profile."""
        incidents_response = {"incidents": []}

        # Mock both endpoints
        respx.get("https://api.kubeai-ops.io/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )
        respx.get("http://localhost:8080/api/v1/incidents").mock(
            return_value=httpx.Response(200, json=incidents_response)
        )

        result = cli_runner.invoke(
            app, ["incidents", "list", "--profile", "production"]
        )

        assert result.exit_code == 0
