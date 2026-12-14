"""Library screen — domains, suites, questions, and categories."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Static, TabbedContent, TabPane

from polymind.client.tui.screens.base import Page

DIFFICULTIES = [
    ("easy", "easy"),
    ("medium", "medium"),
    ("hard", "hard"),
    ("expert", "expert"),
]
EVALUATIONS = [
    ("hybrid", "hybrid"),
    ("exact match", "exact_match"),
    ("keyword match", "keyword_match"),
    ("code execution", "code_execution"),
    ("llm judge", "llm_judge"),
]


class LibraryScreen(Page):
    """Manage scoring domains, suites, questions, and categories."""

    page_id = "library"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Library", classes="title")
            yield Static(
                "Domains and categories are the same routing concept; suites and "
                "questions define how models are scored.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Domains", id="library-tab-domains"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="library-domains-refresh", variant="primary")
                        yield Button("Show", id="library-domain-show")
                        yield Button("Create", id="library-domain-create")
                        yield Button("Edit", id="library-domain-edit")
                        yield Button("Delete", id="library-domain-delete", variant="error")
                        yield Button("Export", id="library-domain-export")
                        yield Button("Import", id="library-domain-import")
                    yield DataTable(id="library-domains")
                with TabPane("Suites & Questions", id="library-tab-suites"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="library-suites-refresh", variant="primary")
                        yield Button("Show suite", id="library-suite-show")
                        yield Button("Create suite", id="library-suite-create")
                        yield Button("Edit suite", id="library-suite-edit")
                        yield Button("Delete suite", id="library-suite-delete", variant="error")
                    with Horizontal(classes="button-row"):
                        yield Button("Add question", id="library-question-add")
                        yield Button("Edit question", id="library-question-edit")
                        yield Button(
                            "Remove question", id="library-question-remove", variant="error"
                        )
                    yield DataTable(id="library-suites")
                with TabPane("Categories", id="library-tab-categories"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="library-categories-refresh", variant="primary")
                        yield Button("Show", id="library-category-show")
                        yield Button("Add", id="library-category-add")
                        yield Button("Edit", id="library-category-edit")
                        yield Button("Delete", id="library-category-delete", variant="error")
                        yield Button("Clone", id="library-category-clone")
                    yield DataTable(id="library-categories")

    def on_mount(self) -> None:
        domains = self.query_one("#library-domains", DataTable)
        domains.add_columns("ID", "Name", "Type", "Suites", "Questions", "Aliases")
        domains.cursor_type = "row"
        suites = self.query_one("#library-suites", DataTable)
        suites.add_columns("Domain", "Suite ID", "Name", "Difficulty", "Questions")
        suites.cursor_type = "row"
        categories = self.query_one("#library-categories", DataTable)
        categories.add_columns("ID", "Name", "Type", "Suites", "Questions", "Aliases")
        categories.cursor_type = "row"

    def refresh_data(self) -> None:
        domains = self.backend.domains()
        domains_table = self.query_one("#library-domains", DataTable)
        domains_table.clear()
        categories_table = self.query_one("#library-categories", DataTable)
        categories_table.clear()
        for domain in domains:
            values = (
                domain.id,
                domain.name,
                domain.kind,
                str(domain.suites),
                str(domain.questions),
                domain.aliases,
            )
            domains_table.add_row(*values, key=domain.id)
            categories_table.add_row(*values, key=domain.id)

        suites_table = self.query_one("#library-suites", DataTable)
        suites_table.clear()
        for suite in self.backend.suites():
            suites_table.add_row(
                suite.domain_id,
                suite.suite_id,
                suite.name,
                suite.difficulty,
                str(suite.questions),
                key=f"{suite.domain_id}:{suite.suite_id}",
            )
        self.set_status("Library refreshed")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case (
                "library-domains-refresh" | "library-categories-refresh" | "library-suites-refresh"
            ):
                self.refresh_data()
            case "library-domain-show" | "library-category-show":
                self._show_domain(
                    "library-domains"
                    if event.button.id == "library-domain-show"
                    else "library-categories"
                )
            case "library-domain-create":
                self._create_domain()
            case "library-domain-edit":
                self._edit_domain()
            case "library-domain-delete":
                self._delete_domain()
            case "library-domain-export":
                self._export_domain()
            case "library-domain-import":
                self._import_domain()
            case "library-suite-show":
                self._show_suite()
            case "library-suite-create":
                self._create_suite()
            case "library-suite-edit":
                self._edit_suite()
            case "library-suite-delete":
                self._delete_suite()
            case "library-question-add":
                self._add_question()
            case "library-question-edit":
                self._edit_question()
            case "library-question-remove":
                self._remove_question()
            case "library-category-add":
                self._add_category()
            case "library-category-edit":
                self._edit_domain(category=True)
            case "library-category-delete":
                self._delete_domain(category=True)
            case "library-category-clone":
                self._clone_category()

    # ── Domains and categories ──────────────────────────────

    def _show_domain(self, table_id: str = "library-domains") -> None:
        domain_id = self.selected_key(self.query_one(f"#{table_id}", DataTable))
        if not domain_id:
            self.app.notify("Select a row first.", severity="warning")
            return
        try:
            self.show_detail(f"Domain · {domain_id}", self.backend.domain_detail(domain_id))
        except Exception as exc:
            self.app.notify(str(exc), severity="error")

    def _create_domain(self) -> None:
        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Create domain",
                lambda: self.backend.create_domain(
                    str(values["id"]),
                    str(values["name"]),
                    str(values.get("description", "")),
                ),
                refresh=True,
            )

        self.form_action(
            "Create domain",
            [
                {"key": "id", "label": "Domain ID", "placeholder": "my_domain"},
                {"key": "name", "label": "Display name", "placeholder": "My Domain"},
                {"key": "description", "label": "Description", "value": ""},
            ],
            submit,
            submit_label="Create",
        )

    def _edit_domain(self, *, category: bool = False) -> None:
        table_id = "library-categories" if category else "library-domains"
        domain_id = self.selected_key(self.query_one(f"#{table_id}", DataTable))
        if not domain_id:
            self.app.notify("Select a custom domain first.", severity="warning")
            return

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Update domain",
                lambda: self.backend.update_domain(
                    domain_id,
                    str(values.get("name", "")),
                    str(values.get("description", "")),
                    str(values.get("aliases", "")),
                ),
                refresh=True,
            )

        self.form_action(
            f"Edit {domain_id}",
            [
                {"key": "name", "label": "Display name", "value": ""},
                {"key": "description", "label": "Description", "value": ""},
                {
                    "key": "aliases",
                    "label": "Aliases (comma-separated)",
                    "value": "",
                },
            ],
            submit,
        )

    def _delete_domain(self, *, category: bool = False) -> None:
        table_id = "library-categories" if category else "library-domains"
        domain_id = self.selected_key(self.query_one(f"#{table_id}", DataTable))
        if not domain_id:
            self.app.notify("Select a row first.", severity="warning")
            return

        async def remove() -> None:
            await self.run_action(
                "Delete domain",
                lambda: self.backend.delete_domain(domain_id),
                refresh=True,
            )

        self.confirm_action(
            "Delete domain",
            f"Delete domain {domain_id} and all of its suites?",
            remove,
            danger=True,
            confirm_label="Delete",
        )

    def _export_domain(self) -> None:
        domain_id = self.selected_key(self.query_one("#library-domains", DataTable)) or ""

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Export domain",
                lambda: self.backend.export_domain(
                    str(values["domain_id"]), str(values.get("path", ""))
                ),
                refresh=False,
            )

        self.form_action(
            "Export domain",
            [
                {"key": "domain_id", "label": "Domain ID", "value": domain_id},
                {"key": "path", "label": "Output path (blank = <id>.yaml)", "value": ""},
            ],
            submit,
        )

    def _import_domain(self) -> None:
        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Import domain",
                lambda: self.backend.import_domain(str(values["path"])),
                refresh=True,
            )

        self.form_action(
            "Import domain",
            [{"key": "path", "label": "YAML file path", "placeholder": "domain.yaml"}],
            submit,
        )

    def _add_category(self) -> None:
        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Create category",
                lambda: self.backend.create_category(
                    str(values["id"]),
                    str(values["name"]),
                    str(values.get("description", "")),
                    str(values.get("aliases", "")),
                ),
                refresh=True,
            )

        self.form_action(
            "Add category",
            [
                {"key": "id", "label": "Category ID", "placeholder": "frontend"},
                {"key": "name", "label": "Display name", "placeholder": "Frontend"},
                {"key": "description", "label": "Description", "value": ""},
                {"key": "aliases", "label": "Aliases (comma-separated)", "value": ""},
            ],
            submit,
            submit_label="Add",
        )

    def _clone_category(self) -> None:
        category_id = self.selected_key(self.query_one("#library-categories", DataTable)) or ""

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Clone category",
                lambda: self.backend.clone_category(
                    str(values["category_id"]), str(values["new_id"])
                ),
                refresh=True,
            )

        self.form_action(
            "Clone category",
            [
                {"key": "category_id", "label": "Source category", "value": category_id},
                {"key": "new_id", "label": "New category ID", "value": ""},
            ],
            submit,
        )

    # ── Suites ──────────────────────────────────────────────

    def _show_suite(self) -> None:
        key = self.selected_key(self.query_one("#library-suites", DataTable))
        if not key:
            self.app.notify("Select a suite first.", severity="warning")
            return
        domain_id, _, suite_id = key.partition(":")
        try:
            self.show_detail(
                f"Suite · {suite_id}",
                self.backend.suite_detail(domain_id, suite_id),
            )
        except Exception as exc:
            self.app.notify(str(exc), severity="error")

    def _create_suite(self) -> None:
        domain_id = self.selected_key(self.query_one("#library-domains", DataTable)) or ""

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Create suite",
                lambda: self.backend.create_suite(
                    str(values["domain_id"]),
                    str(values["suite_id"]),
                    str(values["name"]),
                    str(values.get("description", "")),
                    str(values.get("difficulty", "medium")),
                ),
                refresh=True,
            )

        self.form_action(
            "Create suite",
            [
                {
                    "key": "domain_id",
                    "label": "Custom domain ID",
                    "value": domain_id,
                    "placeholder": "my_domain",
                },
                {"key": "suite_id", "label": "Suite ID", "placeholder": "core"},
                {"key": "name", "label": "Suite name", "placeholder": "Core"},
                {"key": "description", "label": "Description", "value": ""},
                {
                    "key": "difficulty",
                    "label": "Difficulty",
                    "type": "select",
                    "options": DIFFICULTIES,
                    "value": "medium",
                },
            ],
            submit,
            submit_label="Create",
        )

    def _edit_suite(self) -> None:
        key = self.selected_key(self.query_one("#library-suites", DataTable))
        if not key:
            self.app.notify("Select a suite first.", severity="warning")
            return
        domain_id, _, suite_id = key.partition(":")

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Update suite",
                lambda: self.backend.update_suite(
                    domain_id,
                    suite_id,
                    str(values.get("name", "")),
                    str(values.get("description", "")),
                    str(values.get("difficulty", "")),
                ),
                refresh=True,
            )

        self.form_action(
            f"Edit suite · {suite_id}",
            [
                {"key": "name", "label": "Suite name", "value": ""},
                {"key": "description", "label": "Description", "value": ""},
                {
                    "key": "difficulty",
                    "label": "Difficulty",
                    "type": "select",
                    "options": DIFFICULTIES,
                    "value": "medium",
                },
            ],
            submit,
        )

    def _delete_suite(self) -> None:
        key = self.selected_key(self.query_one("#library-suites", DataTable))
        if not key:
            self.app.notify("Select a suite first.", severity="warning")
            return
        domain_id, _, suite_id = key.partition(":")

        async def remove() -> None:
            await self.run_action(
                "Delete suite",
                lambda: self.backend.delete_suite(domain_id, suite_id),
                refresh=True,
            )

        self.confirm_action(
            "Delete suite",
            f"Delete suite {suite_id} and all of its questions?",
            remove,
            danger=True,
            confirm_label="Delete",
        )

    # ── Questions ───────────────────────────────────────────

    def _add_question(self) -> None:
        key = self.selected_key(self.query_one("#library-suites", DataTable)) or ":"
        domain_id, _, suite_id = key.partition(":")

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Add question",
                lambda: self.backend.add_question(
                    str(values["domain_id"]),
                    str(values["suite_id"]),
                    str(values["question_id"]),
                    str(values["prompt"]),
                    str(values["expected"]),
                    str(values.get("evaluation", "hybrid")),
                    str(values.get("keywords", "")),
                ),
                refresh=True,
            )

        self.form_action(
            "Add question",
            [
                {"key": "domain_id", "label": "Domain ID", "value": domain_id},
                {"key": "suite_id", "label": "Suite ID", "value": suite_id},
                {"key": "question_id", "label": "Question ID", "placeholder": "q1"},
                {"key": "prompt", "label": "Question prompt", "value": ""},
                {"key": "expected", "label": "Expected answer", "value": ""},
                {
                    "key": "evaluation",
                    "label": "Evaluation method",
                    "type": "select",
                    "options": EVALUATIONS,
                    "value": "hybrid",
                },
                {"key": "keywords", "label": "Keywords (comma-separated)", "value": ""},
            ],
            submit,
            submit_label="Add",
        )

    def _edit_question(self) -> None:
        key = self.selected_key(self.query_one("#library-suites", DataTable)) or ":"
        domain_id, _, suite_id = key.partition(":")

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Update question",
                lambda: self.backend.update_question(
                    str(values["domain_id"]),
                    str(values["suite_id"]),
                    str(values["question_id"]),
                    str(values.get("prompt", "")),
                    str(values.get("expected", "")),
                    str(values.get("evaluation", "")),
                    str(values.get("keywords", "")),
                ),
                refresh=True,
            )

        self.form_action(
            "Edit question",
            [
                {"key": "domain_id", "label": "Domain ID", "value": domain_id},
                {"key": "suite_id", "label": "Suite ID", "value": suite_id},
                {"key": "question_id", "label": "Question ID", "value": ""},
                {"key": "prompt", "label": "New prompt (blank = keep)", "value": ""},
                {"key": "expected", "label": "New expected (blank = keep)", "value": ""},
                {
                    "key": "evaluation",
                    "label": "Evaluation method (blank = keep)",
                    "type": "select",
                    "options": EVALUATIONS,
                    "value": "",
                    "allow_blank": True,
                },
                {"key": "keywords", "label": "Keywords (blank = keep)", "value": ""},
            ],
            submit,
        )

    def _remove_question(self) -> None:
        key = self.selected_key(self.query_one("#library-suites", DataTable)) or ":"
        domain_id, _, suite_id = key.partition(":")

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Remove question",
                lambda: self.backend.remove_question(
                    str(values["domain_id"]),
                    str(values["suite_id"]),
                    str(values["question_id"]),
                ),
                refresh=True,
            )

        self.form_action(
            "Remove question",
            [
                {"key": "domain_id", "label": "Domain ID", "value": domain_id},
                {"key": "suite_id", "label": "Suite ID", "value": suite_id},
                {"key": "question_id", "label": "Question ID", "value": ""},
            ],
            submit,
            submit_label="Remove",
        )
