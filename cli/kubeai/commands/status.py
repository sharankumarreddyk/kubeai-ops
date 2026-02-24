"""Status command for KubeAI CLI."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from kubeai.api import APIError, KubeAIClient, ServiceHealth, ServiceStatus
from kubeai.commands.config import get_profile_config
from kubeai.output.json import JSONOutput
from kubeai.output.table import TableOutput, print_error

app = typer.Typer(help="Show cluster and service health status")
console = Console()


async def _get_status(
    client: KubeAIClient,
    namespace: str | None = None,
    service: str | None = None,
) -> tuple[dict | None, list[ServiceHealth]]:
    """Get cluster and service status."""
    cluster_status = None
    services = []

    try:
        if service:
            # Get specific service
            svc = await client.get_service_status(service, namespace=namespace)
            services = [svc]
        else:
            # Get all services
            services = await client.get_services_status(namespace=namespace)

        # Get cluster status
        try:
            cluster_status = await client.get_cluster_status()
        except APIError:
            # Cluster status endpoint may not be available
            pass

    except APIError as e:
        raise e

    return cluster_status, services


def _print_cluster_status(status: dict) -> None:
    """Print cluster status panel."""
    content = Text()

    # Overall health
    health = status.get("health", "unknown")
    health_style = TableOutput.status_style(health)
    content.append("Overall Health: ", style="bold")
    content.append(f"{health.upper()}\n", style=health_style)

    # Node stats
    nodes = status.get("nodes", {})
    content.append("\nNodes: ", style="bold")
    content.append(f"{nodes.get('ready', 0)}/{nodes.get('total', 0)} ready\n")

    # Workload stats
    workloads = status.get("workloads", {})
    content.append("Pods: ", style="bold")
    content.append(f"{workloads.get('pods_running', 0)} running, ")
    content.append(f"{workloads.get('pods_pending', 0)} pending\n")

    content.append("Deployments: ", style="bold")
    content.append(f"{workloads.get('deployments_healthy', 0)}/{workloads.get('deployments_total', 0)} healthy\n")

    # Resource usage
    resources = status.get("resources", {})
    if resources:
        cpu_usage = resources.get("cpu_usage_percent", 0)
        mem_usage = resources.get("memory_usage_percent", 0)

        cpu_style = "red" if cpu_usage > 80 else "yellow" if cpu_usage > 60 else "green"
        mem_style = "red" if mem_usage > 80 else "yellow" if mem_usage > 60 else "green"

        content.append("\nCluster Resources:\n", style="bold")
        content.append(f"  CPU: ", style="bold")
        content.append(f"{cpu_usage:.1f}%\n", style=cpu_style)
        content.append(f"  Memory: ", style="bold")
        content.append(f"{mem_usage:.1f}%\n", style=mem_style)

    # Active alerts
    alerts = status.get("alerts", {})
    if alerts:
        critical = alerts.get("critical", 0)
        warning = alerts.get("warning", 0)

        content.append("\nActive Alerts: ", style="bold")
        if critical > 0:
            content.append(f"{critical} critical", style="red bold")
            if warning > 0:
                content.append(", ")
        if warning > 0:
            content.append(f"{warning} warning", style="yellow")
        if critical == 0 and warning == 0:
            content.append("None", style="green")
        content.append("\n")

    console.print(Panel(
        content,
        title="[bold]Cluster Status[/bold]",
        border_style="cyan",
        padding=(1, 2),
    ))


def _print_services_summary(services: list[ServiceHealth]) -> None:
    """Print a summary of service statuses."""
    healthy = sum(1 for s in services if s.status == ServiceStatus.HEALTHY)
    degraded = sum(1 for s in services if s.status == ServiceStatus.DEGRADED)
    critical = sum(1 for s in services if s.status == ServiceStatus.CRITICAL)
    unknown = sum(1 for s in services if s.status == ServiceStatus.UNKNOWN)

    summary = Text()
    summary.append(f"Total: {len(services)} services  |  ")
    summary.append(f"Healthy: {healthy}", style="green")
    summary.append("  |  ")
    if degraded > 0:
        summary.append(f"Degraded: {degraded}", style="yellow")
    else:
        summary.append(f"Degraded: {degraded}", style="dim")
    summary.append("  |  ")
    if critical > 0:
        summary.append(f"Critical: {critical}", style="red bold")
    else:
        summary.append(f"Critical: {critical}", style="dim")
    if unknown > 0:
        summary.append(f"  |  Unknown: {unknown}", style="dim")

    console.print(summary)
    console.print()


@app.callback(invoke_without_command=True)
def status(
    ctx: typer.Context,
    namespace: Annotated[
        str | None,
        typer.Option("--namespace", "-n", help="Filter by Kubernetes namespace"),
    ] = None,
    service: Annotated[
        str | None,
        typer.Option("--service", "-s", help="Show status for a specific service"),
    ] = None,
    watch: Annotated[
        bool,
        typer.Option("--watch", "-w", help="Watch for changes (refresh every 5s)"),
    ] = False,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Show cluster and service health status.

    Examples:
        kubeai status                    # Show all services
        kubeai status -n production      # Filter by namespace
        kubeai status -s order-service   # Specific service
        kubeai status -w                 # Watch mode
        kubeai status -o json            # JSON output
    """
    if ctx.invoked_subcommand is not None:
        return

    config = get_profile_config(profile or "default")

    async def _run() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            try:
                cluster_status, services = await _get_status(client, namespace, service)

                if output == "json":
                    data = {
                        "cluster": cluster_status,
                        "services": [s.model_dump() for s in services],
                    }
                    JSONOutput.print(data)
                else:
                    # Print cluster status if available
                    if cluster_status:
                        _print_cluster_status(cluster_status)
                        console.print()

                    # Print services summary
                    _print_services_summary(services)

                    # Print services table
                    if services:
                        table = TableOutput.services_table(services)
                        console.print(table)
                    else:
                        console.print("[dim]No services found.[/dim]")

            except APIError as e:
                print_error(e.message, e.detail)
                raise typer.Exit(1)

    if watch:
        try:
            while True:
                console.clear()
                asyncio.run(_run())
                console.print("\n[dim]Press Ctrl+C to stop watching. Refreshing in 5s...[/dim]")
                import time
                time.sleep(5)
        except KeyboardInterrupt:
            console.print("\n[dim]Stopped watching.[/dim]")
    else:
        asyncio.run(_run())


