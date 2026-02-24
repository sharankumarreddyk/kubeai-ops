"""Diagnose command for KubeAI CLI."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.text import Text

from kubeai.api import APIError, DiagnosisResult, KubeAIClient
from kubeai.commands.config import get_profile_config
from kubeai.output.json import JSONOutput
from kubeai.output.table import TableOutput, print_error, print_info

app = typer.Typer(help="AI-powered service diagnosis")
console = Console()


def _print_diagnosis_result(diagnosis: DiagnosisResult, deep: bool = False) -> None:
    """Print diagnosis result in a formatted panel."""
    console.print(TableOutput.diagnosis_panel(diagnosis))

    # Print detailed analysis for deep diagnosis
    if deep:
        console.print()

        # Log analysis
        if diagnosis.log_analysis:
            _print_log_analysis(diagnosis.log_analysis)

        # Metric analysis
        if diagnosis.metric_analysis:
            _print_metric_analysis(diagnosis.metric_analysis)

        # Trace analysis
        if diagnosis.trace_analysis:
            _print_trace_analysis(diagnosis.trace_analysis)


def _print_log_analysis(analysis: dict) -> None:
    """Print log analysis results."""
    content = Text()

    error_patterns = analysis.get("error_patterns", [])
    if error_patterns:
        content.append("Error Patterns Found:\n", style="bold red")
        for pattern in error_patterns[:10]:
            content.append(f"  - {pattern.get('pattern', 'Unknown')}")
            content.append(f" ({pattern.get('count', 0)} occurrences)\n", style="dim")

    anomalies = analysis.get("anomalies", [])
    if anomalies:
        content.append("\nLog Anomalies:\n", style="bold yellow")
        for anomaly in anomalies[:5]:
            content.append(f"  - {anomaly}\n")

    recent_errors = analysis.get("recent_errors", [])
    if recent_errors:
        content.append("\nRecent Errors:\n", style="bold")
        for error in recent_errors[:5]:
            content.append(f"  [{error.get('timestamp', 'N/A')}] ", style="dim")
            content.append(f"{error.get('message', 'Unknown error')}\n")

    if content:
        console.print(Panel(
            content,
            title="[bold]Log Analysis[/bold]",
            border_style="yellow",
            padding=(1, 2),
        ))


def _print_metric_analysis(analysis: dict) -> None:
    """Print metric analysis results."""
    content = Text()

    # Thresholds exceeded
    thresholds = analysis.get("thresholds_exceeded", [])
    if thresholds:
        content.append("Thresholds Exceeded:\n", style="bold red")
        for threshold in thresholds:
            content.append(f"  - {threshold.get('metric', 'Unknown')}: ")
            content.append(f"{threshold.get('value', 'N/A')} ", style="red")
            content.append(f"(threshold: {threshold.get('threshold', 'N/A')})\n", style="dim")

    # Trends
    trends = analysis.get("trends", [])
    if trends:
        content.append("\nMetric Trends:\n", style="bold")
        for trend in trends:
            trend_style = "red" if trend.get("direction") == "increasing" else "green" if trend.get("direction") == "decreasing" else "yellow"
            content.append(f"  - {trend.get('metric', 'Unknown')}: ")
            content.append(f"{trend.get('direction', 'stable')}", style=trend_style)
            if trend.get("rate"):
                content.append(f" ({trend.get('rate')})", style="dim")
            content.append("\n")

    # Correlations
    correlations = analysis.get("correlations", [])
    if correlations:
        content.append("\nMetric Correlations:\n", style="bold cyan")
        for corr in correlations[:3]:
            content.append(f"  - {corr}\n")

    if content:
        console.print(Panel(
            content,
            title="[bold]Metric Analysis[/bold]",
            border_style="cyan",
            padding=(1, 2),
        ))


def _print_trace_analysis(analysis: dict) -> None:
    """Print trace analysis results."""
    content = Text()

    # Slow traces
    slow_traces = analysis.get("slow_traces", [])
    if slow_traces:
        content.append("Slow Traces:\n", style="bold yellow")
        for trace in slow_traces[:5]:
            content.append(f"  - {trace.get('trace_id', 'Unknown')}: ")
            content.append(f"{trace.get('duration_ms', 0):.0f}ms ", style="yellow")
            content.append(f"({trace.get('operation', 'Unknown operation')})\n", style="dim")

    # Error traces
    error_traces = analysis.get("error_traces", [])
    if error_traces:
        content.append("\nError Traces:\n", style="bold red")
        for trace in error_traces[:5]:
            content.append(f"  - {trace.get('trace_id', 'Unknown')}: ")
            content.append(f"{trace.get('error', 'Unknown error')}\n", style="red")

    # Bottlenecks
    bottlenecks = analysis.get("bottlenecks", [])
    if bottlenecks:
        content.append("\nBottlenecks Identified:\n", style="bold")
        for bottleneck in bottlenecks:
            content.append(f"  - {bottleneck.get('service', 'Unknown')}: ")
            content.append(f"{bottleneck.get('description', 'Unknown bottleneck')}\n")

    if content:
        console.print(Panel(
            content,
            title="[bold]Trace Analysis[/bold]",
            border_style="magenta",
            padding=(1, 2),
        ))


@app.callback(invoke_without_command=True)
def diagnose(
    ctx: typer.Context,
    service: Annotated[
        str,
        typer.Argument(help="Service name to diagnose"),
    ],
    namespace: Annotated[
        str | None,
        typer.Option("--namespace", "-n", help="Kubernetes namespace"),
    ] = None,
    deep: Annotated[
        bool,
        typer.Option("--deep", "-d", help="Perform deep analysis including logs and metrics"),
    ] = False,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
    timeout: Annotated[
        float | None,
        typer.Option("--timeout", "-t", help="Diagnosis timeout in seconds"),
    ] = None,
) -> None:
    """Run AI-powered diagnosis on a service.

    This command uses the AI incident agent to analyze the service's health,
    identify issues, determine root causes, and provide recommendations.

    Examples:
        kubeai diagnose order-service              # Quick diagnosis
        kubeai diagnose order-service --deep      # Deep analysis with logs/metrics
        kubeai diagnose order-service -n prod     # Specific namespace
        kubeai diagnose order-service -o json     # JSON output
    """
    if ctx.invoked_subcommand is not None:
        return

    config = get_profile_config(profile or "default")
    request_timeout = timeout or config.get("timeout", 60.0)

    # Use longer timeout for deep analysis
    if deep and request_timeout < 120:
        request_timeout = 120

    async def _run() -> DiagnosisResult:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=request_timeout,
        ) as client:
            return await client.diagnose_service(
                service=service,
                namespace=namespace,
                deep=deep,
            )

    # Show spinner while diagnosing
    analysis_type = "Deep analysis" if deep else "Quick analysis"

    with Progress(
        SpinnerColumn(),
        TextColumn(f"[cyan]Running {analysis_type.lower()} on {service}..."),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task("diagnose", total=None)

        try:
            diagnosis = asyncio.run(_run())
        except APIError as e:
            print_error(e.message, e.detail)
            raise typer.Exit(1)

    # Print results
    if output == "json":
        JSONOutput.print_model(diagnosis)
    else:
        console.print()
        _print_diagnosis_result(diagnosis, deep=deep)

        # Summary line
        console.print()
        if diagnosis.root_cause:
            confidence_str = f"{diagnosis.confidence:.0%}"
            console.print(f"[bold]Diagnosis complete.[/bold] Root cause identified with {confidence_str} confidence.")
        else:
            console.print("[bold yellow]Diagnosis complete.[/bold yellow] No definitive root cause identified.")

        if diagnosis.recommendations:
            print_info(f"Run 'kubeai runbooks list --service {service}' to see available runbooks.")


@app.command("history")
def diagnose_history(
    service: Annotated[
        str | None,
        typer.Argument(help="Service name (optional)"),
    ] = None,
    limit: Annotated[
        int,
        typer.Option("--limit", "-l", help="Maximum number of results"),
    ] = 10,
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
) -> None:
    """Show diagnosis history for a service."""
    config = get_profile_config(profile or "default")

    console.print("[yellow]Diagnosis history feature coming soon.[/yellow]")
    console.print("[dim]This will show past diagnoses and their outcomes.[/dim]")


@app.command("compare")
def diagnose_compare(
    service: Annotated[
        str,
        typer.Argument(help="Service name to compare"),
    ],
    baseline: Annotated[
        str | None,
        typer.Option("--baseline", "-b", help="Baseline time (e.g., '1h ago', 'yesterday')"),
    ] = "1h ago",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Compare current state with a baseline."""
    config = get_profile_config(profile or "default")

    console.print("[yellow]Diagnosis comparison feature coming soon.[/yellow]")
    console.print("[dim]This will compare current metrics/logs with a historical baseline.[/dim]")
