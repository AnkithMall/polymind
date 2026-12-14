"""Agent screen — an in-TUI chat with tools, skills, and MCP."""

from __future__ import annotations

import threading
from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, RichLog, Static, TabbedContent, TabPane

from polymind.client.tui.screens.base import Page
from polymind.client.tui.widgets.modals import ApprovalModal


class AgentScreen(Page):
    """Chat with the model through the agent loop."""

    page_id = "agent"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._options: dict[str, Any] = {
            "model_id": "",
            "tool_mode": "auto",
            "max_steps": 0,
            "read_only": False,
            "network": "inherit",
            "no_mcp": False,
            "memory": True,
            "session": "",
            "continue_session": False,
            "verbose": False,
            "working_dir": "",
        }

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Agent", classes="title")
            yield Static(
                "Tools, SKILL.md packages, and MCP are available. Sensitive tools and "
                "writes outside the working directory require approval; enable read-only "
                "mode to disable writes entirely.",
                classes="subtitle",
            )
            with TabbedContent():
                with TabPane("Chat", id="agent-tab-chat"):
                    with VerticalScroll(classes="chat-panel"):
                        yield RichLog(id="agent-log", markup=True, wrap=True)
                    with Horizontal(classes="form-row"):
                        yield Input(placeholder="Ask the agent…", id="agent-prompt")
                        yield Button("Send", id="agent-send", variant="primary")
                    with Horizontal(classes="button-row"):
                        yield Button("Options", id="agent-options")
                        yield Button("Clear", id="agent-clear", variant="warning")
                    yield Static("", id="agent-options-summary", classes="hint")
                with TabPane("Sessions", id="agent-tab-sessions"):
                    with VerticalScroll(classes="detail-panel"):
                        yield Static(
                            "Sessions are persisted when a session name is set. "
                            "Use Options to set a session ID, model, tool mode, "
                            "read-only mode, memory, or working directory.",
                            classes="body-text",
                        )
                        yield Static("", id="agent-session-summary")

    def on_mount(self) -> None:
        setter = getattr(self.backend, "set_approval_handler", None)
        if setter is not None:
            setter(self._request_approval)

    def on_unmount(self) -> None:
        setter = getattr(self.backend, "set_approval_handler", None)
        if setter is not None:
            setter(None)

    def _request_approval(self, name: str, permission: str, args: dict[str, Any]) -> bool | str:
        """Block the agent worker until the user answers an approval modal."""
        decision: dict[str, Any] = {"value": "deny"}
        answered = threading.Event()

        def show() -> None:
            def on_result(result: str | None) -> None:
                decision["value"] = result or "deny"
                answered.set()

            self.app.push_screen(ApprovalModal(name, permission, args), on_result)

        try:
            self.app.call_from_thread(show)
        except Exception:
            return False
        if not answered.wait(timeout=300):
            return False
        result = decision["value"]
        return result if result in ("once", "always") else False

    def refresh_data(self) -> None:
        self._update_summary()

    def _update_summary(self) -> None:
        network = {
            "inherit": "inherit",
            "on": "on",
            "off": "off",
            True: "on",
            False: "off",
            None: "inherit",
        }.get(self._options.get("network", "inherit"), "inherit")
        text = (
            f"Model: {self._options.get('model_id') or 'auto'} · "
            f"Tool mode: {self._options.get('tool_mode') or 'auto'} · "
            f"Max steps: {self._options.get('max_steps') or 'config'} · "
            f"Read-only: {'yes' if self._options.get('read_only') else 'no'} · "
            f"Network: {network} · "
            f"MCP: {'off' if self._options.get('no_mcp') else 'on'} · "
            f"Memory: {'on' if self._options.get('memory', True) else 'off'} · "
            f"Session: {self._options.get('session') or 'not persisted'}"
        )
        self.query_one("#agent-options-summary", Static).update(text)
        self.query_one("#agent-session-summary", Static).update(text)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "agent-send":
                self._send()
            case "agent-options":
                self._configure()
            case "agent-clear":
                self._clear()

    def _send(self) -> None:
        prompt_input = self.query_one("#agent-prompt", Input)
        prompt = prompt_input.value.strip()
        if not prompt:
            self.app.notify("Enter a prompt.", severity="warning")
            return
        log = self.query_one("#agent-log", RichLog)
        log.write(f"[bold cyan]you ›[/bold cyan] {prompt}")
        prompt_input.value = ""

        async def action() -> None:
            result = await self.run_action(
                "Agent turn",
                lambda: self.backend.agent_ask(prompt, dict(self._options)),
                log,
            )
            if result is not None:
                prompt_input.focus()

        self.run_worker(action(), exclusive=True)

    def _configure(self) -> None:
        models = [
            (f"{model.id}: {model.filename}", model.id) for model in self.backend.list_models()
        ]
        models.insert(0, ("Auto-select", ""))

        async def submit(values: dict[str, object]) -> None:
            try:
                max_steps = int(str(values.get("max_steps", "0") or "0"))
            except ValueError:
                max_steps = 0
            self._options.update(
                {
                    "model_id": str(values.get("model_id", "") or ""),
                    "tool_mode": str(values.get("tool_mode", "auto") or "auto"),
                    "max_steps": max_steps,
                    "read_only": bool(values.get("read_only", False)),
                    "network": str(values.get("network", "inherit") or "inherit"),
                    "no_mcp": bool(values.get("no_mcp", False)),
                    "memory": bool(values.get("memory", True)),
                    "session": str(values.get("session", "")).strip(),
                    "continue_session": bool(values.get("continue_session", False)),
                    "verbose": bool(values.get("verbose", False)),
                    "working_dir": str(values.get("working_dir", "")).strip(),
                }
            )
            self._update_summary()
            self.app.notify("Agent options updated.", severity="information")

        self.form_action(
            "Agent options",
            [
                {
                    "key": "model_id",
                    "label": "Model",
                    "type": "select",
                    "options": models,
                    "value": self._options.get("model_id", ""),
                    "allow_blank": True,
                },
                {
                    "key": "tool_mode",
                    "label": "Tool mode",
                    "type": "select",
                    "options": [
                        ("auto", "auto"),
                        ("native", "native"),
                        ("prompt", "prompt"),
                        ("off", "off"),
                    ],
                    "value": self._options.get("tool_mode", "auto"),
                },
                {
                    "key": "max_steps",
                    "label": "Max steps (0 = config default)",
                    "value": str(self._options.get("max_steps", 0)),
                },
                {
                    "key": "read_only",
                    "label": "Read-only tools",
                    "type": "switch",
                    "value": self._options.get("read_only", False),
                },
                {
                    "key": "network",
                    "label": "Network access",
                    "type": "select",
                    "options": [("Inherit config", "inherit"), ("On", "on"), ("Off", "off")],
                    "value": str(self._options.get("network", "inherit")),
                },
                {
                    "key": "no_mcp",
                    "label": "Disable MCP servers",
                    "type": "switch",
                    "value": self._options.get("no_mcp", False),
                },
                {
                    "key": "memory",
                    "label": "Memory and compaction",
                    "type": "switch",
                    "value": self._options.get("memory", True),
                },
                {
                    "key": "session",
                    "label": "Session name (blank = not persisted)",
                    "value": self._options.get("session", ""),
                },
                {
                    "key": "continue_session",
                    "label": "Continue latest session",
                    "type": "switch",
                    "value": self._options.get("continue_session", False),
                },
                {
                    "key": "verbose",
                    "label": "Verbose tool output",
                    "type": "switch",
                    "value": self._options.get("verbose", False),
                },
                {
                    "key": "working_dir",
                    "label": "Working directory (blank = current)",
                    "value": self._options.get("working_dir", ""),
                },
            ],
            submit,
        )

    def _clear(self) -> None:
        log = self.query_one("#agent-log", RichLog)
        log.clear()
        log.write("[dim]Conversation cleared.[/dim]")
        try:
            self.backend.agent_reset()
        except Exception as exc:
            self.app.notify(str(exc), severity="error")
