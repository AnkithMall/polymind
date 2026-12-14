"""Models screen — installed models, Hugging Face search, and maintenance."""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Button,
    DataTable,
    Input,
    RichLog,
    Select,
    Static,
    TabbedContent,
    TabPane,
)

from polymind.client.tui.screens.base import Page

SEARCH_SORTS = [
    ("downloads", "downloads"),
    ("created_at", "created_at"),
    ("last_modified", "last_modified"),
    ("likes", "likes"),
    ("trending_score", "trending_score"),
]


class ModelScreen(Page):
    """Browse installed models, search Hugging Face, and repair the registry."""

    page_id = "models"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._search_results: list[object] = []

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Models", classes="title")
            yield Static(
                "Installed GGUF models, Hugging Face search, and registry maintenance.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Installed", id="models-tab-installed"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="models-refresh", variant="primary")
                        yield Button("Scan registry", id="models-scan")
                        yield Button("Scan directory…", id="models-scan-dir")
                        yield Button("Delete selected", id="models-delete", variant="error")
                    yield DataTable(id="models-table")
                    yield Static(
                        "Select a row and press Delete selected. Missing files can be "
                        "repaired with Scan registry.",
                        classes="hint",
                    )
                with TabPane("Search", id="models-tab-search"):
                    with Horizontal(classes="form-row"):
                        yield Input(
                            placeholder="Search Hugging Face GGUF models", id="models-query"
                        )
                        yield Input(placeholder="Limit (20)", id="models-limit")
                        yield Input(placeholder="Quant (Q4_K_M)", id="models-quant")
                        yield Input(placeholder="Max size (4GiB)", id="models-max-size")
                    with Horizontal(classes="form-row"):
                        yield Input(placeholder="Author / org", id="models-author")
                        yield Input(placeholder="Min size (500MiB)", id="models-min-size")
                        yield Select(
                            SEARCH_SORTS,
                            prompt="Sort",
                            value="downloads",
                            allow_blank=False,
                            id="models-sort",
                        )
                    with Horizontal(classes="button-row"):
                        yield Button("Search", id="models-search", variant="primary")
                        yield Button("Download selected", id="models-download")
                    yield DataTable(id="models-search-table")
                    yield Static(
                        "Search requires network access. Downloaded files are registered "
                        "automatically.",
                        classes="hint",
                    )
                with TabPane("Maintenance", id="models-tab-maintenance"):
                    with Horizontal(classes="button-row"):
                        yield Button("Scan all locations", id="models-scan-all")
                        yield Button(
                            "Migrate legacy models", id="models-migrate", variant="warning"
                        )
                    with VerticalScroll(classes="log-panel"):
                        yield RichLog(id="models-log", markup=True, wrap=True)

    def on_mount(self) -> None:
        table = self.query_one("#models-table", DataTable)
        table.add_columns("ID", "Filename", "Size", "Quant", "Status", "Path")
        table.cursor_type = "row"
        search = self.query_one("#models-search-table", DataTable)
        search.add_columns("Repository", "Filename", "Size", "Quant", "Compatibility", "Have")
        search.cursor_type = "row"

    def refresh_data(self) -> None:
        table = self.query_one("#models-table", DataTable)
        table.clear()
        for model in self.backend.list_models():
            table.add_row(
                model.id,
                model.filename,
                model.size,
                model.quantization,
                model.status,
                model.path,
                key=model.id,
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "models-refresh":
                self.refresh_data()
                self.set_status("Models refreshed")
            case "models-scan":
                self._scan()
            case "models-scan-dir":
                self._scan_directory()
            case "models-scan-all":
                self._scan(all_locations=True)
            case "models-delete":
                self._delete()
            case "models-search":
                self._search()
            case "models-download":
                self._download()
            case "models-migrate":
                self._migrate()

    def _scan(self, *, all_locations: bool = False) -> None:
        async def action() -> None:
            await self.run_action(
                "Scan models",
                lambda: self.backend.scan_models(scan_all=all_locations),
                self.query_one("#models-log", RichLog),
                refresh=True,
            )

        self.run_worker(action(), exclusive=True)

    def _scan_directory(self) -> None:
        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Scan directory",
                lambda: self.backend.scan_models(str(values.get("directory", ""))),
                self.query_one("#models-log", RichLog),
                refresh=True,
            )

        self.form_action(
            "Scan for GGUF models",
            [
                {
                    "key": "directory",
                    "label": "Directory to scan",
                    "placeholder": "/path/to/models",
                }
            ],
            submit,
            submit_label="Scan",
        )

    def _delete(self) -> None:
        model_id = self.selected_key(self.query_one("#models-table", DataTable))
        if model_id is None:
            self.app.notify("Select a model first.", severity="warning")
            return

        async def remove() -> None:
            await self.run_action(
                "Delete model",
                lambda: self.backend.delete_model(model_id),
                refresh=True,
            )

        self.confirm_action(
            "Delete model",
            f"Delete model {model_id} and its file from disk?",
            remove,
            danger=True,
            confirm_label="Delete",
        )

    def _search(self) -> None:
        query = self.query_one("#models-query", Input).value.strip()
        if not query:
            self.app.notify("Enter a search query.", severity="warning")
            return
        limit_raw = self.query_one("#models-limit", Input).value.strip()
        limit = int(limit_raw) if limit_raw.isdigit() else 20
        quantization = self.query_one("#models-quant", Input).value.strip()
        max_size = self.query_one("#models-max-size", Input).value.strip()
        author = self.query_one("#models-author", Input).value.strip()
        min_size = self.query_one("#models-min-size", Input).value.strip()
        sort = self.select_value(self.query_one("#models-sort", Select)) or "downloads"

        async def action() -> None:
            results = await self.run_action(
                "Search models",
                lambda: self.backend.search_models(
                    query, limit, quantization, max_size, author, min_size, sort
                ),
            )
            if results is None:
                return
            self._search_results = list(results)
            table = self.query_one("#models-search-table", DataTable)
            table.clear()
            for item in results:
                table.add_row(
                    item.repo_id,
                    item.filename,
                    item.size,
                    item.quantization,
                    item.compatibility,
                    "yes" if item.downloaded else "",
                    key=item.filename,
                )

        self.run_worker(action(), exclusive=True)

    def _download(self) -> None:
        table = self.query_one("#models-search-table", DataTable)
        row = self.selected_row(table)
        repo_id = str(row[0]) if row else ""
        filename = str(row[1]) if row else ""

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Download model",
                lambda: self.backend.download_model(
                    str(values["repo_id"]),
                    str(values["filename"]),
                    str(values.get("output", "")),
                ),
            )
            self.refresh_data()

        self.form_action(
            "Download model",
            [
                {
                    "key": "repo_id",
                    "label": "Hugging Face repository",
                    "value": repo_id,
                    "placeholder": "bartowski/Llama-3.2-3B-Instruct-GGUF",
                },
                {
                    "key": "filename",
                    "label": "GGUF filename",
                    "value": filename,
                    "placeholder": "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
                },
                {
                    "key": "output",
                    "label": "Output directory (blank = model directory)",
                    "value": "",
                },
            ],
            submit,
            submit_label="Download",
        )

    def _migrate(self) -> None:
        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Migrate models",
                lambda: self.backend.migrate_models(str(values.get("source", ""))),
                self.query_one("#models-log", RichLog),
                refresh=True,
            )

        self.form_action(
            "Migrate legacy models",
            [
                {
                    "key": "source",
                    "label": "Source directory (blank = auto-detect)",
                    "value": "",
                    "placeholder": "~/old-models",
                }
            ],
            submit,
            submit_label="Migrate",
        )
