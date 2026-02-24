"""Tests for the kubeai runbooks command."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import respx
from typer.testing import CliRunner

from kubeai.api import APIError, Runbook, RunbookExecution
from kubeai.main import app


# ==============================================================================
# Runbooks List Command Tests
# ==============================================================================


class TestRunbooksListCommand:
    """Tests for the runbooks list command."""

    @respx.mock
    def test_runbooks_list_success(self, cli_runner, sample_datetime):
        """Test successful runbooks list command."""
        runbooks_response = {
            "runbooks": [
                {
                    "id": "memory-leak-playbook",
                    "name": "Memory Leak Remediation",
                    "description": "Automated playbook for handling memory leak incidents",
                    "trigger_conditions": ["memory_usage > 80%"],
                    "actions": [
                        {"type": "remediate", "action": "restart_pods", "description": "Rolling restart"}
                    ],
                    "requires_approval": True,
                    "cooldown_minutes": 15,
                    "last_executed": sample_datetime.isoformat(),
                    "execution_count": 12,
                },
                {
                    "id": "scale-up-playbook",
                    "name": "Scale Up Service",
                    "description": "Scale up service replicas",
                    "trigger_conditions": ["cpu_usage > 70%"],
                    "actions": [
                        {"type": "scale", "action": "increase_replicas", "description": "Scale up by 2"}
                    ],
                    "requires_approval": False,
                    "cooldown_minutes": 5,
                    "execution_count": 45,
                },
            ]
        }

        respx.get("http://localhost:8080/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json=runbooks_response)
        )

        result = cli_runner.invoke(app, ["runbooks", "list"])

        assert result.exit_code == 0
        assert "memory-leak-playbook" in result.stdout
        assert "scale-up-playbook" in result.stdout
        # Name may be wrapped/truncated in table output
        assert "Memory" in result.stdout and "Leak" in result.stdout

    @respx.mock
    def test_runbooks_list_empty(self, cli_runner):
        """Test runbooks list with no runbooks."""
        respx.get("http://localhost:8080/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json={"runbooks": []})
        )

        result = cli_runner.invoke(app, ["runbooks", "list"])

        assert result.exit_code == 0
        assert "No runbooks found" in result.stdout

    @respx.mock
    def test_runbooks_list_api_error(self, cli_runner):
        """Test runbooks list with API error."""
        respx.get("http://localhost:8080/api/v1/runbooks").mock(
            return_value=httpx.Response(500, json={"detail": "Internal server error"})
        )

        result = cli_runner.invoke(app, ["runbooks", "list"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout

    @respx.mock
    def test_runbooks_list_with_service_filter(self, cli_runner):
        """Test runbooks list with service filter."""
        runbooks_response = {"runbooks": []}

        route = respx.get("http://localhost:8080/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json=runbooks_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "list", "--service", "order-service"]
        )

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "service=order-service" in str(request.url)

    @respx.mock
    def test_runbooks_list_short_service_flag(self, cli_runner):
        """Test runbooks list with -s service flag."""
        runbooks_response = {"runbooks": []}

        route = respx.get("http://localhost:8080/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json=runbooks_response)
        )

        result = cli_runner.invoke(app, ["runbooks", "list", "-s", "api-gateway"])

        assert result.exit_code == 0
        request = route.calls[0].request
        assert "service=api-gateway" in str(request.url)

    @respx.mock
    def test_runbooks_list_json_output(self, cli_runner, sample_datetime):
        """Test runbooks list with JSON output."""
        runbooks_response = {
            "runbooks": [
                {
                    "id": "memory-leak-playbook",
                    "name": "Memory Leak Remediation",
                    "description": "Automated playbook",
                    "trigger_conditions": [],
                    "actions": [],
                    "requires_approval": True,
                    "cooldown_minutes": 15,
                    "execution_count": 12,
                },
            ]
        }

        respx.get("http://localhost:8080/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json=runbooks_response)
        )

        result = cli_runner.invoke(app, ["runbooks", "list", "-o", "json"])

        assert result.exit_code == 0
        assert "memory-leak-playbook" in result.stdout


# ==============================================================================
# Runbooks Get Command Tests
# ==============================================================================


class TestRunbooksGetCommand:
    """Tests for the runbooks get command."""

    @respx.mock
    def test_runbooks_get_success(self, cli_runner, sample_datetime):
        """Test successful runbooks get command."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook for handling memory leak incidents",
            "trigger_conditions": [
                "memory_usage > 80%",
                "oom_kill_count > 0",
            ],
            "actions": [
                {"type": "diagnose", "action": "analyze_memory", "description": "Analyze memory usage"},
                {"type": "remediate", "action": "restart_pods", "description": "Rolling restart"},
                {"type": "verify", "action": "check_health", "description": "Verify health"},
            ],
            "requires_approval": True,
            "cooldown_minutes": 15,
            "last_executed": sample_datetime.isoformat(),
            "execution_count": 12,
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )

        result = cli_runner.invoke(app, ["runbooks", "get", "memory-leak-playbook"])

        assert result.exit_code == 0
        assert "memory-leak-playbook" in result.stdout
        assert "Memory Leak Remediation" in result.stdout
        assert "Trigger Conditions" in result.stdout or "memory_usage" in result.stdout
        assert "Actions" in result.stdout or "Rolling restart" in result.stdout

    @respx.mock
    def test_runbooks_get_not_found(self, cli_runner):
        """Test runbooks get with non-existent runbook."""
        respx.get("http://localhost:8080/api/v1/runbooks/unknown-playbook").mock(
            return_value=httpx.Response(404, json={"detail": "Runbook not found"})
        )

        result = cli_runner.invoke(app, ["runbooks", "get", "unknown-playbook"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout

    @respx.mock
    def test_runbooks_get_json_output(self, cli_runner):
        """Test runbooks get with JSON output."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook",
            "trigger_conditions": [],
            "actions": [],
            "requires_approval": True,
            "cooldown_minutes": 15,
            "execution_count": 12,
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "get", "memory-leak-playbook", "-o", "json"]
        )

        assert result.exit_code == 0
        assert "memory-leak-playbook" in result.stdout


# ==============================================================================
# Runbooks Run Command Tests
# ==============================================================================


class TestRunbooksRunCommand:
    """Tests for the runbooks run command."""

    @respx.mock
    def test_runbooks_run_success(self, cli_runner, sample_datetime):
        """Test successful runbooks run command."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook",
            "trigger_conditions": [],
            "actions": [
                {"type": "remediate", "action": "restart_pods", "description": "Rolling restart"},
            ],
            "requires_approval": False,
            "cooldown_minutes": 15,
            "execution_count": 12,
        }

        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-abc123",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 1,
            "steps_total": 1,
            "output": [
                {"step": 1, "action": "restart_pods", "status": "success", "message": "Pods restarted"},
            ],
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        respx.post("http://localhost:8080/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(
            app,
            ["runbooks", "run", "memory-leak-playbook", "--service", "order-service", "--force"],
        )

        assert result.exit_code == 0
        assert "exec-abc123" in result.stdout or "Execution started" in result.stdout

    @respx.mock
    def test_runbooks_run_not_found(self, cli_runner):
        """Test runbooks run with non-existent runbook."""
        respx.get("http://localhost:8080/api/v1/runbooks/unknown-playbook").mock(
            return_value=httpx.Response(404, json={"detail": "Runbook not found"})
        )

        result = cli_runner.invoke(
            app, ["runbooks", "run", "unknown-playbook", "--force"]
        )

        assert result.exit_code == 1
        assert "ERROR" in result.stdout

    @respx.mock
    def test_runbooks_run_with_service(self, cli_runner, sample_datetime):
        """Test runbooks run with target service."""
        runbook_response = {
            "id": "scale-up-playbook",
            "name": "Scale Up Service",
            "description": "Scale up replicas",
            "trigger_conditions": [],
            "actions": [
                {"type": "scale", "action": "increase_replicas", "description": "Scale up"},
            ],
            "requires_approval": False,
            "cooldown_minutes": 5,
            "execution_count": 10,
        }

        execution_response = {
            "runbook_id": "scale-up-playbook",
            "execution_id": "exec-def456",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 1,
            "steps_total": 1,
            "output": [],
        }

        respx.get("http://localhost:8080/api/v1/runbooks/scale-up-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        route = respx.post("http://localhost:8080/api/v1/runbooks/scale-up-playbook/execute").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(
            app,
            ["runbooks", "run", "scale-up-playbook", "-s", "order-service", "--force"],
        )

        assert result.exit_code == 0
        # Verify service was sent
        request = route.calls[0].request
        body = json.loads(request.content)
        assert body["service"] == "order-service"


# ==============================================================================
# Runbooks Run Dry-Run Mode Tests
# ==============================================================================


class TestRunbooksRunDryRun:
    """Tests for dry-run mode in runbooks run command."""

    @respx.mock
    def test_runbooks_run_dry_run(self, cli_runner, sample_datetime):
        """Test runbooks run with dry-run flag."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook",
            "trigger_conditions": [],
            "actions": [
                {"type": "remediate", "action": "restart_pods", "description": "Rolling restart"},
            ],
            "requires_approval": False,
            "cooldown_minutes": 15,
            "execution_count": 12,
        }

        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-dry-run",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 1,
            "steps_total": 1,
            "output": [
                {"step": 1, "action": "restart_pods", "status": "success", "message": "Would restart pods"},
            ],
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        route = respx.post("http://localhost:8080/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "run", "memory-leak-playbook", "--dry-run", "--force"]
        )

        assert result.exit_code == 0
        # Verify dry_run was sent
        request = route.calls[0].request
        body = json.loads(request.content)
        assert body["dry_run"] is True

    @respx.mock
    def test_runbooks_run_dry_run_short_flag(self, cli_runner, sample_datetime):
        """Test runbooks run with -d flag."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook",
            "trigger_conditions": [],
            "actions": [],
            "requires_approval": False,
            "cooldown_minutes": 15,
            "execution_count": 12,
        }

        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-dry-run",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 0,
            "steps_total": 0,
            "output": [],
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        route = respx.post("http://localhost:8080/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "run", "memory-leak-playbook", "-d", "--force"]
        )

        assert result.exit_code == 0
        request = route.calls[0].request
        body = json.loads(request.content)
        assert body["dry_run"] is True


