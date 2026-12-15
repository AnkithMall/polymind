"""Runtime screen — profiles, optimization, and plain chat."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Button,
    DataTable,
    Input,
    RichLog,
    Select,
    Static,
    Switch,
    TabbedContent,
    TabPane,
)

from polymind.client.tui.screens.base import Page


class RuntimeScreen(Page):
    """Manage optimized runtime profiles and run a quick chat."""

    page_id = "runtime"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Runtime", classes="title")
            yield Static(
                "Benchmark, validate, and use per-model llama.cpp runtime profiles.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Profiles", id="runtime-tab-profiles"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="runtime-refresh", variant="primary")
                        yield Button("Show profile", id="runtime-show")
                        yield Button("Validate", id="runtime-validate")
                    yield DataTable(id="runtime-table")
                    yield Static(
                        "Profiles are written to .polymind/runtime.yaml. "
                        "Stale profiles should be optimized again.",
                        classes="hint",
                    )
                with TabPane("Optimize", id="runtime-tab-optimize"):
                    with Horizontal(classes="form-row"):
                        yield Select([], prompt="Model", id="runtime-model")
                        yield Select(
                            [
                                ("default", "default"),
                                ("decomposer", "decomposer"),
                                ("generator", "generator"),
                                ("regenerator", "regenerator"),
                                ("judge", "judge"),
                                ("interactive", "interactive"),
                                ("long_context", "long_context"),
                                ("all workloads", "all"),
                            ],
                            prompt="Workload",
                            value="default",
                            allow_blank=False,
                            id="runtime-workload",
                        )
                        yield Switch(value=False, id="runtime-force")
                        yield Static("Force re-benchmark", classes="inline-label")
                    with Horizontal(classes="button-row"):
                        yield Button("Optimize selected", id="runtime-optimize", variant="primary")
                        yield Button("Optimize all", id="runtime-optimize-all")
                    with VerticalScroll(classes="log-panel"):
                        yield RichLog(id="runtime-log", markup=True, wrap=True)
                with TabPane("Chat", id="runtime-tab-chat"):
                    with Horizontal(classes="form-row"):
                        yield Select([], prompt="Model", id="runtime-chat-model")
                    with Horizontal(classes="form-row"):
                        yield Input(placeholder="Ask the selected model…", id="runtime-prompt")
                        yield Button("Send", id="runtime-send", variant="primary")
                    with VerticalScroll(classes="log-panel"):
                        yield RichLog(id="runtime-chat-log", markup=True, wrap=True)

    def on_mount(self) -> None:
        table = self.query_one("#runtime-table", DataTable)
        table.add_columns(
            "Model", "Filename", "Status", "Backend", "GPU layers", "Context", "Threads", "Speed"
        )
        table.cursor_type = "row"

    def refresh_data(self) -> None:
        rows = self.backend.runtime_profiles()
        table = self.query_one("#runtime-table", DataTable)
        table.clear()
        options = []
        for row in rows:
            table.add_row(
                row.model_id,
                row.filename,
                row.status,
                row.backend,
                row.gpu_layers,
                row.context,
                row.threads,
                row.speed,
                key=row.model_id,
            )
            options.append((f"{row.model_id}: {row.filename}", row.model_id))
        self.query_one("#runtime-model", Select).set_options(options)
        self.query_one("#runtime-chat-model", Select).set_options(options)
        self.set_status("Runtime profiles refreshed")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "runtime-refresh":
                self.refresh_data()
            case "runtime-show":
                self._show()
            case "runtime-validate":
                self._validate()
            case "runtime-optimize":
                self._optimize(all_models=False)
            case "runtime-optimize-all":
                self._optimize(all_models=True)
            case "runtime-send":
                self._send()

    def _show(self) -> None:
        model_id = self.selected_key(self.query_one("#runtime-table", DataTable))
        if model_id is None:
            self.app.notify("Select a profile first.", severity="warning")
            return
        try:
            self.show_detail(
                f"Runtime profile · model {model_id}", self.backend.runtime_detail(model_id)
            )
        except Exception as exc:
            self.app.notify(str(exc), severity="error")

    def _validate(self) -> None:
        model_id = self.selected_key(self.query_one("#runtime-table", DataTable))
        if model_id is None:
            self.app.notify("Select a profile first.", severity="warning")
            return

        async def action() -> None:
            await self.run_action(
                "Validate runtime",
                lambda: self.backend.validate_runtime(model_id),
                self.query_one("#runtime-log", RichLog),
            )

        self.run_worker(action(), exclusive=True)

    def _optimize(self, *, all_models: bool) -> None:
        select = self.query_one("#runtime-model", Select)
        model_id = "" if all_models else self.select_value(select)
        if not all_models and not model_id:
            self.app.notify("Select a model first.", severity="warning")
            return
        workload = self.select_value(self.query_one("#runtime-workload", Select)) or "default"
        force = bool(self.query_one("#runtime-force", Switch).value)

        async def action() -> None:
            await self.run_action(
                "Optimize runtime",
                lambda: self.backend.optimize_runtime(model_id, all_models, workload, force),
                self.query_one("#runtime-log", RichLog),
                refresh=True,
            )

        self.run_worker(action(), exclusive=True)

    def _send(self) -> None:
        model_id = self.select_value(self.query_one("#runtime-chat-model", Select))
        prompt = self.query_one("#runtime-prompt", Input).value.strip()
        if not model_id:
            self.app.notify("Select a model first.", severity="warning")
            return
        if not prompt:
            self.app.notify("Enter a prompt.", severity="warning")
            return
        log = self.query_one("#runtime-chat-log", RichLog)
        log.write(f"[bold cyan]you ›[/bold cyan] {prompt}")

        async def action() -> None:
            result = await self.run_action(
                "Chat",
                lambda: self.backend.chat(model_id, prompt),
                log,
            )
            if result is not None:
                self.query_one("#runtime-prompt", Input).value = ""

        self.run_worker(action(), exclusive=True)
