"""Confidence screen — scores, domains, and computation."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Button,
    DataTable,
    RichLog,
    Select,
    Static,
    Switch,
    TabbedContent,
    TabPane,
)

from polymind.client.tui.screens.base import Page


class ConfidenceScreen(Page):
    """Inspect and compute confidence/capability scores."""

    page_id = "confidence"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Confidence", classes="title")
            yield Static(
                "Accuracy scores across test suites, plus the evidence behind them.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Scores", id="confidence-tab-scores"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="confidence-refresh", variant="primary")
                        yield Button("Show detail", id="confidence-detail")
                        yield Button("Reset scores", id="confidence-reset", variant="error")
                    yield DataTable(id="confidence-table")
                with TabPane("Domains", id="confidence-tab-domains"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="confidence-domains-refresh", variant="primary")
                        yield Button("Show domain", id="confidence-domain-show")
                    yield DataTable(id="confidence-domains")
                with TabPane("Compute", id="confidence-tab-compute"):
                    with Horizontal(classes="form-row"):
                        yield Select([], prompt="Model (all)", id="confidence-model")
                        yield Select([], prompt="Domain (all)", id="confidence-domain")
                        yield Switch(value=False, id="confidence-force")
                        yield Static("Force recompute", classes="inline-label")
                    with Horizontal(classes="button-row"):
                        yield Button("Compute scores", id="confidence-compute", variant="primary")
                    with VerticalScroll(classes="log-panel"):
                        yield RichLog(id="confidence-log", markup=True, wrap=True)

    def on_mount(self) -> None:
        table = self.query_one("#confidence-table", DataTable)
        table.add_columns("Model", "Domain", "Score", "Suites", "Questions")
        table.cursor_type = "row"
        domains = self.query_one("#confidence-domains", DataTable)
        domains.add_columns("ID", "Name", "Type", "Suites", "Questions", "Aliases")
        domains.cursor_type = "row"

    def refresh_data(self) -> None:
        table = self.query_one("#confidence-table", DataTable)
        table.clear()
        for row in self.backend.confidence_rows():
            table.add_row(
                row.model_id,
                row.domain,
                row.score,
                str(row.suites),
                str(row.questions),
                key=f"{row.model_id}:{row.domain}",
            )

        domains_table = self.query_one("#confidence-domains", DataTable)
        domains_table.clear()
        model_options = []
        for model in self.backend.list_models():
            model_options.append((f"{model.id}: {model.filename}", model.id))
        domain_options = []
        for domain in self.backend.domains():
            domains_table.add_row(
                domain.id,
                domain.name,
                domain.kind,
                str(domain.suites),
                str(domain.questions),
                domain.aliases,
                key=domain.id,
            )
            domain_options.append((f"{domain.id}: {domain.name}", domain.id))
        self.query_one("#confidence-model", Select).set_options(model_options)
        self.query_one("#confidence-domain", Select).set_options(domain_options)
        self.set_status("Confidence data refreshed")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "confidence-refresh":
                self.refresh_data()
            case "confidence-detail":
                self._show_detail()
            case "confidence-reset":
                self._reset()
            case "confidence-domains-refresh":
                self.refresh_data()
            case "confidence-domain-show":
                self._show_domain()
            case "confidence-compute":
                self._compute()

    def _show_detail(self) -> None:
        key = self.selected_key(self.query_one("#confidence-table", DataTable))
        model_id, _, domain_id = (key or "").partition(":")
        try:
            self.show_detail(
                "Confidence detail",
                self.backend.confidence_detail(model_id, domain_id),
            )
        except Exception as exc:
            self.app.notify(str(exc), severity="error")

    def _show_domain(self) -> None:
        domain_id = self.selected_key(self.query_one("#confidence-domains", DataTable))
        if not domain_id:
            self.app.notify("Select a domain first.", severity="warning")
            return
        try:
            self.show_detail(f"Domain · {domain_id}", self.backend.domain_detail(domain_id))
        except Exception as exc:
            self.app.notify(str(exc), severity="error")

    def _reset(self) -> None:
        key = self.selected_key(self.query_one("#confidence-table", DataTable))
        model_id, _, _ = (key or "").partition(":")

        async def reset() -> None:
            await self.run_action(
                "Reset confidence",
                lambda: self.backend.reset_confidence(model_id),
                refresh=True,
            )

        scope = f"model {model_id}" if model_id else "all models"
        self.confirm_action(
            "Reset confidence scores",
            f"Delete confidence scores for {scope}?",
            reset,
            danger=True,
            confirm_label="Reset",
        )

    def _compute(self) -> None:
        model_id = self.select_value(self.query_one("#confidence-model", Select))
        domain_id = self.select_value(self.query_one("#confidence-domain", Select))
        force = bool(self.query_one("#confidence-force", Switch).value)

        async def action() -> None:
            await self.run_action(
                "Compute confidence",
                lambda: self.backend.compute_confidence(model_id, domain_id, force),
                self.query_one("#confidence-log", RichLog),
                refresh=True,
            )

        self.run_worker(action(), exclusive=True)
