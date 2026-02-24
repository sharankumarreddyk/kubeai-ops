"""KubeAI-Ops CLI - Main entry point."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from kubeai import __app_name__, __version__
from kubeai.api import APIError, KubeAIClient
from kubeai.commands import config, diagnose, incidents, runbooks, status
from kubeai.commands.config import get_config_dir, get_profile_config
from kubeai.output.interactive import InteractiveShell
from kubeai.output.table import print_error, print_info

# Create the main Typer app
app = typer.Typer(
    name=__app_name__,
    help="KubeAI-Ops CLI - AI-powered Kubernetes incident management",
    add_completion=True,
    no_args_is_help=True,
    rich_markup_mode="rich",
)

console = Console()

# Add subcommands
app.add_typer(status.app, name="status")
app.add_typer(diagnose.app, name="diagnose")
app.add_typer(incidents.app, name="incidents")
app.add_typer(runbooks.app, name="runbooks")
app.add_typer(config.app, name="config")


def version_callback(value: bool) -> None:
    """Print version and exit."""
    if value:
        console.print(f"{__app_name__} version {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool | None,
        typer.Option(
            "--version",
            "-v",
            help="Show version and exit.",
            callback=version_callback,
            is_eager=True,
        ),
    ] = None,
) -> None:
    """KubeAI-Ops CLI - AI-powered Kubernetes incident management.

    Use 'kubeai <command> --help' for detailed help on each command.

    [bold]Quick Start:[/bold]

    \b
    $ kubeai config init                          # Initialize configuration
    $ kubeai config set api-url http://api:8080   # Set API URL
    $ kubeai status                               # Check service status
    $ kubeai diagnose order-service               # AI diagnosis
    $ kubeai incidents list --status open         # List open incidents
    """
    pass


@app.command("shell")
def shell_command(
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Start an interactive KubeAI shell with auto-completion.

    The interactive shell provides quick access to all KubeAI commands
    with command history and auto-completion.

    Example:
        kubeai shell
    """
    cfg = get_profile_config(profile or "default")
    history_file = str(get_config_dir() / "history")

    # Define shell commands
    def cmd_status(*args: str) -> None:
        """Show service status."""
        namespace = None
        service = None
        i = 0
        while i < len(args):
            if args[i] in ("-n", "--namespace") and i + 1 < len(args):
                namespace = args[i + 1]
                i += 2
            elif args[i] in ("-s", "--service") and i + 1 < len(args):
                service = args[i + 1]
                i += 2
            else:
                i += 1

        # Run status command
        ctx = typer.Context(status.status)
        status.status(ctx, namespace=namespace, service=service, watch=False, output="table", profile=profile)

    def cmd_diagnose(*args: str) -> None:
        """Diagnose a service."""
        if not args:
            console.print("[red]Usage: diagnose <service> [--deep][/red]")
            return

        service_name = args[0]
        deep = "--deep" in args or "-d" in args
        ctx = typer.Context(diagnose.diagnose)
        diagnose.diagnose(ctx, service=service_name, deep=deep, output="table", profile=profile)

    def cmd_incidents(*args: str) -> None:
        """List or manage incidents."""
        if not args:
            incidents.incidents_list(output="table", profile=profile)
            return

        subcommand = args[0]
        if subcommand == "list":
            status_filter = None
            for i, arg in enumerate(args):
                if arg in ("-s", "--status") and i + 1 < len(args):
                    status_filter = args[i + 1]
            incidents.incidents_list(status=status_filter, output="table", profile=profile)
        elif subcommand == "get" and len(args) > 1:
            incidents.incidents_get(args[1], output="table", profile=profile)
        else:
            console.print("[yellow]Usage: incidents [list|get <id>][/yellow]")

    def cmd_runbooks(*args: str) -> None:
        """List or run runbooks."""
        if not args:
            runbooks.runbooks_list(output="table", profile=profile)
            return

        subcommand = args[0]
        if subcommand == "list":
            runbooks.runbooks_list(output="table", profile=profile)
        elif subcommand == "run" and len(args) > 1:
            service = None
            for i, arg in enumerate(args):
                if arg in ("-s", "--service") and i + 1 < len(args):
                    service = args[i + 1]
            runbooks.runbooks_run(
                args[1],
                service=service,
                dry_run="--dry-run" in args,
                force=False,
                output="table",
                profile=profile,
            )
        else:
            console.print("[yellow]Usage: runbooks [list|run <id> --service <name>][/yellow]")

    def cmd_config(*args: str) -> None:
        """Show or set configuration."""
        if not args:
            config.config_show()
            return

        subcommand = args[0]
        if subcommand == "show":
            config.config_show()
        elif subcommand == "set" and len(args) > 2:
            config.config_set(args[1], args[2])
        else:
            console.print("[yellow]Usage: config [show|set <key> <value>][/yellow]")

    def cmd_health(*args: str) -> None:
        """Check API health."""
        async def _check() -> None:
            async with KubeAIClient(
                base_url=cfg.get("api_url", "http://localhost:8080"),
                api_key=cfg.get("api_key"),
                timeout=cfg.get("timeout", 10.0),
            ) as client:
                try:
                    result = await client.health_check()
                    console.print(f"[green]API is healthy[/green]: {result}")
                except APIError as e:
                    print_error(e.message, e.detail)

        asyncio.run(_check())

    def cmd_clear(*args: str) -> None:
        """Clear the screen."""
        console.clear()

    commands = {
        "status": cmd_status,
        "diagnose": cmd_diagnose,
        "incidents": cmd_incidents,
        "runbooks": cmd_runbooks,
        "config": cmd_config,
        "health": cmd_health,
        "clear": cmd_clear,
    }

    # Print banner
    banner = Text()
    banner.append("KubeAI-Ops Interactive Shell\n", style="bold cyan")
    banner.append(f"Version {__version__}\n", style="dim")
    banner.append(f"API: {cfg.get('api_url', 'http://localhost:8080')}\n", style="dim")
    console.print(Panel(banner, border_style="cyan"))

    # Start shell
    shell = InteractiveShell(
        commands=commands,
        prompt_text="kubeai> ",
        history_file=history_file,
    )
    shell.run()


