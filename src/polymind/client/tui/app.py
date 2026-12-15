"""Polymind Textual application."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Static

from polymind.client.tui.backend import CoreBackend, TuiBackend
from polymind.client.tui.screens.agent import AgentScreen
from polymind.client.tui.screens.base import Page
from polymind.client.tui.screens.confidence import ConfidenceScreen
from polymind.client.tui.screens.config import ConfigScreen
from polymind.client.tui.screens.console import ConsoleScreen
from polymind.client.tui.screens.diagnostics import DiagnosticsScreen
from polymind.client.tui.screens.hardware import HardwareScreen
from polymind.client.tui.screens.home import HomeScreen
from polymind.client.tui.screens.library import LibraryScreen
from polymind.client.tui.screens.model import ModelScreen
from polymind.client.tui.screens.pipeline import PipelineScreen
from polymind.client.tui.screens.runtime import RuntimeScreen
from polymind.client.tui.screens.skills import SkillsScreen
from polymind.client.tui.widgets.modals import MessageModal
from polymind.client.tui.widgets.sidebar import Sidebar

PAGES: tuple[type[Page], ...] = (
    HomeScreen,
    ModelScreen,
    HardwareScreen,
    RuntimeScreen,
    PipelineScreen,
    ConfidenceScreen,
    LibraryScreen,
    ConfigScreen,
    SkillsScreen,
    AgentScreen,
    DiagnosticsScreen,
    ConsoleScreen,
)


class PolymindApp(App):
    """Main Polymind TUI application."""

    TITLE = "Polymind"
    SUB_TITLE = "Local LLM Management"

    CSS = """
    Screen {
        layout: horizontal;
        background: $background;
    }

    #sidebar {
        width: 26;
        min-width: 26;
        max-width: 26;
        height: 100%;
        background: $surface;
        border-right: tall $primary;
        padding: 1 1;
    }

    .brand {
        text-style: bold;
        color: $accent;
        height: 1;
    }

    .brand-sub {
        color: $text-muted;
        height: 1;
        margin-bottom: 1;
    }

    #nav-list {
        height: 1fr;
        background: transparent;
        border: none;
        padding: 0;
    }

    #nav-list > .option-list--option {
        padding: 0 1;
    }

    #nav-list > .option-list--option-highlighted {
        background: $accent;
        color: $text;
        text-style: bold;
    }

    .nav-hint {
        height: 1;
    }

    #main-content {
        width: 1fr;
        height: 100%;
    }

    #page-container {
        width: 1fr;
        height: 1fr;
    }

    #status-bar {
        height: 1;
        background: $panel;
        color: $text-muted;
        padding: 0 1;
    }

    .screen-page {
        width: 100%;
        height: 100%;
        padding: 1 2;
        display: none;
    }

    .screen-page-active {
        display: block;
    }

    .title {
        text-style: bold;
        color: $accent;
        height: 1;
    }

    .subtitle {
        color: $text-muted;
        height: auto;
        margin-bottom: 1;
    }

    .section-title {
        color: $text;
        text-style: bold;
        height: 1;
        margin-top: 1;
    }

    .subtitle, .hint, .muted, .body-text {
        color: $text-muted;
    }

    .hint {
        height: auto;
        margin-top: 1;
    }

    .body-text {
        height: auto;
    }

    .spacer {
        height: 1;
    }

    .card-row {
        height: auto;
        margin-top: 1;
    }

    .card {
        width: 1fr;
        height: auto;
        min-height: 5;
        border: round $primary;
        padding: 0 1;
        margin-right: 1;
    }

    .card-label {
        color: $text-muted;
        height: 1;
    }

    .card-value {
        height: auto;
    }

    .button-row {
        height: auto;
        margin: 1 0;
    }

    .button-row Button {
        min-width: 12;
        margin-right: 1;
    }

    .form-row {
        height: auto;
        margin: 1 0;
    }

    .form-row Input {
        width: 1fr;
        margin-right: 1;
    }

    .form-row Select {
        width: 30;
        margin-right: 1;
    }

    .inline-label {
        width: auto;
        height: 3;
        padding: 1 1;
    }

    TabbedContent {
        height: 1fr;
    }

    TabPane {
        padding: 1 0;
        height: 1fr;
    }

    DataTable {
        height: 1fr;
        min-height: 8;
    }

    .detail-panel, .log-panel, .status-panel, .chat-panel {
        height: 1fr;
        min-height: 6;
    }

    .status-panel {
        height: auto;
        max-height: 10;
    }

    .log-panel, .chat-panel, .detail-panel {
        border: round $primary;
        padding: 0 1;
    }

    RichLog {
        height: 1fr;
    }

    .output-panel {
        height: auto;
        min-height: 3;
        padding: 0 1;
        color: $text;
    }

    ModalScreen {
        align: center middle;
        background: $background 60%;
    }

    .modal-dialog {
        width: 70;
        height: auto;
        max-height: 90%;
        background: $surface;
        border: thick $primary;
        padding: 1 2;
    }

    .modal-wide {
        width: 100;
    }

    .modal-title {
        text-style: bold;
        color: $accent;
        height: auto;
        margin-bottom: 1;
    }

    .modal-message {
        height: auto;
    }

    .modal-scroll {
        max-height: 24;
        height: auto;
    }

    .modal-buttons {
        height: auto;
        margin-top: 1;
        align-horizontal: right;
    }

    .modal-buttons Button {
        margin-left: 1;
    }

    .form-label {
        height: 1;
        margin-top: 1;
        color: $text-muted;
    }

    .form-fields {
        height: auto;
        max-height: 26;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("1", "nav_dashboard", "Dashboard"),
        Binding("2", "nav_models", "Models"),
        Binding("3", "nav_hardware", "Hardware"),
        Binding("4", "nav_runtime", "Runtime"),
        Binding("5", "nav_pipelines", "Pipelines"),
        Binding("6", "nav_confidence", "Confidence"),
        Binding("7", "nav_library", "Library"),
        Binding("8", "nav_config", "Config"),
        Binding("9", "nav_skills", "Skills"),
        Binding("0", "nav_agent", "Agent"),
        Binding("d", "nav_diagnostics", "Diagnostics"),
        Binding("c", "nav_console", "Console"),
        Binding("question_mark", "help", "Help"),
        Binding("f1", "help", "Help"),
    ]

    def __init__(self, backend: TuiBackend | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self.backend = backend or CoreBackend()
        self.current_page = "dashboard"

    def compose(self) -> ComposeResult:
        yield Sidebar(id="sidebar")
        with Vertical(id="main-content"):
            with Vertical(id="page-container"):
                for index, page_class in enumerate(PAGES):
                    classes = "screen-page"
                    if index == 0:
                        classes += " screen-page-active"
                    yield page_class(classes=classes, id=f"page-{page_class.page_id}")
            yield Static("Ready", id="status-bar")

    def on_mount(self) -> None:
        self.show_page("dashboard")

    def show_page(self, screen_id: str) -> None:
        """Show one page and refresh it."""
        try:
            target = self.query_one(f"#page-{screen_id}", Page)
        except Exception:
            return
        for page in self.query(".screen-page"):
            page.remove_class("screen-page-active")
        target.add_class("screen-page-active")
        self.current_page = screen_id
        try:
            self.query_one("#sidebar", Sidebar).set_active(screen_id)
        except Exception:
            pass
        target.on_show()
        self.set_status(f"{target.__class__.__name__.replace('Screen', '')} · ready")

    def set_status(self, message: str) -> None:
        try:
            self.query_one("#status-bar", Static).update(message)
        except Exception:
            pass

    def action_help(self) -> None:
        menu = "\n".join(
            [
                "[b]Navigation[/b]",
                "  1 Dashboard    2 Models       3 Hardware     4 Runtime",
                "  5 Pipelines    6 Confidence   7 Library      8 Config",
                "  9 Skills       0 Agent        D Diagnostics  C Console",
                "  ? / F1 Help    q Quit",
                "",
                "[b]Screen coverage[/b]",
                "  Models: list, search, download, delete, scan, migrate",
                "  Hardware: scan, show, validate",
                "  Runtime: show, validate, optimize, chat",
                "  Pipelines: run, quick run, status, suggestions",
                "  Confidence: show, detail, domains, compute, reset",
                "  Library: domains, suites, questions, categories",
                "  Config: overview, get/set, logging, pipeline",
                "  Skills: tools, SKILL.md, MCP servers",
                "  Agent: chat with tools, memory, sessions, read-only",
                "  Diagnostics: doctor, demo seed, capability matrix",
                "  Console: any non-interactive CLI command",
                "",
                "[dim]Long operations run in worker threads; the UI stays responsive.[/dim]",
            ]
        )
        self.push_screen(MessageModal("Polymind help", menu))

    def action_nav_dashboard(self) -> None:
        self.show_page("dashboard")

    def action_nav_models(self) -> None:
        self.show_page("models")

    def action_nav_hardware(self) -> None:
        self.show_page("hardware")

    def action_nav_runtime(self) -> None:
        self.show_page("runtime")

    def action_nav_pipelines(self) -> None:
        self.show_page("pipelines")

    def action_nav_confidence(self) -> None:
        self.show_page("confidence")

    def action_nav_library(self) -> None:
        self.show_page("library")

    def action_nav_config(self) -> None:
        self.show_page("config")

    def action_nav_skills(self) -> None:
        self.show_page("skills")

    def action_nav_agent(self) -> None:
        self.show_page("agent")

    def action_nav_diagnostics(self) -> None:
        self.show_page("diagnostics")

    def action_nav_console(self) -> None:
        self.show_page("console")


def main() -> None:
    PolymindApp().run()


if __name__ == "__main__":
    main()
