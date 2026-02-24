"""Incidents command for KubeAI CLI."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer
from rich.console import Console
from rich.prompt import Confirm

from kubeai.api import APIError, IncidentPriority, IncidentStatus, KubeAIClient
from kubeai.commands.config import get_profile_config
from kubeai.output.interactive import prompt_text
from kubeai.output.json import JSONOutput
from kubeai.output.table import TableOutput, print_error, print_info, print_success, print_warning

app = typer.Typer(help="Incident management commands")
console = Console()


@app.command("list")
def incidents_list(
    status: Annotated[
        str | None,
        typer.Option("--status", "-s", help="Filter by status (open/investigating/mitigating/resolved)"),
    ] = None,
    priority: Annotated[
        str | None,
        typer.Option("--priority", "-P", help="Filter by priority (P1/P2/P3/P4)"),
    ] = None,
    service: Annotated[
        str | None,
        typer.Option("--service", help="Filter by affected service"),
    ] = None,
    limit: Annotated[
        int,
        typer.Option("--limit", "-l", help="Maximum number of incidents to show"),
    ] = 50,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """List incidents with optional filters.

    Examples:
        kubeai incidents list                     # List all incidents
        kubeai incidents list --status open       # Only open incidents
        kubeai incidents list -P P1               # Only P1 incidents
        kubeai incidents list --service api       # Incidents affecting api service
        kubeai incidents list -o json             # JSON output
    """
    config = get_profile_config(profile or "default")

    # Parse status filter
    status_filter = None
    if status:
        try:
            status_filter = IncidentStatus(status.lower())
        except ValueError:
            valid = ", ".join([s.value for s in IncidentStatus])
            print_error(f"Invalid status: {status}", f"Valid values: {valid}")
            raise typer.Exit(1)

    # Parse priority filter
    priority_filter = None
    if priority:
        try:
            priority_filter = IncidentPriority(priority.upper())
        except ValueError:
            valid = ", ".join([p.value for p in IncidentPriority])
            print_error(f"Invalid priority: {priority}", f"Valid values: {valid}")
            raise typer.Exit(1)

    async def _run() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            incidents = await client.list_incidents(
                status=status_filter,
                priority=priority_filter,
                service=service,
                limit=limit,
            )

            if output == "json":
                JSONOutput.print_models(incidents)
            else:
                if incidents:
                    table = TableOutput.incidents_table(incidents)
                    console.print(table)
                    console.print(f"\n[dim]Showing {len(incidents)} incident(s)[/dim]")
                else:
                    console.print("[dim]No incidents found.[/dim]")

    try:
        asyncio.run(_run())
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("get")
def incidents_get(
    incident_id: Annotated[
        str,
        typer.Argument(help="Incident ID (e.g., INC-042 or inc-abc12345)"),
    ],
    timeline: Annotated[
        bool,
        typer.Option("--timeline", "-t", help="Show incident timeline"),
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
    """Get detailed information about an incident.

    Examples:
        kubeai incidents get INC-042              # Get incident details
        kubeai incidents get INC-042 --timeline   # Include timeline
        kubeai incidents get INC-042 -o json      # JSON output
    """
    config = get_profile_config(profile or "default")

    async def _run() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            incident = await client.get_incident(incident_id)

            if output == "json":
                JSONOutput.print_model(incident)
            else:
                # Print incident detail panel
                console.print(TableOutput.incident_detail_panel(incident))

                # Print timeline if requested
                if timeline and incident.timeline:
                    console.print()
                    console.print(TableOutput.incident_timeline(incident))

    try:
        asyncio.run(_run())
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("resolve")
def incidents_resolve(
    incident_id: Annotated[
        str,
        typer.Argument(help="Incident ID to resolve"),
    ],
    note: Annotated[
        str | None,
        typer.Option("--note", "-n", help="Resolution note"),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", "-f", help="Skip confirmation"),
    ] = False,
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Resolve an incident.

    Examples:
        kubeai incidents resolve INC-042 --note "Fixed by scaling replicas"
        kubeai incidents resolve INC-042 -f       # Skip confirmation
    """
    config = get_profile_config(profile or "default")

    # Get incident details first to confirm
    async def _get_incident() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            return await client.get_incident(incident_id)

    try:
        incident = asyncio.run(_get_incident())
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)

    # Check if already resolved
    if incident.status == IncidentStatus.RESOLVED:
        print_warning(f"Incident {incident_id} is already resolved.")
        raise typer.Exit(0)

    # Confirm resolution
    if not force:
        console.print(f"\n[bold]Incident:[/bold] {incident.title}")
        console.print(f"[bold]Priority:[/bold] {incident.priority.value}")
        console.print(f"[bold]Status:[/bold] {incident.status.value}")
        console.print()

        if not Confirm.ask(f"Resolve incident {incident_id}?"):
            console.print("[dim]Cancelled.[/dim]")
            raise typer.Exit(0)

        # Prompt for note if not provided
        if not note:
            note = prompt_text("Resolution note (optional)")

    # Resolve the incident
    async def _resolve() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            return await client.resolve_incident(incident_id, note=note)

    try:
        resolved = asyncio.run(_resolve())
        print_success(f"Incident {incident_id} has been resolved.")
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("note")
def incidents_note(
    incident_id: Annotated[
        str,
        typer.Argument(help="Incident ID"),
    ],
    note: Annotated[
        str,
        typer.Argument(help="Note to add to the incident"),
    ],
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Add a note to an incident timeline.

    Examples:
        kubeai incidents note INC-042 "Investigating database connection issues"
    """
    config = get_profile_config(profile or "default")

    async def _run() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            await client.add_incident_note(incident_id, note)

    try:
        asyncio.run(_run())
        print_success(f"Note added to incident {incident_id}.")
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("watch")
def incidents_watch(
    incident_id: Annotated[
        str | None,
        typer.Argument(help="Incident ID to watch (optional)"),
    ] = None,
    status: Annotated[
        str | None,
        typer.Option("--status", "-s", help="Filter by status"),
    ] = "open",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Watch incidents in real-time.

    Examples:
        kubeai incidents watch                    # Watch all open incidents
        kubeai incidents watch INC-042            # Watch specific incident
    """
    config = get_profile_config(profile or "default")

    status_filter = None
    if status:
        try:
            status_filter = IncidentStatus(status.lower())
        except ValueError:
            pass

    async def _watch_all() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            while True:
                console.clear()
                console.print("[bold cyan]Watching Incidents[/bold cyan] (Ctrl+C to stop)\n")

                incidents = await client.list_incidents(status=status_filter, limit=20)
                if incidents:
                    table = TableOutput.incidents_table(incidents)
                    console.print(table)
                else:
                    console.print("[dim]No incidents found.[/dim]")

                console.print(f"\n[dim]Last updated: {TableOutput.format_datetime(None)}[/dim]")
                await asyncio.sleep(10)

    async def _watch_one() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            while True:
                console.clear()
                console.print(f"[bold cyan]Watching Incident {incident_id}[/bold cyan] (Ctrl+C to stop)\n")

                incident = await client.get_incident(incident_id)
                console.print(TableOutput.incident_detail_panel(incident))

                if incident.timeline:
                    console.print()
                    console.print(TableOutput.incident_timeline(incident))

                await asyncio.sleep(5)

    try:
        if incident_id:
            asyncio.run(_watch_one())
        else:
            asyncio.run(_watch_all())
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped watching.[/dim]")
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("stats")
def incidents_stats(
    days: Annotated[
        int,
        typer.Option("--days", "-d", help="Number of days to analyze"),
    ] = 7,
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
) -> None:
    """Show incident statistics.

    Examples:
        kubeai incidents stats                    # Last 7 days
        kubeai incidents stats --days 30          # Last 30 days
    """
    console.print("[yellow]Incident statistics feature coming soon.[/yellow]")
    console.print("[dim]This will show MTTR, incident counts, and trends.[/dim]")
