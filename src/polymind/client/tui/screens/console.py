"""Command console — run any Polymind CLI command from inside the TUI."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, RichLog, Static

from polymind.client.tui.screens.base import Page


class ConsoleScreen(Page):
    """A safe escape hatch for commands without a dedicated form."""

    page_id = "console"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Command console", classes="title")
            yield Static(
                "Run any non-interactive Polymind CLI command. The 'polymind' "
                "prefix is optional. Interactive commands such as tui and agent "
                "are available through their dedicated screens.",
                classes="subtitle",
            )
            with Horizontal(classes="form-row"):
                yield Input(placeholder="model list", id="console-command")
                yield Button("Run", id="console-run", variant="primary")
                yield Button("Clear", id="console-clear")
            with VerticalScroll(classes="log-panel"):
                yield RichLog(id="console-log", markup=True, wrap=True)
            yield Static(
                "Examples: doctor · model list · hardware show · pipeline status "
                "· confidence domains · skills mcp list · config show",
                classes="hint",
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "console-run":
                self._run()
            case "console-clear":
                self.query_one("#console-log", RichLog).clear()

    def _run(self) -> None:
        command = self.query_one("#console-command", Input).value.strip()
        if not command:
            self.app.notify("Enter a command.", severity="warning")
            return
        if command.startswith("polymind "):
            command = command[len("polymind ") :]
        log = self.query_one("#console-log", RichLog)
        log.write(f"[bold cyan]polymind {command}[/bold cyan]")

        async def action() -> None:
            await self.run_action(
                "Command",
                lambda: self.backend.run_command(command),
                log,
            )

        self.run_worker(action(), exclusive=True)
