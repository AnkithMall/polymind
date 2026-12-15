"""Skills screen — tools, SKILL.md packages, and MCP servers."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, DataTable, Static, TabbedContent, TabPane

from polymind.client.tui.screens.base import Page


class SkillsScreen(Page):
    """Browse skills and manage MCP servers."""

    page_id = "skills"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Skills", classes="title")
            yield Static(
                "Tool skills, SKILL.md packages, and Model Context Protocol servers.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Tools", id="skills-tab-tools"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="skills-refresh", variant="primary")
                        yield Button("Show", id="skills-show")
                        yield Button("Enable", id="skills-enable")
                        yield Button("Disable", id="skills-disable")
                        yield Button("Test", id="skills-test")
                        yield Button("Install", id="skills-install", variant="warning")
                    yield DataTable(id="skills-table")
                    with VerticalScroll(classes="status-panel"):
                        yield Static("Loading skills status…", id="skills-status")
                with TabPane("SKILL.md", id="skills-tab-agent"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="agent-skills-refresh", variant="primary")
                        yield Button("Show content", id="agent-skills-show")
                    yield DataTable(id="agent-skills-table")
                with TabPane("MCP", id="skills-tab-mcp"):
                    with Horizontal(classes="button-row"):
                        yield Button("Refresh", id="mcp-refresh", variant="primary")
                        yield Button("Show tools", id="mcp-tools")
                        yield Button("Enable", id="mcp-enable")
                        yield Button("Disable", id="mcp-disable")
                        yield Button("Remove", id="mcp-remove", variant="error")
                        yield Button("Add server", id="mcp-add", variant="warning")
                    yield DataTable(id="mcp-table")

    def on_mount(self) -> None:
        tools = self.query_one("#skills-table", DataTable)
        tools.add_columns("Name", "Status", "Source", "Description", "Permissions", "Approval")
        tools.cursor_type = "row"
        agent = self.query_one("#agent-skills-table", DataTable)
        agent.add_columns("Name", "Source", "Description")
        agent.cursor_type = "row"
        mcp = self.query_one("#mcp-table", DataTable)
        mcp.add_columns("Server", "Transport", "Tools", "Status", "Target")
        mcp.cursor_type = "row"

    def refresh_data(self) -> None:
        table = self.query_one("#skills-table", DataTable)
        table.clear()
        for skill in self.backend.skills():
            table.add_row(
                skill.name,
                skill.status,
                skill.source,
                skill.description,
                skill.permissions,
                skill.approval,
                key=skill.name,
            )

        agent_table = self.query_one("#agent-skills-table", DataTable)
        agent_table.clear()
        for skill in self.backend.agent_skills():
            agent_table.add_row(
                skill.name,
                skill.source,
                skill.description,
                key=skill.name,
            )

        mcp_table = self.query_one("#mcp-table", DataTable)
        mcp_table.clear()
        for server in self.backend.mcp_servers():
            mcp_table.add_row(
                server.name,
                server.transport,
                server.tools,
                server.status,
                server.target,
                key=server.name,
            )
        try:
            self.query_one("#skills-status", Static).update(self.backend.skills_status())
        except Exception as exc:
            self.query_one("#skills-status", Static).update(
                f"[yellow]Status unavailable:[/yellow] {exc}"
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "skills-refresh" | "agent-skills-refresh" | "mcp-refresh":
                self.refresh_data()
            case "skills-show":
                self._show_skill()
            case "skills-enable":
                self._toggle_skill(True)
            case "skills-disable":
                self._toggle_skill(False)
            case "skills-test":
                self._test_skill()
            case "skills-install":
                self._install_skill()
            case "agent-skills-show":
                self._show_agent_skill()
            case "mcp-tools":
                self._mcp_tools()
            case "mcp-enable":
                self._toggle_mcp(True)
            case "mcp-disable":
                self._toggle_mcp(False)
            case "mcp-remove":
                self._remove_mcp()
            case "mcp-add":
                self._add_mcp()

    def _show_skill(self) -> None:
        name = self.selected_key(self.query_one("#skills-table", DataTable))
        if not name:
            self.app.notify("Select a skill first.", severity="warning")
            return
        try:
            self.show_detail(f"Skill · {name}", self.backend.skill_detail(name))
        except Exception as exc:
            self.app.notify(str(exc), severity="error")

    def _show_agent_skill(self) -> None:
        name = self.selected_key(self.query_one("#agent-skills-table", DataTable))
        if not name:
            self.app.notify("Select a SKILL.md package first.", severity="warning")
            return
        try:
            self.show_detail(f"SKILL.md · {name}", self.backend.skill_detail(name))
        except Exception as exc:
            self.app.notify(str(exc), severity="error")

    def _toggle_skill(self, enabled: bool) -> None:
        name = self.selected_key(self.query_one("#skills-table", DataTable))
        if not name:
            self.app.notify("Select a skill first.", severity="warning")
            return

        async def action() -> None:
            await self.run_action(
                f"{'Enable' if enabled else 'Disable'} skill",
                lambda: self.backend.toggle_skill(name, enabled),
                refresh=True,
            )

        self.run_worker(action(), exclusive=True)

    def _test_skill(self) -> None:
        name = self.selected_key(self.query_one("#skills-table", DataTable)) or ""

        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Test skill",
                lambda: self.backend.test_skill(
                    str(values["name"]), str(values.get("arguments", "{}"))
                ),
            )

        self.form_action(
            "Test skill",
            [
                {"key": "name", "label": "Skill name", "value": name},
                {
                    "key": "arguments",
                    "label": "Arguments (JSON object)",
                    "value": "{}",
                },
            ],
            submit,
            submit_label="Run",
        )

    def _install_skill(self) -> None:
        async def submit(values: dict[str, object]) -> None:
            result = await self.run_action(
                "Install skill",
                lambda: self.backend.install_skill(str(values["path"])),
                refresh=False,
            )
            if result is not None:
                self.refresh_data()

        self.form_action(
            "Install skill",
            [
                {
                    "key": "path",
                    "label": "File or directory",
                    "placeholder": "~/my-skill",
                }
            ],
            submit,
            submit_label="Install",
        )

    def _mcp_tools(self) -> None:
        name = self.selected_key(self.query_one("#mcp-table", DataTable))
        if not name:
            self.app.notify("Select an MCP server first.", severity="warning")
            return

        async def action() -> None:
            result = await self.run_action(
                "List MCP tools",
                lambda: self.backend.mcp_tools(name),
            )
            if result is not None:
                self.show_detail(f"MCP tools · {name}", str(result))

        self.run_worker(action(), exclusive=True)

    def _toggle_mcp(self, enabled: bool) -> None:
        name = self.selected_key(self.query_one("#mcp-table", DataTable))
        if not name:
            self.app.notify("Select an MCP server first.", severity="warning")
            return

        async def action() -> None:
            await self.run_action(
                f"{'Enable' if enabled else 'Disable'} MCP server",
                lambda: self.backend.mcp_toggle(name, enabled),
                refresh=True,
            )

        self.run_worker(action(), exclusive=True)

    def _remove_mcp(self) -> None:
        name = self.selected_key(self.query_one("#mcp-table", DataTable))
        if not name:
            self.app.notify("Select an MCP server first.", severity="warning")
            return

        async def remove() -> None:
            await self.run_action(
                "Remove MCP server",
                lambda: self.backend.mcp_remove(name),
                refresh=True,
            )

        self.confirm_action(
            "Remove MCP server",
            f"Remove MCP server {name} from polymind.yaml?",
            remove,
            danger=True,
            confirm_label="Remove",
        )

    def _add_mcp(self) -> None:
        async def submit(values: dict[str, object]) -> None:
            await self.run_action(
                "Add MCP server",
                lambda: self.backend.mcp_add(
                    str(values["name"]),
                    str(values.get("command", "")),
                    str(values.get("url", "")),
                    str(values.get("transport", "")),
                    str(values.get("args", "")),
                    int(values.get("timeout", 30) or 30),
                    bool(values.get("requires_approval", False)),
                    str(values.get("env", "{}")),
                    str(values.get("headers", "{}")),
                ),
                refresh=True,
            )

        self.form_action(
            "Add MCP server",
            [
                {"key": "name", "label": "Server name", "placeholder": "filesystem"},
                {"key": "command", "label": "Command (stdio)", "placeholder": "npx"},
                {
                    "key": "args",
                    "label": "Arguments (shell syntax)",
                    "placeholder": "-y @modelcontextprotocol/server-filesystem /tmp",
                },
                {"key": "url", "label": "URL (HTTP/SSE)", "value": ""},
                {
                    "key": "env",
                    "label": "Environment (JSON object)",
                    "value": "{}",
                    "placeholder": '{"TOKEN": "..."}',
                },
                {
                    "key": "headers",
                    "label": "Headers (JSON object)",
                    "value": "{}",
                    "placeholder": '{"Authorization": "Bearer ..."}',
                },
                {
                    "key": "transport",
                    "label": "Transport",
                    "type": "select",
                    "options": [
                        ("stdio", "stdio"),
                        ("http", "http"),
                        ("sse", "sse"),
                    ],
                    "value": "stdio",
                },
                {"key": "timeout", "label": "Timeout (seconds)", "value": "30"},
                {
                    "key": "requires_approval",
                    "label": "Requires approval",
                    "type": "switch",
                    "value": False,
                },
            ],
            submit,
            submit_label="Add",
        )
