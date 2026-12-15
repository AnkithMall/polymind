"""Pipelines screen — run, status, and model suggestions."""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, RichLog, Static, Switch, TabbedContent, TabPane

from polymind.client.tui.screens.base import Page


class PipelineScreen(Page):
    """Run the multi-model pipeline and inspect its readiness."""

    page_id = "pipelines"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._roles: dict[str, str] = {}

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Pipelines", classes="title")
            yield Static(
                "Decompose a prompt, route subtasks to the best models, and regenerate.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Run", id="pipelines-tab-run"):
                    yield Input(
                        placeholder="Describe the task for the pipeline…",
                        id="pipeline-prompt",
                    )
                    with Horizontal(classes="form-row"):
                        yield Switch(value=False, id="pipeline-no-regenerate")
                        yield Static("Skip regeneration", classes="inline-label")
                        yield Button("Configure roles", id="pipeline-roles")
                    with Horizontal(classes="button-row"):
                        yield Button("Run pipeline", id="pipeline-run", variant="primary")
                        yield Button("Quick run", id="pipeline-quick", variant="warning")
                    yield Static("", id="pipeline-role-summary", classes="hint")
                    with VerticalScroll(classes="log-panel"):
                        yield RichLog(id="pipeline-log", markup=True, wrap=True)
                with TabPane("Status", id="pipelines-tab-status"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="pipeline-status-refresh", variant="primary")
                    with VerticalScroll(classes="detail-panel"):
                        yield Static("Loading pipeline status…", id="pipeline-status")
                with TabPane("Suggestions", id="pipelines-tab-suggestions"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="pipeline-suggest-refresh", variant="primary")
                    with VerticalScroll(classes="detail-panel"):
                        yield Static("Loading suggestions…", id="pipeline-suggestions")

    def refresh_data(self) -> None:
        try:
            self.query_one("#pipeline-status", Static).update(self.backend.pipeline_status())
            self.query_one("#pipeline-suggestions", Static).update(
                self.backend.pipeline_suggestions()
            )
        except Exception as exc:
            self.query_one("#pipeline-status", Static).update(
                f"[yellow]Pipeline status unavailable:[/yellow] {exc}"
            )
        self._update_role_summary()

    def _update_role_summary(self) -> None:
        if self._roles:
            summary = " · ".join(f"{role}={model}" for role, model in self._roles.items() if model)
            text = f"Role overrides: {summary}"
        else:
            text = "Roles: auto-select"
        self.query_one("#pipeline-role-summary", Static).update(text)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "pipeline-run":
                self._run(quick=False)
            case "pipeline-quick":
                self._run(quick=True)
            case "pipeline-roles":
                self._configure_roles()
            case "pipeline-status-refresh":
                self.refresh_data()
            case "pipeline-suggest-refresh":
                try:
                    self.query_one("#pipeline-suggestions", Static).update(
                        self.backend.pipeline_suggestions()
                    )
                except Exception as exc:
                    self.app.notify(str(exc), severity="error")

    def _configure_roles(self) -> None:
        fields = [
            {
                "key": role,
                "label": f"{role.capitalize()} model ID (blank = auto)",
                "value": self._roles.get(role, ""),
            }
            for role in ("decomposer", "generator", "regenerator", "judge")
        ]

        async def submit(values: dict[str, object]) -> None:
            self._roles = {
                role: str(value).strip() for role, value in values.items() if str(value).strip()
            }
            self._update_role_summary()

        self.form_action("Pipeline role overrides", fields, submit)

    def _run(self, *, quick: bool) -> None:
        prompt = self.query_one("#pipeline-prompt", Input).value.strip()
        if not prompt:
            self.app.notify("Enter a prompt first.", severity="warning")
            return
        log = self.query_one("#pipeline-log", RichLog)
        log.write(f"[bold cyan]prompt ›[/bold cyan] {prompt}")

        if quick:
            function = lambda: self.backend.run_quick(prompt)  # noqa: E731
            label = "Quick run"
        else:
            no_regenerate = bool(self.query_one("#pipeline-no-regenerate", Switch).value)
            function = lambda: self.backend.run_pipeline(  # noqa: E731
                prompt, self._roles, no_regenerate
            )
            label = "Pipeline run"

        async def action() -> None:
            await self.run_action(label, function, log)

        self.run_worker(action(), exclusive=True)
