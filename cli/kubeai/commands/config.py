"""Configuration management commands for KubeAI CLI."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Annotated, Any

import toml
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

app = typer.Typer(help="Manage KubeAI CLI configuration")
console = Console()

# Default configuration
DEFAULT_CONFIG = {
    "default": {
        "api_url": "http://localhost:8080",
        "timeout": 30.0,
        "output_format": "table",
    }
}

# Configuration keys and their types
CONFIG_KEYS = {
    "api-url": ("api_url", str, "KubeAI API server URL"),
    "api-key": ("api_key", str, "API authentication key"),
    "timeout": ("timeout", float, "Request timeout in seconds"),
    "output-format": ("output_format", str, "Default output format (table/json)"),
    "namespace": ("namespace", str, "Default Kubernetes namespace"),
}


def get_config_dir() -> Path:
    """Get the configuration directory path."""
    config_home = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    kubeai_config = os.environ.get("KUBEAI_CONFIG_DIR", os.path.join(config_home, "kubeai"))
    return Path(kubeai_config)


def get_config_file() -> Path:
    """Get the configuration file path."""
    return get_config_dir() / "config.toml"


def ensure_config_dir() -> None:
    """Ensure the configuration directory exists."""
    config_dir = get_config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)


def load_config() -> dict[str, Any]:
    """Load configuration from file."""
    config_file = get_config_file()

    if not config_file.exists():
        return copy.deepcopy(DEFAULT_CONFIG)

    try:
        with open(config_file) as f:
            config = toml.load(f)
            # Merge with defaults (use deepcopy to avoid mutating DEFAULT_CONFIG)
            merged = copy.deepcopy(DEFAULT_CONFIG)
            for profile, settings in config.items():
                if profile in merged:
                    merged[profile].update(settings)
                else:
                    merged[profile] = settings
            return merged
    except Exception as e:
        console.print(f"[yellow]Warning: Could not load config: {e}[/yellow]")
        return copy.deepcopy(DEFAULT_CONFIG)


def save_config(config: dict[str, Any]) -> None:
    """Save configuration to file."""
    ensure_config_dir()
    config_file = get_config_file()

    with open(config_file, "w") as f:
        toml.dump(config, f)


def get_profile_config(profile: str = "default") -> dict[str, Any]:
    """Get configuration for a specific profile."""
    config = load_config()
    return config.get(profile, config.get("default", {}))


def get_current_profile() -> str:
    """Get the current active profile."""
    return os.environ.get("KUBEAI_PROFILE", "default")


@app.command("show")
def config_show(
    profile: Annotated[
        str | None,
        typer.Option("--profile", "-p", help="Profile to show (default: current profile)"),
    ] = None,
    all_profiles: Annotated[
        bool,
        typer.Option("--all", "-a", help="Show all profiles"),
    ] = False,
) -> None:
    """Show current configuration."""
    config = load_config()
    current_profile = profile or get_current_profile()

    if all_profiles:
        for profile_name, settings in config.items():
            _print_profile_config(profile_name, settings, profile_name == current_profile)
            console.print()
    else:
        if current_profile in config:
            _print_profile_config(current_profile, config[current_profile], is_current=True)
        else:
            console.print(f"[yellow]Profile '{current_profile}' not found. Showing default.[/yellow]")
            _print_profile_config("default", config.get("default", {}), is_current=False)


def _print_profile_config(name: str, settings: dict[str, Any], is_current: bool) -> None:
    """Print configuration for a profile."""
    title = f"Profile: {name}"
    if is_current:
        title += " [current]"

    table = Table(show_header=True, header_style="bold", border_style="dim")
    table.add_column("Setting", style="cyan")
    table.add_column("Value")
    table.add_column("Description", style="dim")

    for cli_key, (config_key, _, description) in CONFIG_KEYS.items():
        value = settings.get(config_key, "-")
        if config_key == "api_key" and value != "-":
            value = value[:4] + "****" + value[-4:] if len(value) > 8 else "****"
        table.add_row(cli_key, str(value), description)

    console.print(Panel(table, title=title, border_style="cyan"))


@app.command("set")
def config_set(
    key: Annotated[str, typer.Argument(help="Configuration key to set")],
    value: Annotated[str, typer.Argument(help="Value to set")],
    profile: Annotated[
        str,
        typer.Option("--profile", "-p", help="Profile to update"),
    ] = "default",
) -> None:
    """Set a configuration value."""
    if key not in CONFIG_KEYS:
        valid_keys = ", ".join(CONFIG_KEYS.keys())
        console.print(f"[red]Invalid configuration key: {key}[/red]")
        console.print(f"[dim]Valid keys: {valid_keys}[/dim]")
        raise typer.Exit(1)

    config_key, value_type, _ = CONFIG_KEYS[key]

    # Convert value to appropriate type
    try:
        if value_type == float:
            typed_value: Any = float(value)
        elif value_type == int:
            typed_value = int(value)
        elif value_type == bool:
            typed_value = value.lower() in ("true", "yes", "1", "on")
        else:
            typed_value = value
    except ValueError:
        console.print(f"[red]Invalid value type. Expected {value_type.__name__}.[/red]")
        raise typer.Exit(1)

    config = load_config()

    if profile not in config:
        config[profile] = {}

    config[profile][config_key] = typed_value
    save_config(config)

    console.print(f"[green]Set {key} = {value} in profile '{profile}'[/green]")


@app.command("unset")
def config_unset(
    key: Annotated[str, typer.Argument(help="Configuration key to unset")],
    profile: Annotated[
        str,
        typer.Option("--profile", "-p", help="Profile to update"),
    ] = "default",
) -> None:
    """Unset a configuration value."""
    if key not in CONFIG_KEYS:
        valid_keys = ", ".join(CONFIG_KEYS.keys())
        console.print(f"[red]Invalid configuration key: {key}[/red]")
        console.print(f"[dim]Valid keys: {valid_keys}[/dim]")
        raise typer.Exit(1)

    config_key, _, _ = CONFIG_KEYS[key]
    config = load_config()

    if profile in config and config_key in config[profile]:
        del config[profile][config_key]
        save_config(config)
        console.print(f"[green]Unset {key} in profile '{profile}'[/green]")
    else:
        console.print(f"[yellow]Key {key} not set in profile '{profile}'[/yellow]")


@app.command("profiles")
def config_profiles() -> None:
    """List available configuration profiles."""
    config = load_config()
    current = get_current_profile()

    table = Table(title="Configuration Profiles", show_header=True, header_style="bold")
    table.add_column("Profile", style="cyan")
    table.add_column("API URL")
    table.add_column("Current", justify="center")

    for profile_name, settings in config.items():
        is_current = Text("*", style="green bold") if profile_name == current else Text("")
        table.add_row(
            profile_name,
            settings.get("api_url", "-"),
            is_current,
        )

    console.print(table)
    console.print(f"\n[dim]Current profile is set via KUBEAI_PROFILE environment variable.[/dim]")


@app.command("create-profile")
def config_create_profile(
    name: Annotated[str, typer.Argument(help="Profile name to create")],
    api_url: Annotated[
        str | None,
        typer.Option("--api-url", help="API URL for this profile"),
    ] = None,
    copy_from: Annotated[
        str | None,
        typer.Option("--copy-from", help="Copy settings from existing profile"),
    ] = None,
) -> None:
    """Create a new configuration profile."""
    config = load_config()

    if name in config:
        console.print(f"[red]Profile '{name}' already exists.[/red]")
        raise typer.Exit(1)

    if copy_from:
        if copy_from not in config:
            console.print(f"[red]Profile '{copy_from}' not found.[/red]")
            raise typer.Exit(1)
        config[name] = config[copy_from].copy()
    else:
        config[name] = DEFAULT_CONFIG["default"].copy()

    if api_url:
        config[name]["api_url"] = api_url

    save_config(config)
    console.print(f"[green]Created profile '{name}'[/green]")


@app.command("delete-profile")
def config_delete_profile(
    name: Annotated[str, typer.Argument(help="Profile name to delete")],
    force: Annotated[
        bool,
        typer.Option("--force", "-f", help="Skip confirmation"),
    ] = False,
) -> None:
    """Delete a configuration profile."""
    if name == "default":
        console.print("[red]Cannot delete the default profile.[/red]")
        raise typer.Exit(1)

    config = load_config()

    if name not in config:
        console.print(f"[red]Profile '{name}' not found.[/red]")
        raise typer.Exit(1)

    if not force:
        if not typer.confirm(f"Delete profile '{name}'?"):
            console.print("[dim]Cancelled.[/dim]")
            raise typer.Exit(0)

    del config[name]
    save_config(config)
    console.print(f"[green]Deleted profile '{name}'[/green]")


@app.command("path")
def config_path() -> None:
    """Show configuration file path."""
    config_file = get_config_file()
    console.print(f"Configuration file: [cyan]{config_file}[/cyan]")
    console.print(f"Configuration dir:  [cyan]{get_config_dir()}[/cyan]")

    if config_file.exists():
        console.print(f"[green]File exists[/green]")
    else:
        console.print(f"[yellow]File does not exist (using defaults)[/yellow]")


@app.command("init")
def config_init(
    force: Annotated[
        bool,
        typer.Option("--force", "-f", help="Overwrite existing configuration"),
    ] = False,
) -> None:
    """Initialize configuration with defaults."""
    config_file = get_config_file()

    if config_file.exists() and not force:
        console.print(f"[yellow]Configuration file already exists at {config_file}[/yellow]")
        console.print("[dim]Use --force to overwrite.[/dim]")
        raise typer.Exit(1)

    save_config(DEFAULT_CONFIG)
    console.print(f"[green]Configuration initialized at {config_file}[/green]")