@app.command("summary")
def status_summary(
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
) -> None:
    """Show a quick status summary."""
    config = get_profile_config(profile or "default")

    async def _run() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            try:
                cluster_status, services = await _get_status(client)

                if output == "json":
                    summary = {
                        "cluster_health": cluster_status.get("health") if cluster_status else "unknown",
                        "services_total": len(services),
                        "services_healthy": sum(1 for s in services if s.status == ServiceStatus.HEALTHY),
                        "services_degraded": sum(1 for s in services if s.status == ServiceStatus.DEGRADED),
                        "services_critical": sum(1 for s in services if s.status == ServiceStatus.CRITICAL),
                    }
                    JSONOutput.print(summary)
                else:
                    # Quick one-line summary
                    healthy = sum(1 for s in services if s.status == ServiceStatus.HEALTHY)
                    degraded = sum(1 for s in services if s.status == ServiceStatus.DEGRADED)
                    critical = sum(1 for s in services if s.status == ServiceStatus.CRITICAL)

                    cluster_health = cluster_status.get("health", "unknown") if cluster_status else "unknown"
                    health_style = TableOutput.status_style(cluster_health)

                    status_line = Text()
                    status_line.append("Cluster: ", style="bold")
                    status_line.append(f"{cluster_health.upper()}", style=health_style)
                    status_line.append("  |  Services: ")
                    status_line.append(f"{healthy} OK", style="green")
                    if degraded > 0:
                        status_line.append(f", {degraded} degraded", style="yellow")
                    if critical > 0:
                        status_line.append(f", {critical} critical", style="red bold")

                    console.print(status_line)

            except APIError as e:
                print_error(e.message, e.detail)
                raise typer.Exit(1)

    asyncio.run(_run())
