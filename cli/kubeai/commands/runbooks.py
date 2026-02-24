"""Runbooks command for KubeAI CLI."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Confirm
from rich.table import Table
from rich.text import Text

from kubeai.api import APIError, KubeAIClient, Runbook, RunbookExecution
from kubeai.commands.config import get_profile_config
from kubeai.output.json import JSONOutput
from kubeai.output.table import TableOutput, print_error, print_info, print_success, print_warning

app = typer.Typer(help="Runbook management and execution")
console = Console()


def _print_runbook_detail(runbook: Runbook) -> None:
    """Print detailed runbook information."""
    content = Text()

    content.append("ID: ", style="bold")
    content.append(f"{runbook.id}\n", style="cyan")

    content.append("Name: ", style="bold")
    content.append(f"{runbook.name}\n")

    content.append("\nDescription:\n", style="bold")
    content.append(f"{runbook.description}\n")

    # Trigger conditions
    if runbook.trigger_conditions:
        content.append("\nTrigger Conditions:\n", style="bold yellow")
        for condition in runbook.trigger_conditions:
            content.append(f"  - {condition}\n")

    # Actions
    if runbook.actions:
        content.append("\nActions:\n", style="bold cyan")
        for i, action in enumerate(runbook.actions, 1):
            action_type = action.get("type", "unknown")
            action_desc = action.get("description", action.get("action", "Unknown action"))
            content.append(f"  {i}. ", style="bold")
            content.append(f"[{action_type}] ", style="dim")
            content.append(f"{action_desc}\n")

    # Metadata
    content.append("\nSettings:\n", style="bold")
    approval_text = "Required" if runbook.requires_approval else "Not required"
    approval_style = "yellow" if runbook.requires_approval else "green"
    content.append(f"  Approval: ", style="bold")
    content.append(f"{approval_text}\n", style=approval_style)

    content.append(f"  Cooldown: ", style="bold")
    content.append(f"{runbook.cooldown_minutes} minutes\n")

    content.append(f"  Executions: ", style="bold")
    content.append(f"{runbook.execution_count}\n")

    if runbook.last_executed:
        content.append(f"  Last Run: ", style="bold")
        content.append(f"{TableOutput.format_datetime(runbook.last_executed)}\n")

    console.print(Panel(
        content,
        title=f"[bold]Runbook: {runbook.name}[/bold]",
        border_style="cyan",
        padding=(1, 2),
    ))


@app.command("list")
def runbooks_list(
    service: Annotated[
        str | None,
        typer.Option("--service", "-s", help="Filter by target service"),
    ] = None,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """List available runbooks.

    Examples:
        kubeai runbooks list                      # List all runbooks
        kubeai runbooks list --service order-service  # Filter by service
        kubeai runbooks list -o json              # JSON output
    """
    config = get_profile_config(profile or "default")

    async def _run() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            runbooks = await client.list_runbooks(service=service)

            if output == "json":
                JSONOutput.print_models(runbooks)
            else:
                if runbooks:
                    table = TableOutput.runbooks_table(runbooks)
                    console.print(table)
                    console.print(f"\n[dim]{len(runbooks)} runbook(s) available[/dim]")
                else:
                    console.print("[dim]No runbooks found.[/dim]")

    try:
        asyncio.run(_run())
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("get")
def runbooks_get(
    runbook_id: Annotated[
        str,
        typer.Argument(help="Runbook ID"),
    ],
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Get detailed information about a runbook.

    Examples:
        kubeai runbooks get memory-leak-playbook
        kubeai runbooks get memory-leak-playbook -o json
    """
    config = get_profile_config(profile or "default")

    async def _run() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            runbook = await client.get_runbook(runbook_id)

            if output == "json":
                JSONOutput.print_model(runbook)
            else:
                _print_runbook_detail(runbook)

    try:
        asyncio.run(_run())
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("run")
def runbooks_run(
    runbook_id: Annotated[
        str,
        typer.Argument(help="Runbook ID to execute"),
    ],
    service: Annotated[
        str | None,
        typer.Option("--service", "-s", help="Target service for the runbook"),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", "-d", help="Simulate execution without making changes"),
    ] = False,
    force: Annotated[
        bool,
        typer.Option("--force", "-f", help="Skip confirmation prompts"),
    ] = False,
    wait: Annotated[
        bool,
        typer.Option("--wait/--no-wait", "-w", help="Wait for execution to complete"),
    ] = True,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Execute a runbook.

    Examples:
        kubeai runbooks run memory-leak-playbook --service order-service
        kubeai runbooks run pod-restart-playbook -s api-gateway --dry-run
        kubeai runbooks run scale-up-playbook -s order-service -f
    """
    config = get_profile_config(profile or "default")

    # Get runbook details first
    async def _get_runbook() -> Runbook:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            return await client.get_runbook(runbook_id)

    try:
        runbook = asyncio.run(_get_runbook())
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)

    # Confirmation
    if not force:
        console.print()
        console.print(f"[bold]Runbook:[/bold] {runbook.name}")
        console.print(f"[bold]Description:[/bold] {runbook.description}")
        if service:
            console.print(f"[bold]Target Service:[/bold] {service}")
        if dry_run:
            console.print("[bold yellow]Mode:[/bold yellow] Dry run (no changes will be made)")
        else:
            console.print("[bold red]Mode:[/bold red] Live execution")

        console.print()
        console.print("[bold]Actions to be executed:[/bold]")
        for i, action in enumerate(runbook.actions, 1):
            console.print(f"  {i}. {action.get('description', action.get('action', 'Unknown'))}")

        console.print()

        if runbook.requires_approval and not dry_run:
            print_warning("This runbook requires approval for live execution.")

        if not Confirm.ask("Proceed with execution?"):
            console.print("[dim]Cancelled.[/dim]")
            raise typer.Exit(0)

    # Execute runbook
    async def _execute() -> RunbookExecution:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 300.0),  # Longer timeout for execution
        ) as client:
            return await client.execute_runbook(
                runbook_id=runbook_id,
                service=service,
                dry_run=dry_run,
            )

    async def _wait_for_completion(execution_id: str) -> RunbookExecution:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            while True:
                execution = await client.get_execution_status(execution_id)
                if execution.status.lower() in ("completed", "failed", "cancelled"):
                    return execution
                await asyncio.sleep(2)

    try:
        # Start execution
        with Progress(
            SpinnerColumn(),
            TextColumn("[cyan]Starting runbook execution..."),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task("execute", total=None)
            execution = asyncio.run(_execute())

        if output == "json" and not wait:
            JSONOutput.print_model(execution)
            return

        console.print()
        console.print(f"[green]Execution started:[/green] {execution.execution_id}")

        # Wait for completion if requested
        if wait and execution.status.lower() == "running":
            with Progress(
                SpinnerColumn(),
                TextColumn("[cyan]Waiting for execution to complete... ({task.fields[steps]})"),
                console=console,
                transient=True,
            ) as progress:
                task = progress.add_task(
                    "wait",
                    total=None,
                    steps=f"{execution.steps_completed}/{execution.steps_total}",
                )

                async def _wait_with_updates() -> RunbookExecution:
                    async with KubeAIClient(
                        base_url=config.get("api_url", "http://localhost:8080"),
                        api_key=config.get("api_key"),
                        timeout=config.get("timeout", 30.0),
                    ) as client:
                        while True:
                            exec_status = await client.get_execution_status(execution.execution_id)
                            progress.update(
                                task,
                                steps=f"{exec_status.steps_completed}/{exec_status.steps_total}",
                            )
                            if exec_status.status.lower() in ("completed", "failed", "cancelled"):
                                return exec_status
                            await asyncio.sleep(2)

                execution = asyncio.run(_wait_with_updates())

        # Print final result
        if output == "json":
            JSONOutput.print_model(execution)
        else:
            console.print()
            console.print(TableOutput.runbook_execution_panel(execution))

            if execution.status.lower() == "completed":
                print_success("Runbook execution completed successfully.")
            elif execution.status.lower() == "failed":
                print_error("Runbook execution failed.", execution.error)
            else:
                print_info(f"Execution status: {execution.status}")

    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("status")
def runbooks_status(
    execution_id: Annotated[
        str,
        typer.Argument(help="Execution ID to check"),
    ],
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output format (table/json)"),
    ] = "table",
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Check the status of a runbook execution.

    Examples:
        kubeai runbooks status exec-abc123
    """
    config = get_profile_config(profile or "default")

    async def _run() -> None:
        async with KubeAIClient(
            base_url=config.get("api_url", "http://localhost:8080"),
            api_key=config.get("api_key"),
            timeout=config.get("timeout", 30.0),
        ) as client:
            execution = await client.get_execution_status(execution_id)

            if output == "json":
                JSONOutput.print_model(execution)
            else:
                console.print(TableOutput.runbook_execution_panel(execution))

    try:
        asyncio.run(_run())
    except APIError as e:
        print_error(e.message, e.detail)
        raise typer.Exit(1)


@app.command("history")
def runbooks_history(
    runbook_id: Annotated[
        str | None,
        typer.Argument(help="Runbook ID (optional)"),
    ] = None,
    limit: Annotated[
        int,
        typer.Option("--limit", "-l", help="Maximum number of executions to show"),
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
    """Show runbook execution history.

    Examples:
        kubeai runbooks history                           # All executions
        kubeai runbooks history memory-leak-playbook      # Specific runbook
    """
    console.print("[yellow]Runbook history feature coming soon.[/yellow]")
    console.print("[dim]This will show past executions and their outcomes.[/dim]")