@app.command("health")
def health_command(
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Configuration profile to use"),
    ] = None,
) -> None:
    """Check KubeAI API health.

    Example:
        kubeai health
    """
    cfg = get_profile_config(profile or "default")

    async def _check() -> None:
        async with KubeAIClient(
            base_url=cfg.get("api_url", "http://localhost:8080"),
            api_key=cfg.get("api_key"),
            timeout=cfg.get("timeout", 10.0),
        ) as client:
            try:
                result = await client.health_check()
                console.print(f"[green bold]HEALTHY[/green bold]")
                console.print(f"API URL: {cfg.get('api_url', 'http://localhost:8080')}")
                if result:
                    for key, value in result.items():
                        console.print(f"  {key}: {value}")
            except APIError as e:
                print_error(e.message, e.detail)
                raise typer.Exit(1)

    asyncio.run(_check())


@app.command("completion")
def completion_command(
    shell: Annotated[
        str,
        typer.Argument(help="Shell type (bash/zsh/fish)"),
    ] = "bash",
) -> None:
    """Generate shell completion script.

    Examples:
        kubeai completion bash >> ~/.bashrc
        kubeai completion zsh >> ~/.zshrc
        kubeai completion fish > ~/.config/fish/completions/kubeai.fish
    """
    import subprocess

    try:
        if shell == "bash":
            result = subprocess.run(
                [sys.executable, "-m", "typer", "kubeai.main", "utils", "completion", "bash"],
                capture_output=True,
                text=True,
            )
        elif shell == "zsh":
            result = subprocess.run(
                [sys.executable, "-m", "typer", "kubeai.main", "utils", "completion", "zsh"],
                capture_output=True,
                text=True,
            )
        elif shell == "fish":
            result = subprocess.run(
                [sys.executable, "-m", "typer", "kubeai.main", "utils", "completion", "fish"],
                capture_output=True,
                text=True,
            )
        else:
            print_error(f"Unsupported shell: {shell}", "Supported shells: bash, zsh, fish")
            raise typer.Exit(1)

        if result.stdout:
            console.print(result.stdout)
        else:
            # Fallback completion script
            if shell == "bash":
                console.print(_generate_bash_completion())
            elif shell == "zsh":
                console.print(_generate_zsh_completion())
            else:
                console.print(_generate_fish_completion())

    except Exception as e:
        # Generate basic completion script as fallback
        if shell == "bash":
            console.print(_generate_bash_completion())
        elif shell == "zsh":
            console.print(_generate_zsh_completion())
        else:
            console.print(_generate_fish_completion())


