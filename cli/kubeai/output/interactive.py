"""Interactive prompts for KubeAI CLI."""

from __future__ import annotations

from typing import Any, Callable

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.history import FileHistory
from prompt_toolkit.styles import Style
from rich.console import Console
from rich.prompt import Confirm, Prompt

console = Console()


# Custom style for prompts
PROMPT_STYLE = Style.from_dict({
    "prompt": "cyan bold",
    "completion-menu.completion": "bg:#2d2d2d #ffffff",
    "completion-menu.completion.current": "bg:#00aaaa #000000",
    "scrollbar.background": "bg:#2d2d2d",
    "scrollbar.button": "bg:#555555",
})


class InteractivePrompt:
    """Interactive prompt with history and completion."""

    def __init__(
        self,
        history_file: str | None = None,
        completer_words: list[str] | None = None,
    ):
        self.history = FileHistory(history_file) if history_file else None
        self.completer = WordCompleter(completer_words or [], ignore_case=True)
        self.session: PromptSession[str] = PromptSession(
            history=self.history,
            completer=self.completer,
            style=PROMPT_STYLE,
        )

    def prompt(self, message: str, default: str = "") -> str:
        """Show a prompt and get user input."""
        try:
            return self.session.prompt(message, default=default)
        except (KeyboardInterrupt, EOFError):
            return ""

    def update_completions(self, words: list[str]) -> None:
        """Update the word completer with new words."""
        self.completer = WordCompleter(words, ignore_case=True)
        self.session.completer = self.completer


def confirm(message: str, default: bool = False) -> bool:
    """Show a confirmation prompt."""
    return Confirm.ask(message, default=default, console=console)


def select(
    message: str,
    choices: list[str],
    default: str | None = None,
) -> str:
    """Show a selection prompt."""
    choices_str = "/".join(choices)
    return Prompt.ask(
        f"{message} [{choices_str}]",
        choices=choices,
        default=default or choices[0],
        console=console,
    )


def prompt_text(
    message: str,
    default: str = "",
    password: bool = False,
) -> str:
    """Show a text prompt."""
    return Prompt.ask(
        message,
        default=default or None,
        password=password,
        console=console,
    ) or default


def prompt_multiline(
    message: str,
    end_marker: str = "EOF",
) -> str:
    """Show a multiline text prompt."""
    console.print(f"{message} (enter '{end_marker}' on a new line to finish):")
    lines = []
    while True:
        try:
            line = input()
            if line.strip() == end_marker:
                break
            lines.append(line)
        except (KeyboardInterrupt, EOFError):
            break
    return "\n".join(lines)


class InteractiveShell:
    """Interactive shell for KubeAI CLI."""

    def __init__(
        self,
        commands: dict[str, Callable[..., Any]],
        prompt_text: str = "kubeai> ",
        history_file: str | None = None,
    ):
        self.commands = commands
        self.prompt_text = prompt_text

        # Build completer from commands
        completer_words = list(commands.keys())
        self.prompt = InteractivePrompt(
            history_file=history_file,
            completer_words=completer_words,
        )

    def run(self) -> None:
        """Run the interactive shell."""
        console.print("[bold cyan]KubeAI Interactive Shell[/bold cyan]")
        console.print("Type 'help' for available commands, 'exit' to quit.\n")

        while True:
            try:
                user_input = self.prompt.prompt(self.prompt_text)

                if not user_input.strip():
                    continue

                parts = user_input.strip().split()
                command = parts[0].lower()
                args = parts[1:]

                if command in ("exit", "quit", "q"):
                    console.print("[dim]Goodbye![/dim]")
                    break

                if command == "help":
                    self._show_help()
                    continue

                if command in self.commands:
                    try:
                        self.commands[command](*args)
                    except Exception as e:
                        console.print(f"[red]Error: {e}[/red]")
                else:
                    console.print(f"[yellow]Unknown command: {command}[/yellow]")
                    console.print("[dim]Type 'help' for available commands.[/dim]")

            except KeyboardInterrupt:
                console.print("\n[dim]Use 'exit' to quit.[/dim]")
            except EOFError:
                break

    def _show_help(self) -> None:
        """Show help for available commands."""
        console.print("\n[bold]Available Commands:[/bold]")
        for cmd in sorted(self.commands.keys()):
            console.print(f"  [cyan]{cmd}[/cyan]")
        console.print("  [cyan]help[/cyan]    - Show this help")
        console.print("  [cyan]exit[/cyan]    - Exit the shell")
        console.print()


def create_shell(commands: dict[str, Callable[..., Any]], history_file: str | None = None) -> InteractiveShell:
    """Create an interactive shell with the given commands."""
    return InteractiveShell(
        commands=commands,
        history_file=history_file,
    )
