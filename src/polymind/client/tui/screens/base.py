"""Shared helpers for TUI pages."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import DataTable, RichLog, Select, Static

from polymind.client.tui.widgets.modals import ConfirmModal, DetailModal, FormModal


class Page(Widget):
    """Base class for a sidebar page."""

    page_id = ""

    @property
    def backend(self):
        return self.app.backend

    def compose(self) -> ComposeResult:  # pragma: no cover - overridden by pages
        yield Static("")

    def refresh_data(self) -> None:
        """Load data from the backend. Called whenever the page is shown."""

    def on_show(self) -> None:
        self.refresh_data()

    def set_status(self, message: str) -> None:
        self.app.set_status(message)

    def write_output(self, output: Static | RichLog | None, text: str) -> None:
        if output is None:
            return
        if isinstance(output, RichLog):
            output.write(text)
        else:
            output.update(text)

    async def run_action(
        self,
        label: str,
        function: Callable[[], Any],
        output: Static | RichLog | None = None,
        *,
        refresh: bool = False,
    ) -> Any:
        """Run a backend call off the UI thread and report the result."""
        self.set_status(f"{label}…")
        try:
            result = await asyncio.to_thread(function)
        except Exception as exc:
            message = f"{label} failed: {exc}"
            self.set_status(message)
            self.write_output(output, f"[red]{message}[/red]")
            self.app.notify(message, severity="error")
            return None

        text = str(result)
        self.write_output(output, text)
        self.app.notify(f"{label} complete", severity="information")
        self.set_status(f"{label} complete")
        if refresh:
            self.refresh_data()
        return result

    def form_action(
        self,
        title: str,
        fields: list[dict[str, Any]],
        handler: Callable[[dict[str, Any]], Awaitable[None]],
        *,
        submit_label: str = "Save",
        refresh: bool = False,
    ) -> None:
        """Open a form modal and run an async handler with its result."""

        def on_result(result: dict[str, Any] | None) -> None:
            if result is None:
                return
            self.run_worker(self._handle_form(handler, result, refresh), exclusive=True)

        self.app.push_screen(FormModal(title, fields, submit_label=submit_label), on_result)

    async def _handle_form(
        self,
        handler: Callable[[dict[str, Any]], Awaitable[None]],
        result: dict[str, Any],
        refresh: bool,
    ) -> None:
        await handler(result)
        if refresh:
            self.refresh_data()

    def confirm_action(
        self,
        title: str,
        message: str,
        handler: Callable[[], Awaitable[None]],
        *,
        danger: bool = False,
        confirm_label: str = "Confirm",
    ) -> None:
        """Ask for confirmation, then run an async handler."""

        def on_result(confirmed: bool | None) -> None:
            if confirmed:
                self.run_worker(handler(), exclusive=True)

        self.app.push_screen(
            ConfirmModal(
                title,
                message,
                confirm_label=confirm_label,
                danger=danger,
            ),
            on_result,
        )

    def show_detail(self, title: str, text: str) -> None:
        self.app.push_screen(DetailModal(title, text))

    def selected_key(self, table: DataTable) -> str | None:
        """Return the row key under the cursor, if any."""
        if table.row_count == 0:
            return None
        try:
            cell_key = table.coordinate_to_cell_key(table.cursor_coordinate)
        except Exception:
            return None
        return str(cell_key.row_key.value)

    def selected_row(self, table: DataTable) -> list[Any] | None:
        if table.row_count == 0:
            return None
        try:
            return list(table.get_row_at(table.cursor_row))
        except Exception:
            return None

    @staticmethod
    def select_value(select: Select) -> str:
        """Return a selected value as a string, or '' when nothing is selected."""
        if select.is_blank():
            return ""
        return str(select.value)
