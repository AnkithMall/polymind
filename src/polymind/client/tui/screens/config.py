"""Configuration screen — overview, get/set, logging, and pipeline settings."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Static, TabbedContent, TabPane

from polymind.client.tui.screens.base import Page

LOGGING_KEYS = [
    ("enabled", "enabled"),
    ("max_bytes", "max_bytes"),
    ("backup_count", "backup_count"),
    ("max_age_days", "max_age_days"),
    ("max_total_files", "max_total_files"),
    ("max_total_size_mb", "max_total_size_mb"),
]
PIPELINE_KEYS = [
    ("max_concurrent", "max_concurrent"),
    ("timeout_seconds", "timeout_seconds"),
    ("max_retries", "max_retries"),
    ("min_task_score", "min_task_score"),
]


class ConfigScreen(Page):
    """View and edit Polymind configuration."""

    page_id = "config"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Configuration", classes="title")
            yield Static(
                "Paths, environment variables, runtime values, and execution settings.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Overview", id="config-tab-overview"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="config-refresh", variant="primary")
                    with VerticalScroll(classes="detail-panel"):
                        yield Static("Loading configuration…", id="config-overview")
                with TabPane("Get & Set", id="config-tab-get-set"):
                    with Horizontal(classes="form-row"):
                        yield Input(
                            placeholder="runtime.1.gpu_layers or POLYMIND_MODEL_DIR",
                            id="config-key",
                        )
                        yield Button("Get", id="config-get")
                    yield Static("", id="config-get-output", classes="output-panel")
                    with Horizontal(classes="form-row"):
                        yield Input(placeholder="Key", id="config-set-key")
                        yield Input(placeholder="Value", id="config-set-value")
                        yield Button("Set", id="config-set", variant="primary")
                    yield Static("", id="config-set-output", classes="output-panel")
                with TabPane("Logging", id="config-tab-logging"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="config-logging-refresh", variant="primary")
                        yield Button("Set value", id="config-logging-set")
                    with VerticalScroll(classes="detail-panel"):
                        yield Static("Loading logging configuration…", id="config-logging")
                with TabPane("Pipeline", id="config-tab-pipeline"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="config-pipeline-refresh", variant="primary")
                        yield Button("Set value", id="config-pipeline-set")
                    with VerticalScroll(classes="detail-panel"):
                        yield Static("Loading pipeline configuration…", id="config-pipeline")

    def refresh_data(self) -> None:
        try:
            self.query_one("#config-overview", Static).update(self.backend.config_overview())
            self.query_one("#config-logging", Static).update(self.backend.logging_summary())
            self.query_one("#config-pipeline", Static).update(self.backend.pipeline_summary())
            self.set_status("Configuration refreshed")
        except Exception as exc:
            self.query_one("#config-overview", Static).update(
                f"[yellow]Configuration unavailable:[/yellow] {exc}"
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "config-refresh" | "config-logging-refresh" | "config-pipeline-refresh":
                self.refresh_data()
            case "config-get":
                self._get()
            case "config-set":
                self._set()
            case "config-logging-set":
                self._set_section("logging", LOGGING_KEYS)
            case "config-pipeline-set":
                self._set_section("pipeline", PIPELINE_KEYS)

    def _get(self) -> None:
        key = self.query_one("#config-key", Input).value.strip()
        if not key:
            self.app.notify("Enter a configuration key.", severity="warning")
            return
        output = self.query_one("#config-get-output", Static)
        try:
            output.update(self.backend.config_get(key))
        except Exception as exc:
            output.update(f"[red]{exc}[/red]")

    def _set(self) -> None:
        key = self.query_one("#config-set-key", Input).value.strip()
        value = self.query_one("#config-set-value", Input).value.strip()
        if not key or not value:
            self.app.notify("Enter both a key and a value.", severity="warning")
            return
        output = self.query_one("#config-set-output", Static)

        async def action() -> None:
            await self.run_action(
                "Set configuration",
                lambda: self.backend.config_set(key, value),
                output,
            )

        self.run_worker(action(), exclusive=True)

    def _set_section(self, section: str, keys: list[tuple[str, str]]) -> None:
        async def submit(values: dict[str, object]) -> None:
            key = str(values["key"])
            value = str(values["value"])
            function = (
                (lambda: self.backend.logging_set(key, value))
                if section == "logging"
                else (lambda: self.backend.pipeline_set(key, value))
            )
            await self.run_action(
                f"Set {section} setting",
                function,
                refresh=True,
            )

        self.form_action(
            f"Set {section} value",
            [
                {
                    "key": "key",
                    "label": "Setting",
                    "type": "select",
                    "options": keys,
                    "value": keys[0][1],
                },
                {"key": "value", "label": "New value", "value": ""},
            ],
            submit,
        )
