"""Diagnostics screen — doctor checks, demo data, and capability matrix."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, DataTable, Static, TabbedContent, TabPane

from polymind.client.tui.screens.base import Page


class DiagnosticsScreen(Page):
    """Run health checks and inspect demo/capability data."""

    page_id = "diagnostics"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Diagnostics", classes="title")
            yield Static(
                "System health, demo readiness, and cross-domain capability profiles.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Doctor", id="diagnostics-tab-doctor"):
                    with Horizontal(classes="button-row"):
                        yield Button("Run checks", id="doctor-run", variant="primary")
                    yield DataTable(id="doctor-table")
                    with VerticalScroll(classes="status-panel"):
                        yield Static("", id="doctor-summary")
                with TabPane("Demo", id="diagnostics-tab-demo"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="demo-refresh", variant="primary")
                        yield Button("Seed demo domains", id="demo-seed")
                        yield Button("Reset & seed", id="demo-reset", variant="warning")
                    yield DataTable(id="demo-table")
                with TabPane("Capability", id="diagnostics-tab-capability"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="capability-refresh", variant="primary")
                        yield Button("Show detail", id="capability-show")
                    yield DataTable(id="capability-table")

    def on_mount(self) -> None:
        doctor = self.query_one("#doctor-table", DataTable)
        doctor.add_columns("Check", "Status", "Details")
        doctor.cursor_type = "row"
        demo = self.query_one("#demo-table", DataTable)
        demo.add_columns("Domain", "Status", "Detail")
        demo.cursor_type = "row"
        capability = self.query_one("#capability-table", DataTable)
        capability.add_columns("Model", "Domain", "Score", "Best domain")
        capability.cursor_type = "row"

    def refresh_data(self) -> None:
        self._refresh_doctor()
        self._refresh_demo()
        self._refresh_capability()

    def _refresh_doctor(self) -> None:
        checks = self.backend.doctor()
        table = self.query_one("#doctor-table", DataTable)
        table.clear()
        for index, check in enumerate(checks):
            table.add_row(
                check.name,
                "[green]OK[/green]" if check.ok else "[red]FAIL[/red]",
                check.detail,
                key=str(index),
            )
        passed = sum(1 for check in checks if check.ok)
        self.query_one("#doctor-summary", Static).update(
            f"{passed}/{len(checks)} checks passed." if checks else "No checks available."
        )

    def _refresh_demo(self) -> None:
        table = self.query_one("#demo-table", DataTable)
        table.clear()
        for row in self.backend.demo_rows():
            table.add_row(row.domain, row.status, row.detail, key=row.domain)

    def _refresh_capability(self) -> None:
        table = self.query_one("#capability-table", DataTable)
        table.clear()
        for row in self.backend.capability_rows():
            table.add_row(
                row.model_id,
                row.domain,
                f"{row.score:.1f}%",
                row.best_domain,
                key=f"{row.model_id}:{row.domain}",
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "doctor-run":
                self._refresh_doctor()
                self.set_status("Doctor checks complete")
            case "demo-refresh" | "capability-refresh":
                self.refresh_data()
            case "demo-seed":
                self._seed_demo(reset=False)
            case "demo-reset":
                self._seed_demo(reset=True)
            case "capability-show":
                self._show_capability()

    def _seed_demo(self, *, reset: bool) -> None:
        async def seed() -> None:
            if reset:
                await self.run_action(
                    "Reset demo domains",
                    lambda: self.backend.seed_demo(reset=True),
                    refresh=True,
                )
            else:
                await self.run_action(
                    "Seed demo domains",
                    lambda: self.backend.seed_demo(reset=False),
                    refresh=True,
                )

        if reset:
            self.confirm_action(
                "Reset demo domains",
                "Delete all custom domains and re-seed the five demo domains?",
                seed,
                danger=True,
                confirm_label="Reset & seed",
            )
        else:
            self.run_worker(seed(), exclusive=True)

    def _show_capability(self) -> None:
        key = self.selected_key(self.query_one("#capability-table", DataTable))
        if not key:
            self.app.notify("Select a capability row first.", severity="warning")
            return
        model_id, _, domain_id = key.partition(":")
        try:
            self.show_detail(
                "Capability detail",
                self.backend.confidence_detail(model_id, domain_id),
            )
        except Exception as exc:
            self.app.notify(str(exc), severity="error")