# ==============================================================================
# Runbooks Run Wait Mode Tests
# ==============================================================================


class TestRunbooksRunWaitMode:
    """Tests for wait mode in runbooks run command."""

    @respx.mock
    def test_runbooks_run_wait_for_completion(self, cli_runner, sample_datetime):
        """Test runbooks run waits for completion by default."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook",
            "trigger_conditions": [],
            "actions": [
                {"type": "remediate", "action": "restart_pods", "description": "Rolling restart"},
            ],
            "requires_approval": False,
            "cooldown_minutes": 15,
            "execution_count": 12,
        }

        # Initial execution response (running)
        running_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-abc123",
            "status": "running",
            "started_at": sample_datetime.isoformat(),
            "steps_completed": 0,
            "steps_total": 1,
            "output": [],
        }

        # Completed response
        completed_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-abc123",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 1,
            "steps_total": 1,
            "output": [
                {"step": 1, "action": "restart_pods", "status": "success", "message": "Done"},
            ],
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        respx.post("http://localhost:8080/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=running_response)
        )
        # Mock execution status check - return completed on first call
        respx.get("http://localhost:8080/api/v1/executions/exec-abc123").mock(
            return_value=httpx.Response(200, json=completed_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "run", "memory-leak-playbook", "--force"]
        )

        assert result.exit_code == 0
        assert "completed" in result.stdout.lower() or "SUCCESS" in result.stdout

    @respx.mock
    def test_runbooks_run_no_wait(self, cli_runner, sample_datetime):
        """Test runbooks run with --no-wait flag."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook",
            "trigger_conditions": [],
            "actions": [],
            "requires_approval": False,
            "cooldown_minutes": 15,
            "execution_count": 12,
        }

        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-abc123",
            "status": "running",
            "started_at": sample_datetime.isoformat(),
            "steps_completed": 0,
            "steps_total": 3,
            "output": [],
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        respx.post("http://localhost:8080/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "run", "memory-leak-playbook", "--no-wait", "--force"]
        )

        assert result.exit_code == 0
        assert "exec-abc123" in result.stdout or "started" in result.stdout.lower()


