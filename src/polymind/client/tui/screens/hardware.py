"""Hardware screen — profile overview, scan, and validation."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, RichLog, Static, TabbedContent, TabPane

from polymind.client.tui.screens.base import Page


class HardwareScreen(Page):
    """Inspect and validate the detected hardware profile."""

    page_id = "hardware"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Hardware", classes="title")
            yield Static(
                "Detected CPU, memory, GPUs, and llama.cpp backend support.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Overview", id="hardware-tab-overview"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="hardware-refresh", variant="primary")
                        yield Button("Scan hardware", id="hardware-scan", variant="warning")
                    with VerticalScroll(classes="detail-panel"):
                        yield Static("Loading hardware profile…", id="hardware-summary")
                with TabPane("Validation", id="hardware-tab-validation"):
                    with Horizontal(classes="button-row"):
                        yield Button("Validate profile", id="hardware-validate", variant="primary")
                    with VerticalScroll(classes="log-panel"):
                        yield RichLog(id="hardware-log", markup=True, wrap=True)

    def refresh_data(self) -> None:
        try:
            self.query_one("#hardware-summary", Static).update(self.backend.hardware_summary())
            self.set_status("Hardware profile loaded")
        except Exception as exc:
            self.query_one("#hardware-summary", Static).update(
                f"[yellow]Hardware profile unavailable:[/yellow] {exc}"
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "hardware-refresh":
                self.refresh_data()
            case "hardware-scan":
                self._scan()
            case "hardware-validate":
                self._validate()

    def _scan(self) -> None:
        async def action() -> None:
            await self.run_action(
                "Scan hardware",
                self.backend.scan_hardware,
                self.query_one("#hardware-log", RichLog),
                refresh=True,
            )

        self.run_worker(action(), exclusive=True)

    def _validate(self) -> None:
        async def action() -> None:
            await self.run_action(
                "Validate hardware",
                self.backend.validate_hardware,
                self.query_one("#hardware-log", RichLog),
            )

        self.run_worker(action(), exclusive=True)
