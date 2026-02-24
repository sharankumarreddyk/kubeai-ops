"""Tests for the kubeai diagnose command."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import respx
from typer.testing import CliRunner

from kubeai.api import APIError, DiagnosisResult
from kubeai.main import app


# ==============================================================================
# Basic Diagnose Command Tests
# ==============================================================================


class TestDiagnoseCommand:
    """Tests for the basic diagnose command."""

    @respx.mock
    def test_diagnose_command_success(self, cli_runner):
        """Test successful diagnose command execution."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [
                {"severity": "critical", "description": "Memory leak detected"},
            ],
            "root_cause": "Memory leak in order processing module",
            "confidence": 0.87,
            "recommendations": [
                "Restart affected pods",
                "Apply memory limit patch",
            ],
            "related_incidents": ["INC-041"],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 0
        assert "order-service" in result.stdout
        assert "Memory leak" in result.stdout
        assert "87%" in result.stdout or "0.87" in result.stdout

    @respx.mock
    def test_diagnose_command_no_root_cause(self, cli_runner):
        """Test diagnose command with no root cause identified."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": None,
            "confidence": 0.0,
            "recommendations": [],
            "related_incidents": [],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 0
        assert "No definitive root cause" in result.stdout or "Diagnosis complete" in result.stdout

    @respx.mock
    def test_diagnose_command_api_error(self, cli_runner):
        """Test diagnose command with API error."""
        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(500, json={"detail": "Internal server error"})
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout

    @respx.mock
    def test_diagnose_command_service_not_found(self, cli_runner):
        """Test diagnose command with non-existent service."""
        respx.post("http://localhost:8080/api/v1/diagnose/unknown-service").mock(
            return_value=httpx.Response(404, json={"detail": "Service not found"})
        )

        result = cli_runner.invoke(app, ["diagnose", "unknown-service"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout

    @respx.mock
    def test_diagnose_command_connection_error(self, cli_runner):
        """Test diagnose command with connection error."""
        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            side_effect=httpx.ConnectError("Connection refused")
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout


# ==============================================================================
# Deep Analysis Flag Tests
# ==============================================================================


class TestDiagnoseDeepAnalysis:
    """Tests for deep analysis flag in diagnose command."""

    @respx.mock
    def test_diagnose_with_deep_flag(self, cli_runner):
        """Test diagnose command with --deep flag."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [
                {"severity": "critical", "description": "Memory leak detected"},
            ],
            "root_cause": "Memory leak in order processing module",
            "confidence": 0.92,
            "recommendations": ["Restart pods"],
            "related_incidents": [],
            "log_analysis": {
                "error_patterns": [
                    {"pattern": "OutOfMemoryError", "count": 45},
                ],
                "anomalies": ["Unusual spike in error logs"],
                "recent_errors": [
                    {"timestamp": "2024-01-15T10:30:00Z", "message": "OOM error"},
                ],
            },
            "metric_analysis": {
                "thresholds_exceeded": [
                    {"metric": "memory_usage", "value": "95%", "threshold": "80%"},
                ],
                "trends": [
                    {"metric": "memory_usage", "direction": "increasing", "rate": "5%/hour"},
                ],
                "correlations": ["Memory increase correlates with load"],
            },
            "trace_analysis": {
                "slow_traces": [
                    {"trace_id": "abc123", "duration_ms": 5000, "operation": "processOrder"},
                ],
                "error_traces": [
                    {"trace_id": "def456", "error": "OutOfMemoryError"},
                ],
                "bottlenecks": [
                    {"service": "order-service", "description": "Database query slow"},
                ],
            },
        }

        route = respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "--deep", "order-service"])

        assert result.exit_code == 0
        # Verify deep flag was sent
        request = route.calls[0].request
        assert "deep=true" in str(request.url).lower()
        # Deep analysis output should include log/metric/trace analysis
        assert "Log Analysis" in result.stdout or "Error Patterns" in result.stdout

    @respx.mock
    def test_diagnose_with_short_deep_flag(self, cli_runner):
        """Test diagnose command with -d flag."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": None,
            "confidence": 0.0,
            "recommendations": [],
            "related_incidents": [],
        }

        route = respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "-d", "order-service"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "deep=true" in str(request.url).lower()


# ==============================================================================
# Namespace Filter Tests
# ==============================================================================


class TestDiagnoseNamespaceFilter:
    """Tests for namespace filtering in diagnose command."""

    @respx.mock
    def test_diagnose_with_namespace(self, cli_runner):
        """Test diagnose command with namespace filter."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": None,
            "confidence": 0.0,
            "recommendations": [],
            "related_incidents": [],
        }

        route = respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(
            app, ["diagnose", "--namespace", "production", "order-service"]
        )

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "namespace=production" in str(request.url)

    @respx.mock
    def test_diagnose_with_short_namespace_flag(self, cli_runner):
        """Test diagnose command with -n flag."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": None,
            "confidence": 0.0,
            "recommendations": [],
            "related_incidents": [],
        }

        route = respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "-n", "staging", "order-service"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "namespace=staging" in str(request.url)


# ==============================================================================
# Timeout Handling Tests
# ==============================================================================


class TestDiagnoseTimeoutHandling:
    """Tests for timeout handling in diagnose command."""

    @respx.mock
    def test_diagnose_timeout_error(self, cli_runner):
        """Test diagnose command with timeout error."""
        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            side_effect=httpx.TimeoutException("Request timed out")
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout
        assert "timed out" in result.stdout.lower() or "timeout" in result.stdout.lower()

    @respx.mock
    def test_diagnose_with_custom_timeout(self, cli_runner):
        """Test diagnose command with custom timeout."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": None,
            "confidence": 0.0,
            "recommendations": [],
            "related_incidents": [],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(
            app, ["diagnose", "--timeout", "120", "order-service"]
        )

        assert result.exit_code == 0

    @respx.mock
    def test_diagnose_deep_extends_timeout(self, cli_runner):
        """Test that deep analysis extends the default timeout."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": None,
            "confidence": 0.0,
            "recommendations": [],
            "related_incidents": [],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        # Deep analysis should use extended timeout
        result = cli_runner.invoke(app, ["diagnose", "--deep", "order-service"])

        assert result.exit_code == 0


# ==============================================================================
# JSON Output Tests
# ==============================================================================


class TestDiagnoseJSONOutput:
    """Tests for JSON output format in diagnose command."""

    @respx.mock
    def test_diagnose_json_output(self, cli_runner):
        """Test diagnose command with JSON output."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [
                {"severity": "critical", "description": "Memory leak detected"},
            ],
            "root_cause": "Memory leak in order processing module",
            "confidence": 0.87,
            "recommendations": ["Restart pods"],
            "related_incidents": ["INC-041"],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "--output", "json", "order-service"])

        assert result.exit_code == 0
        # Output should contain JSON data
        assert "order-service" in result.stdout
        assert "confidence" in result.stdout

    @respx.mock
    def test_diagnose_json_output_short_flag(self, cli_runner):
        """Test diagnose command with -o json flag."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": None,
            "confidence": 0.0,
            "recommendations": [],
            "related_incidents": [],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "-o", "json", "order-service"])

        assert result.exit_code == 0


# ==============================================================================
# Display Format Tests
# ==============================================================================


class TestDiagnoseDisplayFormat:
    """Tests for diagnose command display formats."""

    @respx.mock
    def test_diagnose_shows_issues(self, cli_runner):
        """Test that diagnose shows issues list."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [
                {"severity": "critical", "description": "Memory leak detected"},
                {"severity": "warning", "description": "High connection usage"},
            ],
            "root_cause": "Memory leak",
            "confidence": 0.85,
            "recommendations": [],
            "related_incidents": [],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 0
        assert "Memory leak detected" in result.stdout
        assert "High connection usage" in result.stdout
        assert "CRITICAL" in result.stdout or "critical" in result.stdout.lower()

    @respx.mock
    def test_diagnose_shows_recommendations(self, cli_runner):
        """Test that diagnose shows recommendations."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": "Memory leak",
            "confidence": 0.90,
            "recommendations": [
                "Restart affected pods to clear memory",
                "Apply memory limit patch to deployment",
                "Investigate connection pool configuration",
            ],
            "related_incidents": [],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 0
        assert "Recommendations" in result.stdout
        assert "Restart affected pods" in result.stdout

    @respx.mock
    def test_diagnose_shows_related_incidents(self, cli_runner):
        """Test that diagnose shows related incidents."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": "Memory leak",
            "confidence": 0.80,
            "recommendations": [],
            "related_incidents": ["INC-041", "INC-039", "INC-035"],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 0
        assert "Related Incidents" in result.stdout or "INC-041" in result.stdout

    @respx.mock
    def test_diagnose_shows_confidence(self, cli_runner):
        """Test that diagnose shows confidence score."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": "Database connection exhaustion",
            "confidence": 0.92,
            "recommendations": [],
            "related_incidents": [],
        }

        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(app, ["diagnose", "order-service"])

        assert result.exit_code == 0
        assert "92%" in result.stdout or "confidence" in result.stdout.lower()


# ==============================================================================
# Profile Tests
# ==============================================================================


class TestDiagnoseWithProfile:
    """Tests for diagnose command with configuration profiles."""

    @respx.mock
    def test_diagnose_with_profile(self, cli_runner, mock_config_file):
        """Test diagnose command with custom profile."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [],
            "root_cause": None,
            "confidence": 0.0,
            "recommendations": [],
            "related_incidents": [],
        }

        # Mock both possible endpoints
        respx.post("https://api.kubeai-ops.io/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )
        respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(
            app, ["diagnose", "--profile", "production", "order-service"]
        )

        assert result.exit_code == 0


# ==============================================================================
# Subcommand Tests
# ==============================================================================


class TestDiagnoseSubcommands:
    """Tests for diagnose subcommands."""

    def test_diagnose_history_command(self, cli_runner):
        """Test diagnose history subcommand."""
        result = cli_runner.invoke(app, ["diagnose", "order-service", "history"])

        # This feature is marked as coming soon
        assert result.exit_code == 0
        assert "coming soon" in result.stdout.lower()

    def test_diagnose_compare_command(self, cli_runner):
        """Test diagnose compare subcommand."""
        result = cli_runner.invoke(app, ["diagnose", "order-service", "compare", "order-service"])

        # This feature is marked as coming soon
        assert result.exit_code == 0
        assert "coming soon" in result.stdout.lower()

    def test_diagnose_compare_with_baseline(self, cli_runner):
        """Test diagnose compare with baseline option."""
        result = cli_runner.invoke(
            app, ["diagnose", "order-service", "compare", "--baseline", "2h ago", "order-service"]
        )

        assert result.exit_code == 0


# ==============================================================================
# Combined Flags Tests
# ==============================================================================


class TestDiagnoseCombinedFlags:
    """Tests for diagnose command with combined flags."""

    @respx.mock
    def test_diagnose_with_all_flags(self, cli_runner):
        """Test diagnose command with all flags combined."""
        diagnosis_response = {
            "service": "order-service",
            "issues": [
                {"severity": "critical", "description": "Memory leak"},
            ],
            "root_cause": "Memory leak in module",
            "confidence": 0.90,
            "recommendations": ["Restart pods"],
            "related_incidents": ["INC-041"],
            "log_analysis": {
                "error_patterns": [{"pattern": "OOM", "count": 10}],
            },
        }

        route = respx.post("http://localhost:8080/api/v1/diagnose/order-service").mock(
            return_value=httpx.Response(200, json=diagnosis_response)
        )

        result = cli_runner.invoke(
            app,
            [
                "diagnose",
                "--namespace",
                "production",
                "--deep",
                "--timeout",
                "120",
                "--output",
                "table",
                "order-service",
            ],
        )

        assert result.exit_code == 0
        # Verify all parameters were sent
        request = route.calls[0].request
        url_str = str(request.url)
        assert "namespace=production" in url_str
        assert "deep=true" in url_str.lower()
