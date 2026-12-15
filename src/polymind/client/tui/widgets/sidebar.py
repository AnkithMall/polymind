"""Sidebar navigation for the Polymind TUI."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

NAV_ITEMS: list[tuple[str, str, str]] = [
    ("dashboard", "Dashboard", "1"),
    ("models", "Models", "2"),
    ("hardware", "Hardware", "3"),
    ("runtime", "Runtime", "4"),
    ("pipelines", "Pipelines", "5"),
    ("confidence", "Confidence", "6"),
    ("library", "Library", "7"),
    ("config", "Config", "8"),
    ("skills", "Skills", "9"),
    ("agent", "Agent", "0"),
    ("diagnostics", "Diagnostics", "D"),
    ("console", "Console", "C"),
]


class Sidebar(Vertical):
    """Navigation list with a compact shortcut hint."""

    def compose(self) -> ComposeResult:
        yield Static("[b]POLYMIND[/b]", classes="brand")
        yield Static("local LLM toolkit", classes="brand-sub")
        yield OptionList(
            *[Option(f"{key}  {label}", id=page_id) for page_id, label, key in NAV_ITEMS],
            id="nav-list",
            compact=True,
        )
        yield Static("", classes="spacer")
        yield Static("[dim]?  help[/dim]", classes="nav-hint")
        yield Static("[dim]q  quit[/dim]", classes="nav-hint")

    def on_mount(self) -> None:
        self.set_active("dashboard")

    def set_active(self, page_id: str) -> None:
        try:
            option_list = self.query_one("#nav-list", OptionList)
        except Exception:
            return
        for index in range(option_list.option_count):
            option = option_list.get_option_at_index(index)
            if option.id == page_id:
                option_list.highlighted = index
                break

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option.id:
            self.app.show_page(event.option.id)
