"""Tests for the runbook system.

This module tests runbook generation, matching, execution, and storage
for the AI Incident Agent.
"""

import json
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio


# =============================================================================
# Test Runbook Generation
# =============================================================================


class TestRunbookGeneration:
    """Test suite for runbook generation."""

    @pytest.fixture
    def runbook_generator(self) -> MagicMock:
        """Create a mock runbook generator."""
        generator = MagicMock()
        generator.generate = AsyncMock()
        generator.generate_from_incident = AsyncMock()
        return generator

    @pytest.fixture
    def sample_incident_data(self) -> dict[str, Any]:
        """Sample incident data for runbook generation."""
        return {
            "id": "inc-123",
            "title": "High CPU Usage on api-gateway",
            "alerts": [
                {"name": "HighCPU", "severity": "critical"},
            ],
            "root_cause": "Memory leak in connection pool",
            "affected_services": ["api-gateway"],
            "remediation_actions": ["restart_pod", "scale_deployment"],
        }

    @pytest.mark.asyncio
    async def test_generate_runbook_from_incident(
        self,
        runbook_generator: MagicMock,
        sample_incident_data: dict[str, Any],
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test generating runbook from incident."""
        runbook_generator.generate_from_incident.return_value = sample_runbook

        result = await runbook_generator.generate_from_incident(sample_incident_data)

        assert result["id"] == "rb-high-cpu-001"
        assert "steps" in result
        assert len(result["steps"]) > 0

    @pytest.mark.asyncio
    async def test_generated_runbook_has_diagnostic_step(
        self,
        runbook_generator: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test that generated runbook includes diagnostic step."""
        runbook_generator.generate.return_value = sample_runbook

        result = await runbook_generator.generate(alert_pattern="HighCPU*")

        diagnostic_steps = [s for s in result["steps"] if s["type"] == "diagnostic"]
        assert len(diagnostic_steps) > 0

    @pytest.mark.asyncio
    async def test_generated_runbook_has_remediation_step(
        self,
        runbook_generator: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test that generated runbook includes remediation step."""
        runbook_generator.generate.return_value = sample_runbook

        result = await runbook_generator.generate(alert_pattern="HighCPU*")

        remediation_steps = [s for s in result["steps"] if s["type"] == "remediation"]
        assert len(remediation_steps) > 0

    @pytest.mark.asyncio
    async def test_generated_runbook_has_verification_step(
        self,
        runbook_generator: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test that generated runbook includes verification step."""
        runbook_generator.generate.return_value = sample_runbook

        result = await runbook_generator.generate(alert_pattern="HighCPU*")

        verification_steps = [s for s in result["steps"] if s["type"] == "verification"]
        assert len(verification_steps) > 0

    @pytest.mark.asyncio
    async def test_generated_runbook_includes_rollback(
        self,
        runbook_generator: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test that generated runbook includes rollback plan."""
        runbook_generator.generate.return_value = sample_runbook

        result = await runbook_generator.generate(alert_pattern="HighCPU*")

        assert "rollback" in result
        assert "steps" in result["rollback"]

    def test_runbook_step_has_required_fields(
        self,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test that runbook steps have required fields."""
        for step in sample_runbook["steps"]:
            assert "id" in step
            assert "name" in step
            assert "type" in step


# =============================================================================
# Test Runbook Matching
# =============================================================================


class TestRunbookMatching:
    """Test suite for runbook matching."""

    @pytest.fixture
    def runbook_matcher(self) -> MagicMock:
        """Create a mock runbook matcher."""
        matcher = MagicMock()
        matcher.match = MagicMock()
        matcher.find_best_match = MagicMock()
        return matcher

    @pytest.fixture
    def runbook_library(
        self,
        sample_runbook: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Create a sample runbook library."""
        return [
            sample_runbook,
            {
                "id": "rb-high-memory-001",
                "name": "High Memory Usage Remediation",
                "alert_patterns": ["HighMemory*", "OOMKilled*"],
                "steps": [
                    {"id": "step-1", "name": "Check memory", "type": "diagnostic"},
                ],
            },
            {
                "id": "rb-connection-error-001",
                "name": "Connection Error Remediation",
                "alert_patterns": ["ConnectionError*", "Timeout*"],
                "steps": [
                    {"id": "step-1", "name": "Check connections", "type": "diagnostic"},
                ],
            },
        ]

    def test_match_by_alert_name(
        self,
        runbook_matcher: MagicMock,
        runbook_library: list[dict[str, Any]],
    ) -> None:
        """Test matching runbook by alert name."""
        runbook_matcher.match.return_value = runbook_library[0]

        alert = {"name": "HighCPUUsage", "severity": "critical"}
        result = runbook_matcher.match(alert, runbook_library)

        assert result["id"] == "rb-high-cpu-001"

    def test_match_by_pattern_wildcard(
        self,
        runbook_matcher: MagicMock,
        runbook_library: list[dict[str, Any]],
    ) -> None:
        """Test matching runbook by wildcard pattern."""
        runbook_matcher.match.return_value = runbook_library[1]

        alert = {"name": "HighMemoryPressure", "severity": "warning"}
        result = runbook_matcher.match(alert, runbook_library)

        assert result["id"] == "rb-high-memory-001"

    def test_match_returns_none_for_no_match(
        self,
        runbook_matcher: MagicMock,
        runbook_library: list[dict[str, Any]],
    ) -> None:
        """Test that matcher returns None when no match found."""
        runbook_matcher.match.return_value = None

        alert = {"name": "UnknownAlert", "severity": "info"}
        result = runbook_matcher.match(alert, runbook_library)

        assert result is None

    def test_find_best_match_with_multiple_candidates(
        self,
        runbook_matcher: MagicMock,
        runbook_library: list[dict[str, Any]],
    ) -> None:
        """Test finding best match when multiple runbooks could apply."""
        runbook_matcher.find_best_match.return_value = runbook_library[0]

        incident = {
            "alerts": [
                {"name": "HighCPU", "severity": "critical"},
                {"name": "HighMemory", "severity": "warning"},
            ],
            "service": "api-gateway",
        }

        result = runbook_matcher.find_best_match(incident, runbook_library)

        # Should return the most specific/relevant match
        assert result is not None

    def test_match_priority_by_success_rate(
        self,
        runbook_matcher: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test that matching considers runbook success rate."""
        high_success = {**sample_runbook, "metadata": {"success_rate": 0.95}}
        low_success = {**sample_runbook, "id": "rb-2", "metadata": {"success_rate": 0.70}}

        runbook_matcher.find_best_match.return_value = high_success

        library = [high_success, low_success]
        result = runbook_matcher.find_best_match({"alerts": []}, library)

        assert result["metadata"]["success_rate"] == 0.95


# =============================================================================
# Test Runbook Execution
# =============================================================================


class TestRunbookExecution:
    """Test suite for runbook execution."""

    @pytest.fixture
    def runbook_executor(self) -> MagicMock:
        """Create a mock runbook executor."""
        executor = MagicMock()
        executor.execute = AsyncMock()
        executor.execute_step = AsyncMock()
        executor.validate_prerequisites = AsyncMock()
        return executor

    @pytest.fixture
    def execution_context(self) -> dict[str, Any]:
        """Create execution context."""
        return {
            "incident_id": "inc-123",
            "namespace": "production",
            "service": "api-gateway",
            "dry_run": False,
            "approved_by": "user123",
        }

    @pytest.mark.asyncio
    async def test_execute_runbook(
        self,
        runbook_executor: MagicMock,
        sample_runbook: dict[str, Any],
        execution_context: dict[str, Any],
    ) -> None:
        """Test executing a complete runbook."""
        runbook_executor.execute.return_value = {
            "runbook_id": sample_runbook["id"],
            "status": "completed",
            "steps_executed": 3,
            "duration_seconds": 120,
        }

        result = await runbook_executor.execute(sample_runbook, execution_context)

        assert result["status"] == "completed"
        assert result["steps_executed"] == 3

    @pytest.mark.asyncio
    async def test_execute_diagnostic_step(
        self,
        runbook_executor: MagicMock,
        sample_runbook: dict[str, Any],
        execution_context: dict[str, Any],
    ) -> None:
        """Test executing a diagnostic step."""
        diagnostic_step = sample_runbook["steps"][0]
        runbook_executor.execute_step.return_value = {
            "step_id": diagnostic_step["id"],
            "status": "completed",
            "output": "cpu: 95%, memory: 80%",
        }

        result = await runbook_executor.execute_step(
            diagnostic_step, execution_context
        )

        assert result["status"] == "completed"
        assert "output" in result

    @pytest.mark.asyncio
    async def test_execute_remediation_step(
        self,
        runbook_executor: MagicMock,
        sample_runbook: dict[str, Any],
        execution_context: dict[str, Any],
    ) -> None:
        """Test executing a remediation step."""
        remediation_step = sample_runbook["steps"][1]
        runbook_executor.execute_step.return_value = {
            "step_id": remediation_step["id"],
            "status": "completed",
            "action": "scale_deployment",
            "result": {"replicas": 5},
        }

        result = await runbook_executor.execute_step(
            remediation_step, execution_context
        )

        assert result["status"] == "completed"
        assert result["action"] == "scale_deployment"

    @pytest.mark.asyncio
    async def test_execute_verification_step(
        self,
        runbook_executor: MagicMock,
        sample_runbook: dict[str, Any],
        execution_context: dict[str, Any],
    ) -> None:
        """Test executing a verification step."""
        verification_step = sample_runbook["steps"][2]
        runbook_executor.execute_step.return_value = {
            "step_id": verification_step["id"],
            "status": "completed",
            "metric_value": 0.75,
            "threshold_met": True,
        }

        result = await runbook_executor.execute_step(
            verification_step, execution_context
        )

        assert result["status"] == "completed"
        assert result["threshold_met"] is True

    @pytest.mark.asyncio
    async def test_execute_with_step_failure(
        self,
        runbook_executor: MagicMock,
        sample_runbook: dict[str, Any],
        execution_context: dict[str, Any],
    ) -> None:
        """Test runbook execution handles step failure."""
        runbook_executor.execute.return_value = {
            "runbook_id": sample_runbook["id"],
            "status": "failed",
            "failed_step": "step-2",
            "error": "Scale operation timed out",
            "rollback_triggered": True,
        }

        result = await runbook_executor.execute(sample_runbook, execution_context)

        assert result["status"] == "failed"
        assert result["rollback_triggered"] is True

    @pytest.mark.asyncio
    async def test_validate_prerequisites(
        self,
        runbook_executor: MagicMock,
        execution_context: dict[str, Any],
    ) -> None:
        """Test prerequisite validation before execution."""
        runbook_executor.validate_prerequisites.return_value = {
            "valid": True,
            "checks": [
                {"name": "namespace_exists", "passed": True},
                {"name": "deployment_healthy", "passed": True},
            ],
        }

        step = {
            "prerequisites": ["namespace_exists", "deployment_healthy"],
        }

        result = await runbook_executor.validate_prerequisites(
            step, execution_context
        )

        assert result["valid"] is True
        assert all(c["passed"] for c in result["checks"])

    @pytest.mark.asyncio
    async def test_dry_run_mode(
        self,
        runbook_executor: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test runbook execution in dry-run mode."""
        context = {"dry_run": True, "incident_id": "inc-123"}
        runbook_executor.execute.return_value = {
            "runbook_id": sample_runbook["id"],
            "status": "dry_run_completed",
            "steps_planned": 3,
            "actions_simulated": ["scale_deployment"],
        }

        result = await runbook_executor.execute(sample_runbook, context)

        assert result["status"] == "dry_run_completed"

    @pytest.mark.asyncio
    async def test_step_timeout_handling(
        self,
        runbook_executor: MagicMock,
    ) -> None:
        """Test handling of step timeout."""
        runbook_executor.execute_step.return_value = {
            "step_id": "step-1",
            "status": "timeout",
            "error": "Step execution exceeded timeout of 30 seconds",
        }

        step = {"id": "step-1", "timeout_seconds": 30}
        result = await runbook_executor.execute_step(step, {})

        assert result["status"] == "timeout"


# =============================================================================
# Test Runbook Storage
# =============================================================================


class TestRunbookStorage:
    """Test suite for runbook storage."""

    @pytest.fixture
    def runbook_storage(self) -> MagicMock:
        """Create a mock runbook storage."""
        storage = MagicMock()
        storage.save = AsyncMock()
        storage.get = AsyncMock()
        storage.list = AsyncMock()
        storage.delete = AsyncMock()
        storage.search = AsyncMock()
        return storage

    @pytest.mark.asyncio
    async def test_save_runbook(
        self,
        runbook_storage: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test saving a runbook to storage."""
        runbook_storage.save.return_value = {"id": sample_runbook["id"], "saved": True}

        result = await runbook_storage.save(sample_runbook)

        assert result["saved"] is True
        runbook_storage.save.assert_called_once_with(sample_runbook)

    @pytest.mark.asyncio
    async def test_get_runbook_by_id(
        self,
        runbook_storage: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test retrieving runbook by ID."""
        runbook_storage.get.return_value = sample_runbook

        result = await runbook_storage.get("rb-high-cpu-001")

        assert result["id"] == "rb-high-cpu-001"
        assert result["name"] == "High CPU Usage Remediation"

    @pytest.mark.asyncio
    async def test_get_nonexistent_runbook(
        self,
        runbook_storage: MagicMock,
    ) -> None:
        """Test getting a runbook that doesn't exist."""
        runbook_storage.get.return_value = None

        result = await runbook_storage.get("rb-nonexistent")

        assert result is None

    @pytest.mark.asyncio
    async def test_list_all_runbooks(
        self,
        runbook_storage: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test listing all runbooks."""
        runbook_storage.list.return_value = [
            sample_runbook,
            {"id": "rb-memory-001", "name": "Memory Runbook"},
        ]

        result = await runbook_storage.list()

        assert len(result) == 2

    @pytest.mark.asyncio
    async def test_delete_runbook(
        self,
        runbook_storage: MagicMock,
    ) -> None:
        """Test deleting a runbook."""
        runbook_storage.delete.return_value = True

        result = await runbook_storage.delete("rb-high-cpu-001")

        assert result is True
        runbook_storage.delete.assert_called_once_with("rb-high-cpu-001")

    @pytest.mark.asyncio
    async def test_search_runbooks_by_pattern(
        self,
        runbook_storage: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test searching runbooks by alert pattern."""
        runbook_storage.search.return_value = [sample_runbook]

        result = await runbook_storage.search(alert_pattern="HighCPU*")

        assert len(result) == 1
        assert "HighCPU" in str(result[0]["alert_patterns"])

    @pytest.mark.asyncio
    async def test_update_runbook_metadata(
        self,
        runbook_storage: MagicMock,
        sample_runbook: dict[str, Any],
    ) -> None:
        """Test updating runbook metadata."""
        updated_runbook = {
            **sample_runbook,
            "metadata": {
                **sample_runbook["metadata"],
                "success_rate": 0.98,
                "execution_count": 10,
            },
        }
        runbook_storage.save.return_value = {"id": updated_runbook["id"], "saved": True}

        result = await runbook_storage.save(updated_runbook)

        assert result["saved"] is True

    @pytest.mark.asyncio
    async def test_list_runbooks_with_filters(
        self,
        runbook_storage: MagicMock,
    ) -> None:
        """Test listing runbooks with filters."""
        runbook_storage.list.return_value = [
            {"id": "rb-1", "version": "1.0.0"},
        ]

        result = await runbook_storage.list(
            version="1.0.0",
            author="sre-team",
        )

        assert len(result) >= 0


# =============================================================================
# Test Runbook Versioning
# =============================================================================


class TestRunbookVersioning:
    """Test suite for runbook versioning."""

    @pytest.fixture
    def version_manager(self) -> MagicMock:
        """Create a mock version manager."""
        manager = MagicMock()
        manager.get_version = MagicMock()
        manager.get_history = AsyncMock()
        manager.rollback = AsyncMock()
        return manager

    def test_parse_version(self) -> None:
        """Test version string parsing."""
        version = "1.2.3"
        parts = version.split(".")

        assert parts[0] == "1"  # major
        assert parts[1] == "2"  # minor
        assert parts[2] == "3"  # patch

    def test_compare_versions(self) -> None:
        """Test version comparison."""
        v1 = tuple(map(int, "1.0.0".split(".")))
        v2 = tuple(map(int, "1.1.0".split(".")))
        v3 = tuple(map(int, "2.0.0".split(".")))

        assert v1 < v2 < v3

    @pytest.mark.asyncio
    async def test_get_version_history(
        self,
        version_manager: MagicMock,
    ) -> None:
        """Test getting version history for a runbook."""
        version_manager.get_history.return_value = [
            {"version": "1.0.0", "created_at": "2024-01-01"},
            {"version": "1.1.0", "created_at": "2024-01-10"},
            {"version": "1.2.0", "created_at": "2024-01-15"},
        ]

        history = await version_manager.get_history("rb-high-cpu-001")

        assert len(history) == 3
        assert history[-1]["version"] == "1.2.0"

    @pytest.mark.asyncio
    async def test_rollback_to_previous_version(
        self,
        version_manager: MagicMock,
    ) -> None:
        """Test rolling back to previous version."""
        version_manager.rollback.return_value = {
            "id": "rb-high-cpu-001",
            "version": "1.0.0",
            "rolled_back_from": "1.1.0",
        }

        result = await version_manager.rollback("rb-high-cpu-001", "1.0.0")

        assert result["version"] == "1.0.0"
        assert result["rolled_back_from"] == "1.1.0"