def _generate_bash_completion() -> str:
    """Generate basic bash completion script."""
    return '''
_kubeai_completion() {
    local cur prev commands
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"
    commands="status diagnose incidents runbooks config shell health completion"

    case "${prev}" in
        kubeai)
            COMPREPLY=( $(compgen -W "${commands}" -- ${cur}) )
            return 0
            ;;
        incidents)
            COMPREPLY=( $(compgen -W "list get resolve note watch stats" -- ${cur}) )
            return 0
            ;;
        runbooks)
            COMPREPLY=( $(compgen -W "list get run status history" -- ${cur}) )
            return 0
            ;;
        config)
            COMPREPLY=( $(compgen -W "show set unset profiles create-profile delete-profile path init" -- ${cur}) )
            return 0
            ;;
        *)
            ;;
    esac
}
complete -F _kubeai_completion kubeai
'''


def _generate_zsh_completion() -> str:
    """Generate basic zsh completion script."""
    return '''
#compdef kubeai

_kubeai() {
    local -a commands
    commands=(
        'status:Show cluster and service health status'
        'diagnose:AI-powered service diagnosis'
        'incidents:Incident management commands'
        'runbooks:Runbook management and execution'
        'config:Manage KubeAI CLI configuration'
        'shell:Start interactive shell'
        'health:Check KubeAI API health'
        'completion:Generate shell completion script'
    )

    _arguments -C \\
        '1: :->command' \\
        '*:: :->args'

    case $state in
        command)
            _describe -t commands 'kubeai commands' commands
            ;;
        args)
            case $words[1] in
                incidents)
                    _values 'subcommand' 'list' 'get' 'resolve' 'note' 'watch' 'stats'
                    ;;
                runbooks)
                    _values 'subcommand' 'list' 'get' 'run' 'status' 'history'
                    ;;
                config)
                    _values 'subcommand' 'show' 'set' 'unset' 'profiles' 'create-profile' 'delete-profile' 'path' 'init'
                    ;;
            esac
            ;;
    esac
}

compdef _kubeai kubeai
'''


def _generate_fish_completion() -> str:
    """Generate basic fish completion script."""
    return '''
complete -c kubeai -f

complete -c kubeai -n "__fish_use_subcommand" -a "status" -d "Show cluster and service health status"
complete -c kubeai -n "__fish_use_subcommand" -a "diagnose" -d "AI-powered service diagnosis"
complete -c kubeai -n "__fish_use_subcommand" -a "incidents" -d "Incident management commands"
complete -c kubeai -n "__fish_use_subcommand" -a "runbooks" -d "Runbook management and execution"
complete -c kubeai -n "__fish_use_subcommand" -a "config" -d "Manage KubeAI CLI configuration"
complete -c kubeai -n "__fish_use_subcommand" -a "shell" -d "Start interactive shell"
complete -c kubeai -n "__fish_use_subcommand" -a "health" -d "Check KubeAI API health"
complete -c kubeai -n "__fish_use_subcommand" -a "completion" -d "Generate shell completion script"

complete -c kubeai -n "__fish_seen_subcommand_from incidents" -a "list get resolve note watch stats"
complete -c kubeai -n "__fish_seen_subcommand_from runbooks" -a "list get run status history"
complete -c kubeai -n "__fish_seen_subcommand_from config" -a "show set unset profiles create-profile delete-profile path init"
'''


if __name__ == "__main__":
    app()
