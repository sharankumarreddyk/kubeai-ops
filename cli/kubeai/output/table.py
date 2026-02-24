"""Rich table output formatting for KubeAI CLI."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

if TYPE_CHECKING:
    from kubeai.api import (
        DiagnosisResult,
        Incident,
        IncidentDetail,
        Runbook,
        RunbookExecution,
        ServiceHealth,
    )

console = Console()


class TableOutput:
    """Rich table output formatter."""

    STATUS_COLORS = {
        "healthy": "green",
        "degraded": "yellow",
        "critical": "red",
        "unknown": "dim",
        "open": "red",
        "investigating": "yellow",
        "mitigating": "cyan",
        "resolved": "green",
    }

    PRIORITY_COLORS = {
        "P1": "red bold",
        "P2": "yellow bold",
        "P3": "cyan",
        "P4": "dim",
    }

    @staticmethod
    def status_style(status: str) -> str:
        """Get style for a status value."""
        return TableOutput.STATUS_COLORS.get(status.lower(), "white")

    @staticmethod
    def priority_style(priority: str) -> str:
        """Get style for a priority value."""
        return TableOutput.PRIORITY_COLORS.get(priority.upper(), "white")

    @staticmethod
    def format_datetime(dt: datetime | str | None) -> str:
        """Format a datetime for display."""
        if dt is None:
            return "-"
        if isinstance(dt, str):
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def format_duration(seconds: float) -> str:
        """Format duration in human readable form."""
        if seconds < 60:
            return f"{seconds:.0f}s"
        elif seconds < 3600:
            return f"{seconds / 60:.0f}m"
        elif seconds < 86400:
            return f"{seconds / 3600:.1f}h"
        else:
            return f"{seconds / 86400:.1f}d"

    @classmethod
    def services_table(cls, services: list[ServiceHealth]) -> Table:
        """Create a table of service health status."""
        table = Table(
            title="Service Status",
            show_header=True,
            header_style="bold magenta",
            border_style="dim",
        )

        table.add_column("Service", style="cyan", no_wrap=True)
        table.add_column("Namespace", style="dim")
        table.add_column("Status", justify="center")
        table.add_column("Replicas", justify="center")
        table.add_column("CPU %", justify="right")
        table.add_column("Memory %", justify="right")
        table.add_column("Error Rate", justify="right")
        table.add_column("P99 Latency", justify="right")

        for service in services:
            status_text = Text(service.status.value.upper())
            status_text.stylize(cls.status_style(service.status.value))

            replicas = f"{service.replicas_ready}/{service.replicas_desired}"
            if service.replicas_ready < service.replicas_desired:
                replicas_style = "yellow"
            else:
                replicas_style = "green"

            cpu_style = "red" if service.cpu_usage_percent > 80 else "yellow" if service.cpu_usage_percent > 60 else "green"
            mem_style = "red" if service.memory_usage_percent > 80 else "yellow" if service.memory_usage_percent > 60 else "green"
            error_style = "red" if service.error_rate_percent > 1 else "yellow" if service.error_rate_percent > 0.1 else "green"

            table.add_row(
                service.name,
                service.namespace,
                status_text,
                Text(replicas, style=replicas_style),
                Text(f"{service.cpu_usage_percent:.1f}%", style=cpu_style),
                Text(f"{service.memory_usage_percent:.1f}%", style=mem_style),
                Text(f"{service.error_rate_percent:.2f}%", style=error_style),
                f"{service.latency_p99_ms:.0f}ms",
            )

        return table

    @classmethod
    def incidents_table(cls, incidents: list[Incident]) -> Table:
        """Create a table of incidents."""
        table = Table(
            title="Incidents",
            show_header=True,
            header_style="bold magenta",
            border_style="dim",
        )

        table.add_column("ID", style="cyan", no_wrap=True)
        table.add_column("Priority", justify="center")
        table.add_column("Status", justify="center")
        table.add_column("Title", max_width=40)
        table.add_column("Services")
        table.add_column("Created", style="dim")

        for incident in incidents:
            priority_text = Text(incident.priority.value)
            priority_text.stylize(cls.priority_style(incident.priority.value))

            status_text = Text(incident.status.value.upper())
            status_text.stylize(cls.status_style(incident.status.value))

            services = ", ".join(incident.affected_services[:3])
            if len(incident.affected_services) > 3:
                services += f" (+{len(incident.affected_services) - 3})"

            table.add_row(
                incident.id,
                priority_text,
                status_text,
                incident.title[:40] + "..." if len(incident.title) > 40 else incident.title,
                services or "-",
                cls.format_datetime(incident.created_at),
            )

        return table

    @classmethod
    def incident_detail_panel(cls, incident: IncidentDetail) -> Panel:
        """Create a detailed panel for an incident."""
        # Header
        priority_text = Text(incident.priority.value, style=cls.priority_style(incident.priority.value))
        status_text = Text(incident.status.value.upper(), style=cls.status_style(incident.status.value))

        content = Text()
        content.append("ID: ", style="bold")
        content.append(f"{incident.id}\n", style="cyan")
        content.append("Priority: ", style="bold")
        content.append_text(priority_text)
        content.append("  Status: ", style="bold")
        content.append_text(status_text)
        content.append("\n\n")

        # Description
        if incident.description:
            content.append("Description:\n", style="bold")
            content.append(f"{incident.description}\n\n")

        # Services
        content.append("Affected Services: ", style="bold")
        content.append(", ".join(incident.affected_services) if incident.affected_services else "None")
        content.append("\n")

        content.append("Affected Namespaces: ", style="bold")
        content.append(", ".join(incident.affected_namespaces) if incident.affected_namespaces else "None")
        content.append("\n\n")

        # Timestamps
        content.append("Created: ", style="bold")
        content.append(f"{cls.format_datetime(incident.created_at)}\n")
        if incident.resolved_at:
            content.append("Resolved: ", style="bold")
            content.append(f"{cls.format_datetime(incident.resolved_at)}\n")

        # Root cause and remediation
        if incident.root_cause:
            content.append("\nRoot Cause:\n", style="bold yellow")
            content.append(f"{incident.root_cause}\n")

        if incident.remediation_action:
            content.append("\nRemediation:\n", style="bold green")
            content.append(f"{incident.remediation_action}\n")

        # Log findings
        if incident.log_findings:
            content.append("\nLog Findings:\n", style="bold")
            for finding in incident.log_findings[:5]:
                content.append(f"  - {finding}\n")
            if len(incident.log_findings) > 5:
                content.append(f"  ... and {len(incident.log_findings) - 5} more\n", style="dim")

        return Panel(
            content,
            title=f"[bold]{incident.title}[/bold]",
            border_style="cyan",
            padding=(1, 2),
        )

    @classmethod
    def incident_timeline(cls, incident: IncidentDetail) -> Tree:
        """Create a timeline tree for an incident."""
        tree = Tree(f"[bold cyan]Timeline - {incident.id}[/bold cyan]")

        for event in incident.timeline:
            timestamp = cls.format_datetime(event.get("timestamp"))
            event_type = event.get("event_type", "unknown")
            description = event.get("description", "")
            actor = event.get("actor", "system")

            event_style = {
                "created": "green",
                "alert_added": "yellow",
                "alert_resolved": "green",
                "status_changed": "cyan",
                "root_cause_identified": "magenta",
                "remediation_started": "blue",
                "remediation_completed": "green",
                "resolved": "green bold",
            }.get(event_type, "white")

            node_text = Text()
            node_text.append(f"[{timestamp}] ", style="dim")
            node_text.append(f"{event_type.upper()}: ", style=event_style)
            node_text.append(description)
            node_text.append(f" ({actor})", style="dim")

            tree.add(node_text)

        return tree

    @classmethod
    def diagnosis_panel(cls, diagnosis: DiagnosisResult) -> Panel:
        """Create a diagnosis result panel."""
        content = Text()

        # Service and confidence
        content.append("Service: ", style="bold")
        content.append(f"{diagnosis.service}\n", style="cyan")

        if diagnosis.root_cause:
            confidence_style = "green" if diagnosis.confidence > 0.8 else "yellow" if diagnosis.confidence > 0.5 else "red"
            content.append("\nRoot Cause ", style="bold yellow")
            content.append(f"(confidence: ", style="dim")
            content.append(f"{diagnosis.confidence:.0%}", style=confidence_style)
            content.append("):\n", style="dim")
            content.append(f"{diagnosis.root_cause}\n")

        # Issues found
        if diagnosis.issues:
            content.append("\nIssues Found:\n", style="bold red")
            for issue in diagnosis.issues:
                severity = issue.get("severity", "unknown")
                severity_style = {"critical": "red", "warning": "yellow", "info": "blue"}.get(severity, "white")
                content.append(f"  [{severity.upper()}] ", style=severity_style)
                content.append(f"{issue.get('description', 'Unknown issue')}\n")

        # Recommendations
        if diagnosis.recommendations:
            content.append("\nRecommendations:\n", style="bold green")
            for i, rec in enumerate(diagnosis.recommendations, 1):
                content.append(f"  {i}. {rec}\n")

        # Related incidents
        if diagnosis.related_incidents:
            content.append("\nRelated Incidents: ", style="bold")
            content.append(", ".join(diagnosis.related_incidents), style="cyan")
            content.append("\n")

        return Panel(
            content,
            title=f"[bold]AI Diagnosis: {diagnosis.service}[/bold]",
            border_style="magenta",
            padding=(1, 2),
        )

    @classmethod
    def runbooks_table(cls, runbooks: list[Runbook]) -> Table:
        """Create a table of runbooks."""
        table = Table(
            title="Available Runbooks",
            show_header=True,
            header_style="bold magenta",
            border_style="dim",
        )

        table.add_column("ID", style="cyan", no_wrap=True)
        table.add_column("Name")
        table.add_column("Description", max_width=40)
        table.add_column("Approval", justify="center")
        table.add_column("Cooldown", justify="right")
        table.add_column("Executions", justify="right")
        table.add_column("Last Run", style="dim")

        for runbook in runbooks:
            approval_text = Text("Required", style="yellow") if runbook.requires_approval else Text("No", style="dim")

            table.add_row(
                runbook.id,
                runbook.name,
                runbook.description[:40] + "..." if len(runbook.description) > 40 else runbook.description,
                approval_text,
                f"{runbook.cooldown_minutes}m",
                str(runbook.execution_count),
                cls.format_datetime(runbook.last_executed),
            )

        return table

    @classmethod
    def runbook_execution_panel(cls, execution: RunbookExecution) -> Panel:
        """Create a runbook execution result panel."""
        content = Text()

        content.append("Execution ID: ", style="bold")
        content.append(f"{execution.execution_id}\n", style="cyan")
        content.append("Runbook: ", style="bold")
        content.append(f"{execution.runbook_id}\n")

        status_style = {
            "running": "yellow",
            "completed": "green",
            "failed": "red",
            "pending": "dim",
        }.get(execution.status.lower(), "white")

        content.append("Status: ", style="bold")
        content.append(f"{execution.status.upper()}\n", style=status_style)

        content.append("\nProgress: ", style="bold")
        content.append(f"{execution.steps_completed}/{execution.steps_total} steps\n")

        content.append("Started: ", style="bold")
        content.append(f"{cls.format_datetime(execution.started_at)}\n")

        if execution.completed_at:
            content.append("Completed: ", style="bold")
            content.append(f"{cls.format_datetime(execution.completed_at)}\n")

        if execution.error:
            content.append("\nError:\n", style="bold red")
            content.append(f"{execution.error}\n", style="red")

        if execution.output:
            content.append("\nOutput:\n", style="bold")
            for step in execution.output:
                step_status = step.get("status", "unknown")
                step_style = "green" if step_status == "success" else "red" if step_status == "failed" else "yellow"
                content.append(f"  [{step_status.upper()}] ", style=step_style)
                content.append(f"{step.get('action', 'Unknown action')}\n")
                if step.get("message"):
                    content.append(f"         {step.get('message')}\n", style="dim")

        return Panel(
            content,
            title="[bold]Runbook Execution[/bold]",
            border_style="cyan",
            padding=(1, 2),
        )

    @staticmethod
    def spinner(message: str) -> Progress:
        """Create a spinner progress indicator."""
        return Progress(
            SpinnerColumn(),
            TextColumn("[bold cyan]{task.description}"),
            console=console,
            transient=True,
        )


def print_success(message: str) -> None:
    """Print a success message."""
    console.print(f"[green bold]SUCCESS[/green bold] {message}")


def print_error(message: str, detail: str | None = None) -> None:
    """Print an error message."""
    console.print(f"[red bold]ERROR[/red bold] {message}")
    if detail:
        console.print(f"[dim]{detail}[/dim]")


def print_warning(message: str) -> None:
    """Print a warning message."""
    console.print(f"[yellow bold]WARNING[/yellow bold] {message}")


def print_info(message: str) -> None:
    """Print an info message."""
    console.print(f"[blue bold]INFO[/blue bold] {message}")
