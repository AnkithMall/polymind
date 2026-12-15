"""Launch the Polymind Text User Interface."""

from __future__ import annotations

import typer
from rich.console import Console

app = typer.Typer()
console = Console()


@app.callback(invoke_without_command=True)
def tui() -> None:
    """Launch the Polymind TUI (Text User Interface).

    The TUI covers the CLI feature surface: models, hardware, runtime,
    pipelines, confidence, the domain/suite/category library, config,
    skills, MCP servers, the agent, diagnostics, and a CLI console.

    Examples:

        polymind tui
    """
    try:
        from polymind.client.tui.app import PolymindApp
    except ImportError as exc:  # pragma: no cover - depends on optional install
        console.print(f"[red]The TUI requires Textual: {exc}[/]")
        raise typer.Exit(code=1) from exc

    try:
        PolymindApp().run()
    except KeyboardInterrupt:  # pragma: no cover - terminal interaction
        console.print()
        console.print("[dim]TUI closed.[/dim]")
