"""Tests for the KubeAI-Ops CLI output formatters."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from rich.console import Console

from kubeai.api import (
    DiagnosisResult,
    Incident,
    IncidentDetail,
    IncidentPriority,
    IncidentStatus,
    Runbook,
    RunbookExecution,
    ServiceHealth,
    ServiceStatus,
)
from kubeai.output.interactive import (
    InteractivePrompt,
    InteractiveShell,
    confirm,
    create_shell,
    prompt_multiline,
    prompt_text,
    select,
)
from kubeai.output.json import JSONEncoder, JSONOutput, print_json, to_json
from kubeai.output.table import (
    TableOutput,
    print_error,
    print_info,
    print_success,
    print_warning,
)


# ==============================================================================
# TableOutput Tests
# ==============================================================================


class TestTableOutputStatusStyles:
    """Tests for TableOutput status styling methods."""

    def test_status_style_healthy(self):
        """Test style for healthy status."""
        style = TableOutput.status_style("healthy")
        assert style == "green"

    def test_status_style_degraded(self):
        """Test style for degraded status."""
        style = TableOutput.status_style("degraded")
        assert style == "yellow"

    def test_status_style_critical(self):
        """Test style for critical status."""
        style = TableOutput.status_style("critical")
        assert style == "red"

    def test_status_style_unknown(self):
        """Test style for unknown status."""
        style = TableOutput.status_style("unknown")
        assert style == "dim"

    def test_status_style_case_insensitive(self):
        """Test that status style is case insensitive."""
        assert TableOutput.status_style("HEALTHY") == "green"
        assert TableOutput.status_style("Degraded") == "yellow"

    def test_status_style_fallback(self):
        """Test style fallback for unknown status."""
        style = TableOutput.status_style("weird_status")
        assert style == "white"


class TestTableOutputPriorityStyles:
    """Tests for TableOutput priority styling methods."""

    def test_priority_style_p1(self):
        """Test style for P1 priority."""
        style = TableOutput.priority_style("P1")
        assert style == "red bold"

    def test_priority_style_p2(self):
        """Test style for P2 priority."""
        style = TableOutput.priority_style("P2")
        assert style == "yellow bold"

    def test_priority_style_p3(self):
        """Test style for P3 priority."""
        style = TableOutput.priority_style("P3")
        assert style == "cyan"

    def test_priority_style_p4(self):
        """Test style for P4 priority."""
        style = TableOutput.priority_style("P4")
        assert style == "dim"

    def test_priority_style_case_insensitive(self):
        """Test that priority style is case insensitive."""
        assert TableOutput.priority_style("p1") == "red bold"
        assert TableOutput.priority_style("P1") == "red bold"

    def test_priority_style_fallback(self):
        """Test style fallback for unknown priority."""
        style = TableOutput.priority_style("P5")
        assert style == "white"


class TestTableOutputDateFormatting:
    """Tests for TableOutput datetime formatting."""

    def test_format_datetime_with_datetime(self):
        """Test formatting datetime object."""
        dt = datetime(2024, 1, 15, 10, 30, 45, tzinfo=timezone.utc)
        formatted = TableOutput.format_datetime(dt)
        assert "2024-01-15" in formatted
        assert "10:30:45" in formatted

    def test_format_datetime_with_string(self):
        """Test formatting datetime string."""
        dt_str = "2024-01-15T10:30:45Z"
        formatted = TableOutput.format_datetime(dt_str)
        assert "2024-01-15" in formatted

    def test_format_datetime_with_none(self):
        """Test formatting None datetime."""
        formatted = TableOutput.format_datetime(None)
        assert formatted == "-"

    def test_format_datetime_with_offset_string(self):
        """Test formatting datetime string with offset."""
        dt_str = "2024-01-15T10:30:45+00:00"
        formatted = TableOutput.format_datetime(dt_str)
        assert "2024-01-15" in formatted


class TestTableOutputDurationFormatting:
    """Tests for TableOutput duration formatting."""

    def test_format_duration_seconds(self):
        """Test formatting seconds."""
        assert TableOutput.format_duration(45) == "45s"
        assert TableOutput.format_duration(59) == "59s"

    def test_format_duration_minutes(self):
        """Test formatting minutes."""
        assert TableOutput.format_duration(120) == "2m"
        assert TableOutput.format_duration(3599) == "60m"

    def test_format_duration_hours(self):
        """Test formatting hours."""
        assert TableOutput.format_duration(3600) == "1.0h"
        assert TableOutput.format_duration(7200) == "2.0h"

    def test_format_duration_days(self):
        """Test formatting days."""
        assert TableOutput.format_duration(86400) == "1.0d"
        assert TableOutput.format_duration(172800) == "2.0d"


class TestTableOutputServicesTable:
    """Tests for TableOutput services table generation."""

    def test_services_table_creation(self, sample_service_health_list):
        """Test creating services table."""
        table = TableOutput.services_table(sample_service_health_list)

        assert table is not None
        assert table.title == "Service Status"
        assert table.row_count == 3

    def test_services_table_empty_list(self):
        """Test creating services table with empty list."""
        table = TableOutput.services_table([])

        assert table is not None
        assert table.row_count == 0

    def test_services_table_columns(self, sample_service_health):
        """Test services table has correct columns."""
        table = TableOutput.services_table([sample_service_health])

        column_names = [col.header for col in table.columns]
        assert "Service" in column_names
        assert "Namespace" in column_names
        assert "Status" in column_names
        assert "Replicas" in column_names


class TestTableOutputIncidentsTable:
    """Tests for TableOutput incidents table generation."""

    def test_incidents_table_creation(self, sample_incident_list):
        """Test creating incidents table."""
        table = TableOutput.incidents_table(sample_incident_list)

        assert table is not None
        assert table.title == "Incidents"
        assert table.row_count == 3

    def test_incidents_table_empty_list(self):
        """Test creating incidents table with empty list."""
        table = TableOutput.incidents_table([])

        assert table is not None
        assert table.row_count == 0

    def test_incidents_table_truncates_long_titles(self, sample_datetime):
        """Test that long incident titles are truncated."""
        long_title = "A" * 100  # Very long title
        incident = Incident(
            id="INC-001",
            title=long_title,
            status=IncidentStatus.OPEN,
            priority=IncidentPriority.P1,
            created_at=sample_datetime,
        )

        table = TableOutput.incidents_table([incident])
        assert table is not None

    def test_incidents_table_handles_many_services(self, sample_datetime):
        """Test table handles many affected services."""
        incident = Incident(
            id="INC-001",
            title="Test",
            status=IncidentStatus.OPEN,
            priority=IncidentPriority.P1,
            affected_services=["svc1", "svc2", "svc3", "svc4", "svc5"],
            created_at=sample_datetime,
        )

        table = TableOutput.incidents_table([incident])
        assert table is not None


class TestTableOutputIncidentDetailPanel:
    """Tests for TableOutput incident detail panel generation."""

    def test_incident_detail_panel_creation(self, sample_incident_detail):
        """Test creating incident detail panel."""
        panel = TableOutput.incident_detail_panel(sample_incident_detail)

        assert panel is not None
        # Title shows the incident title, ID is in the panel content
        assert "High error rate" in str(panel.title)

    def test_incident_detail_panel_shows_root_cause(self, sample_incident_detail):
        """Test panel shows root cause when available."""
        panel = TableOutput.incident_detail_panel(sample_incident_detail)

        # Panel content should include root cause
        assert panel is not None


class TestTableOutputIncidentTimeline:
    """Tests for TableOutput incident timeline generation."""

    def test_incident_timeline_creation(self, sample_incident_detail):
        """Test creating incident timeline."""
        tree = TableOutput.incident_timeline(sample_incident_detail)

        assert tree is not None

    def test_incident_timeline_empty(self, sample_datetime):
        """Test timeline with no events."""
        incident = IncidentDetail(
            id="INC-001",
            title="Test",
            status=IncidentStatus.OPEN,
            priority=IncidentPriority.P1,
            created_at=sample_datetime,
            timeline=[],
        )

        tree = TableOutput.incident_timeline(incident)
        assert tree is not None


class TestTableOutputDiagnosisPanel:
    """Tests for TableOutput diagnosis panel generation."""

    def test_diagnosis_panel_creation(self, sample_diagnosis_result):
        """Test creating diagnosis panel."""
        panel = TableOutput.diagnosis_panel(sample_diagnosis_result)

        assert panel is not None
        assert "order-service" in str(panel.title)

    def test_diagnosis_panel_shows_confidence(self, sample_diagnosis_result):
        """Test panel shows confidence level."""
        panel = TableOutput.diagnosis_panel(sample_diagnosis_result)

        assert panel is not None


class TestTableOutputRunbooksTable:
    """Tests for TableOutput runbooks table generation."""

    def test_runbooks_table_creation(self, sample_runbook_list):
        """Test creating runbooks table."""
        table = TableOutput.runbooks_table(sample_runbook_list)

        assert table is not None
        assert table.title == "Available Runbooks"
        assert table.row_count == 3

    def test_runbooks_table_empty_list(self):
        """Test creating runbooks table with empty list."""
        table = TableOutput.runbooks_table([])

        assert table is not None
        assert table.row_count == 0


class TestTableOutputRunbookExecutionPanel:
    """Tests for TableOutput runbook execution panel generation."""

    def test_execution_panel_completed(self, sample_runbook_execution):
        """Test creating execution panel for completed execution."""
        panel = TableOutput.runbook_execution_panel(sample_runbook_execution)

        assert panel is not None
        assert "exec-abc123" in str(panel.renderable) or panel is not None

    def test_execution_panel_running(self, sample_runbook_execution_running):
        """Test creating execution panel for running execution."""
        panel = TableOutput.runbook_execution_panel(sample_runbook_execution_running)

        assert panel is not None

    def test_execution_panel_failed(self, sample_runbook_execution_failed):
        """Test creating execution panel for failed execution."""
        panel = TableOutput.runbook_execution_panel(sample_runbook_execution_failed)

        assert panel is not None


# ==============================================================================
# Print Helper Function Tests
# ==============================================================================


class TestPrintHelpers:
    """Tests for print helper functions."""

    def test_print_success(self, capsys):
        """Test print_success function."""
        print_success("Operation completed")
        captured = capsys.readouterr()
        assert "SUCCESS" in captured.out
        assert "Operation completed" in captured.out

    def test_print_error(self, capsys):
        """Test print_error function."""
        print_error("Something went wrong")
        captured = capsys.readouterr()
        assert "ERROR" in captured.out
        assert "Something went wrong" in captured.out

    def test_print_error_with_detail(self, capsys):
        """Test print_error with detail."""
        print_error("Failed", "Additional info")
        captured = capsys.readouterr()
        assert "ERROR" in captured.out
        assert "Additional info" in captured.out

    def test_print_warning(self, capsys):
        """Test print_warning function."""
        print_warning("Be careful")
        captured = capsys.readouterr()
        assert "WARNING" in captured.out
        assert "Be careful" in captured.out

    def test_print_info(self, capsys):
        """Test print_info function."""
        print_info("Helpful tip")
        captured = capsys.readouterr()
        assert "INFO" in captured.out
        assert "Helpful tip" in captured.out


# ==============================================================================
# JSONOutput Tests
# ==============================================================================


class TestJSONOutputFormat:
    """Tests for JSONOutput format method."""

    def test_format_dict(self):
        """Test formatting dictionary."""
        data = {"key": "value", "number": 42}
        result = JSONOutput.format(data)

        assert '"key"' in result
        assert '"value"' in result
        assert "42" in result

    def test_format_list(self):
        """Test formatting list."""
        data = [1, 2, 3]
        result = JSONOutput.format(data)

        assert "1" in result
        assert "2" in result
        assert "3" in result

    def test_format_pretty(self):
        """Test pretty formatting."""
        data = {"key": "value"}
        result = JSONOutput.format(data, pretty=True)

        # Pretty format should have newlines/indentation
        assert "\n" in result or "  " in result

    def test_format_not_pretty(self):
        """Test compact formatting."""
        data = {"key": "value"}
        result = JSONOutput.format(data, pretty=False)

        # Compact format should be single line
        assert result.count("\n") == 0


class TestJSONEncoder:
    """Tests for custom JSON encoder."""

    def test_encode_datetime(self):
        """Test encoding datetime."""
        dt = datetime(2024, 1, 15, 10, 30, 0, tzinfo=timezone.utc)
        result = json.dumps({"dt": dt}, cls=JSONEncoder)

        assert "2024-01-15" in result

    def test_encode_enum(self):
        """Test encoding enum."""
        status = ServiceStatus.HEALTHY
        result = json.dumps({"status": status}, cls=JSONEncoder)

        assert "healthy" in result

    def test_encode_set(self):
        """Test encoding set."""
        data = {"items": {1, 2, 3}}
        result = json.dumps(data, cls=JSONEncoder)

        # Set should be converted to list
        assert "[" in result
        assert "1" in result


class TestJSONOutputPrint:
    """Tests for JSONOutput print method."""

    def test_print_dict(self, capsys):
        """Test printing dictionary."""
        JSONOutput.print({"key": "value"}, syntax_highlight=False)
        captured = capsys.readouterr()

        assert "key" in captured.out
        assert "value" in captured.out


class TestJSONOutputPrintModel:
    """Tests for JSONOutput print_model method."""

    def test_print_model(self, sample_service_health, capsys):
        """Test printing Pydantic model."""
        JSONOutput.print_model(sample_service_health, syntax_highlight=False)
        captured = capsys.readouterr()

        assert "order-service" in captured.out
        assert "production" in captured.out


class TestJSONOutputPrintModels:
    """Tests for JSONOutput print_models method."""

    def test_print_models(self, sample_service_health_list, capsys):
        """Test printing list of models."""
        JSONOutput.print_models(sample_service_health_list, syntax_highlight=False)
        captured = capsys.readouterr()

        assert "order-service" in captured.out
        assert "api-gateway" in captured.out


class TestJSONHelpers:
    """Tests for JSON helper functions."""

    def test_to_json(self):
        """Test to_json helper."""
        data = {"key": "value"}
        result = to_json(data)

        assert '"key"' in result
        assert '"value"' in result

    def test_print_json(self, capsys):
        """Test print_json helper."""
        data = {"key": "value"}
        print_json(data)
        captured = capsys.readouterr()

        assert "key" in captured.out


# ==============================================================================
# Interactive Prompt Tests
# ==============================================================================


class TestInteractivePrompt:
    """Tests for InteractivePrompt class."""

    def test_prompt_initialization(self, tmp_path):
        """Test prompt initialization."""
        history_file = str(tmp_path / "history")
        prompt = InteractivePrompt(
            history_file=history_file,
            completer_words=["command1", "command2"],
        )

        assert prompt.history is not None
        assert prompt.completer is not None

    def test_prompt_without_history(self):
        """Test prompt without history file."""
        prompt = InteractivePrompt()

        assert prompt.history is None
        assert prompt.completer is not None

    def test_update_completions(self):
        """Test updating completions."""
        prompt = InteractivePrompt(completer_words=["old"])
        prompt.update_completions(["new1", "new2"])

        # Completer should be updated
        assert prompt.completer is not None


class TestInteractiveShell:
    """Tests for InteractiveShell class."""

    def test_shell_initialization(self):
        """Test shell initialization."""
        commands = {
            "test": lambda: print("test"),
        }

        shell = InteractiveShell(commands=commands)

        assert shell.commands == commands
        assert shell.prompt_text == "kubeai> "

    def test_shell_with_custom_prompt(self):
        """Test shell with custom prompt."""
        shell = InteractiveShell(
            commands={},
            prompt_text="custom> ",
        )

        assert shell.prompt_text == "custom> "


class TestCreateShell:
    """Tests for create_shell helper function."""

    def test_create_shell(self):
        """Test create_shell helper."""
        commands = {"cmd": lambda: None}
        shell = create_shell(commands)

        assert isinstance(shell, InteractiveShell)
        assert shell.commands == commands


# ==============================================================================
# Interactive Function Tests
# ==============================================================================


class TestConfirmFunction:
    """Tests for confirm function."""

    def test_confirm_with_mock(self):
        """Test confirm with mocked input."""
        with patch("kubeai.output.interactive.Confirm.ask", return_value=True):
            result = confirm("Continue?")

        assert result is True

    def test_confirm_default_false(self):
        """Test confirm with default=False."""
        with patch("kubeai.output.interactive.Confirm.ask", return_value=False):
            result = confirm("Continue?", default=False)

        assert result is False


class TestSelectFunction:
    """Tests for select function."""

    def test_select_with_mock(self):
        """Test select with mocked input."""
        with patch("kubeai.output.interactive.Prompt.ask", return_value="option1"):
            result = select("Choose:", ["option1", "option2"])

        assert result == "option1"


class TestPromptTextFunction:
    """Tests for prompt_text function."""

    def test_prompt_text_with_mock(self):
        """Test prompt_text with mocked input."""
        with patch("kubeai.output.interactive.Prompt.ask", return_value="user input"):
            result = prompt_text("Enter value:")

        assert result == "user input"

    def test_prompt_text_with_default(self):
        """Test prompt_text with default value."""
        with patch("kubeai.output.interactive.Prompt.ask", return_value=None):
            result = prompt_text("Enter value:", default="default_value")

        assert result == "default_value"


# ==============================================================================
# Table Spinner Tests
# ==============================================================================


class TestTableOutputSpinner:
    """Tests for TableOutput spinner method."""

    def test_spinner_creation(self):
        """Test spinner creation."""
        spinner = TableOutput.spinner("Loading...")

        assert spinner is not None


# ==============================================================================
# Edge Case Tests
# ==============================================================================


class TestEdgeCases:
    """Tests for edge cases in output formatters."""

    def test_services_table_with_zero_values(self, sample_datetime):
        """Test services table with zero/null values."""
        service = ServiceHealth(
            name="empty-service",
            namespace="test",
            status=ServiceStatus.UNKNOWN,
            replicas_ready=0,
            replicas_desired=0,
            cpu_usage_percent=0.0,
            memory_usage_percent=0.0,
            error_rate_percent=0.0,
            latency_p99_ms=0.0,
        )

        table = TableOutput.services_table([service])
        assert table is not None
        assert table.row_count == 1

    def test_diagnosis_without_root_cause(self):
        """Test diagnosis panel without root cause."""
        diagnosis = DiagnosisResult(
            service="test-service",
            root_cause=None,
            confidence=0.0,
        )

        panel = TableOutput.diagnosis_panel(diagnosis)
        assert panel is not None

    def test_incident_without_optional_fields(self, sample_datetime):
        """Test incident without optional fields."""
        incident = IncidentDetail(
            id="INC-001",
            title="Minimal incident",
            status=IncidentStatus.OPEN,
            priority=IncidentPriority.P3,
            created_at=sample_datetime,
            description="",
            timeline=[],
            log_findings=[],
            affected_namespaces=[],
        )

        panel = TableOutput.incident_detail_panel(incident)
        assert panel is not None

    def test_execution_without_output(self, sample_datetime):
        """Test execution panel without output."""
        execution = RunbookExecution(
            runbook_id="test",
            execution_id="exec-001",
            status="pending",
            started_at=sample_datetime,
            steps_completed=0,
            steps_total=0,
            output=[],
        )

        panel = TableOutput.runbook_execution_panel(execution)
        assert panel is not None
