"""Dashboard — overview and quick actions."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Static

from polymind.client.tui.screens.base import Page


class HomeScreen(Page):
    """Landing page with system status and shortcuts."""

    page_id = "dashboard"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Polymind Dashboard", classes="title")
            yield Static(
                "Hardware-aware local LLM management. Use the sidebar or the "
                "number keys to move between screens.",
                classes="subtitle",
            )
            with Horizontal(classes="card-row"):
                with Vertical(classes="card"):
                    yield Static("MODELS", classes="card-label")
                    yield Static("…", id="dash-models", classes="card-value")
                with Vertical(classes="card"):
                    yield Static("HARDWARE", classes="card-label")
                    yield Static("…", id="dash-hardware", classes="card-value")
                with Vertical(classes="card"):
                    yield Static("RUNTIME", classes="card-label")
                    yield Static("…", id="dash-runtime", classes="card-value")
                with Vertical(classes="card"):
                    yield Static("CONFIDENCE", classes="card-label")
                    yield Static("…", id="dash-confidence", classes="card-value")
                with Vertical(classes="card"):
                    yield Static("SKILLS", classes="card-label")
                    yield Static("…", id="dash-skills", classes="card-value")
            yield Static("", classes="spacer")
            yield Static("[b]Quick actions[/b]", classes="section-title")
            with Horizontal(classes="button-row"):
                yield Button("Models", id="quick-models", variant="primary")
                yield Button("Hardware scan", id="quick-hardware")
                yield Button("Runtime", id="quick-runtime")
                yield Button("Run pipeline", id="quick-pipelines")
                yield Button("Agent", id="quick-agent")
                yield Button("Doctor", id="quick-diagnostics", variant="warning")
            yield Static("", classes="spacer")
            yield Static("[b]Getting started[/b]", classes="section-title")
            yield Static(
                "1. Scan hardware (view the Hardware screen).\n"
                "2. Find and download a model (Models → Search).\n"
                "3. Optimize runtime profiles (Runtime → Optimize).\n"
                "4. Score models against domains (Confidence → Compute).\n"
                "5. Run a pipeline or chat with the agent.",
                id="dash-guide",
                classes="body-text",
            )
            yield Static("", classes="spacer")
            yield Static("", id="dash-status", classes="muted")

    def refresh_data(self) -> None:
        summary = self.backend.summary()
        self.query_one("#dash-models", Static).update(
            f"[bold]{summary['models']}[/bold]\ninstalled"
        )
        hardware = summary["hardware"]
        gpu_text = (
            f"{summary['gpus']} GPU(s)"
            if summary["gpus"]
            else ("CPU only" if hardware == "available" else "not scanned")
        )
        self.query_one("#dash-hardware", Static).update(f"[bold]{hardware}[/bold]\n{gpu_text}")
        self.query_one("#dash-runtime", Static).update(
            f"[bold]{summary['runtime']}[/bold]\nprofile(s)"
        )
        self.query_one("#dash-confidence", Static).update(
            f"[bold]{summary['confidence']}[/bold]\nscore(s)"
        )
        self.query_one("#dash-skills", Static).update(
            f"[bold]{summary['skills']}[/bold]\ninstalled"
        )
        readiness = "ready" if summary["pipeline_ready"] else "needs setup"
        self.query_one("#dash-status", Static).update(
            f"Pipeline: {readiness} · domains: {summary['domains']}"
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "quick-models":
                self.app.show_page("models")
            case "quick-hardware":
                self.app.show_page("hardware")
            case "quick-runtime":
                self.app.show_page("runtime")
            case "quick-pipelines":
                self.app.show_page("pipelines")
            case "quick-agent":
                self.app.show_page("agent")
            case "quick-diagnostics":
                self.app.show_page("diagnostics")