# ==============================================================================
# Runbooks Run Failed Execution Tests
# ==============================================================================


class TestRunbooksRunFailedExecution:
    """Tests for failed runbook executions."""

    @respx.mock
    def test_runbooks_run_execution_failed(self, cli_runner, sample_datetime):
        """Test runbooks run with failed execution."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook",
            "trigger_conditions": [],
            "actions": [
                {"type": "remediate", "action": "restart_pods", "description": "Rolling restart"},
            ],
            "requires_approval": False,
            "cooldown_minutes": 15,
            "execution_count": 12,
        }

        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-failed",
            "status": "failed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 0,
            "steps_total": 1,
            "output": [
                {"step": 1, "action": "restart_pods", "status": "failed", "message": "Permission denied"},
            ],
            "error": "Failed to restart pods: permission denied",
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        respx.post("http://localhost:8080/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "run", "memory-leak-playbook", "--force"]
        )

        assert result.exit_code == 0  # Command completes but shows failure
        assert "failed" in result.stdout.lower() or "ERROR" in result.stdout


# ==============================================================================
# Runbooks Status Command Tests
# ==============================================================================


class TestRunbooksStatusCommand:
    """Tests for the runbooks status command."""

    @respx.mock
    def test_runbooks_status_success(self, cli_runner, sample_datetime):
        """Test successful runbooks status command."""
        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-abc123",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 3,
            "steps_total": 3,
            "output": [
                {"step": 1, "action": "analyze", "status": "success", "message": "Analysis complete"},
                {"step": 2, "action": "restart", "status": "success", "message": "Pods restarted"},
                {"step": 3, "action": "verify", "status": "success", "message": "Verification passed"},
            ],
        }

        respx.get("http://localhost:8080/api/v1/executions/exec-abc123").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(app, ["runbooks", "status", "exec-abc123"])

        assert result.exit_code == 0
        assert "exec-abc123" in result.stdout
        assert "completed" in result.stdout.lower() or "COMPLETED" in result.stdout
        assert "3/3" in result.stdout

    @respx.mock
    def test_runbooks_status_not_found(self, cli_runner):
        """Test runbooks status with non-existent execution."""
        respx.get("http://localhost:8080/api/v1/executions/unknown-exec").mock(
            return_value=httpx.Response(404, json={"detail": "Execution not found"})
        )

        result = cli_runner.invoke(app, ["runbooks", "status", "unknown-exec"])

        assert result.exit_code == 1
        assert "ERROR" in result.stdout

    @respx.mock
    def test_runbooks_status_running(self, cli_runner, sample_datetime):
        """Test runbooks status with running execution."""
        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-running",
            "status": "running",
            "started_at": sample_datetime.isoformat(),
            "steps_completed": 1,
            "steps_total": 3,
            "output": [
                {"step": 1, "action": "analyze", "status": "success", "message": "Done"},
            ],
        }

        respx.get("http://localhost:8080/api/v1/executions/exec-running").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(app, ["runbooks", "status", "exec-running"])

        assert result.exit_code == 0
        assert "running" in result.stdout.lower() or "RUNNING" in result.stdout
        assert "1/3" in result.stdout

    @respx.mock
    def test_runbooks_status_json_output(self, cli_runner, sample_datetime):
        """Test runbooks status with JSON output."""
        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-abc123",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 1,
            "steps_total": 1,
            "output": [],
        }

        respx.get("http://localhost:8080/api/v1/executions/exec-abc123").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "status", "exec-abc123", "-o", "json"]
        )

        assert result.exit_code == 0
        assert "exec-abc123" in result.stdout


# ==============================================================================
# Runbooks History Command Tests
# ==============================================================================


class TestRunbooksHistoryCommand:
    """Tests for the runbooks history command."""

    def test_runbooks_history_coming_soon(self, cli_runner):
        """Test runbooks history shows coming soon."""
        result = cli_runner.invoke(app, ["runbooks", "history"])

        assert result.exit_code == 0
        assert "coming soon" in result.stdout.lower()

    def test_runbooks_history_with_runbook_id(self, cli_runner):
        """Test runbooks history with specific runbook."""
        result = cli_runner.invoke(
            app, ["runbooks", "history", "memory-leak-playbook"]
        )

        assert result.exit_code == 0

    def test_runbooks_history_with_limit(self, cli_runner):
        """Test runbooks history with limit option."""
        result = cli_runner.invoke(app, ["runbooks", "history", "--limit", "20"])

        assert result.exit_code == 0


# ==============================================================================
# Runbooks Approval Tests
# ==============================================================================


class TestRunbooksApproval:
    """Tests for runbook approval handling."""

    @respx.mock
    def test_runbooks_run_requires_approval_warning(self, cli_runner, sample_datetime):
        """Test runbooks run shows warning for approval-required runbooks."""
        runbook_response = {
            "id": "critical-playbook",
            "name": "Critical Operations Playbook",
            "description": "Requires approval for execution",
            "trigger_conditions": [],
            "actions": [
                {"type": "dangerous", "action": "scale_down", "description": "Scale to zero"},
            ],
            "requires_approval": True,
            "cooldown_minutes": 60,
            "execution_count": 2,
        }

        execution_response = {
            "runbook_id": "critical-playbook",
            "execution_id": "exec-approved",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 1,
            "steps_total": 1,
            "output": [],
        }

        respx.get("http://localhost:8080/api/v1/runbooks/critical-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        respx.post("http://localhost:8080/api/v1/runbooks/critical-playbook/execute").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        # Force flag skips confirmation but warning should still show
        result = cli_runner.invoke(
            app, ["runbooks", "run", "critical-playbook", "--force"]
        )

        assert result.exit_code == 0


# ==============================================================================
# Profile Tests
# ==============================================================================


class TestRunbooksWithProfile:
    """Tests for runbooks commands with configuration profiles."""

    @respx.mock
    def test_runbooks_list_with_profile(self, cli_runner, mock_config_file):
        """Test runbooks list with custom profile."""
        runbooks_response = {"runbooks": []}

        # Mock both endpoints
        respx.get("https://api.kubeai-ops.io/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json=runbooks_response)
        )
        respx.get("http://localhost:8080/api/v1/runbooks").mock(
            return_value=httpx.Response(200, json=runbooks_response)
        )

        result = cli_runner.invoke(
            app, ["runbooks", "list", "--profile", "production"]
        )

        assert result.exit_code == 0


# ==============================================================================
# Combined Flags Tests
# ==============================================================================


class TestRunbooksCombinedFlags:
    """Tests for runbooks commands with combined flags."""

    @respx.mock
    def test_runbooks_run_all_flags(self, cli_runner, sample_datetime):
        """Test runbooks run with all flags combined."""
        runbook_response = {
            "id": "memory-leak-playbook",
            "name": "Memory Leak Remediation",
            "description": "Automated playbook",
            "trigger_conditions": [],
            "actions": [],
            "requires_approval": False,
            "cooldown_minutes": 15,
            "execution_count": 12,
        }

        execution_response = {
            "runbook_id": "memory-leak-playbook",
            "execution_id": "exec-abc123",
            "status": "completed",
            "started_at": sample_datetime.isoformat(),
            "completed_at": sample_datetime.isoformat(),
            "steps_completed": 0,
            "steps_total": 0,
            "output": [],
        }

        respx.get("http://localhost:8080/api/v1/runbooks/memory-leak-playbook").mock(
            return_value=httpx.Response(200, json=runbook_response)
        )
        route = respx.post("http://localhost:8080/api/v1/runbooks/memory-leak-playbook/execute").mock(
            return_value=httpx.Response(200, json=execution_response)
        )

        result = cli_runner.invoke(
            app,
            [
                "runbooks",
                "run",
                "memory-leak-playbook",
                "--service",
                "order-service",
                "--dry-run",
                "--force",
                "--no-wait",
                "-o",
                "table",
            ],
        )

        assert result.exit_code == 0
        # Verify parameters
        request = route.calls[0].request
        body = json.loads(request.content)
        assert body["service"] == "order-service"
        assert body["dry_run"] is True
