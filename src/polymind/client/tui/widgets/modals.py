"""Reusable Textual modals: confirm, message, detail, form, and approval."""

from __future__ import annotations

import json
from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static, Switch


class ConfirmModal(ModalScreen[bool]):
    """A yes/no confirmation dialog."""

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        title: str,
        message: str,
        *,
        confirm_label: str = "Confirm",
        danger: bool = False,
    ) -> None:
        super().__init__()
        self.title = title
        self.message = message
        self.confirm_label = confirm_label
        self.danger = danger

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-dialog"):
            yield Static(self.title, classes="modal-title")
            yield Static(self.message, classes="modal-message")
            with Horizontal(classes="modal-buttons"):
                yield Button("Cancel", id="modal-cancel")
                yield Button(
                    self.confirm_label,
                    id="modal-confirm",
                    variant="error" if self.danger else "primary",
                )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "modal-confirm":
            self.dismiss(True)
        else:
            self.dismiss(False)

    def action_cancel(self) -> None:
        self.dismiss(False)


class MessageModal(ModalScreen[None]):
    """An informational dialog."""

    BINDINGS = [("escape", "close", "Close")]

    def __init__(self, title: str, message: str) -> None:
        super().__init__()
        self.title = title
        self.message = message

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-dialog"):
            yield Static(self.title, classes="modal-title")
            with VerticalScroll(classes="modal-scroll"):
                yield Static(self.message, classes="modal-message")
            with Horizontal(classes="modal-buttons"):
                yield Button("Close", id="modal-close", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class DetailModal(ModalScreen[None]):
    """A scrollable detail view."""

    BINDINGS = [("escape", "close", "Close")]

    def __init__(self, title: str, detail: str) -> None:
        super().__init__()
        self.title = title
        self.detail = detail

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-dialog modal-wide"):
            yield Static(self.title, classes="modal-title")
            with VerticalScroll(classes="modal-scroll"):
                yield Static(self.detail, classes="modal-message")
            with Horizontal(classes="modal-buttons"):
                yield Button("Close", id="modal-close", variant="primary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class FormModal(ModalScreen[dict[str, Any] | None]):
    """A modal form built from field definitions.

    Supported field types: text (default), select, switch.
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    def __init__(
        self,
        title: str,
        fields: list[dict[str, Any]],
        *,
        submit_label: str = "Save",
    ) -> None:
        super().__init__()
        self.title = title
        self.fields = fields
        self.submit_label = submit_label

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-dialog"):
            yield Static(self.title, classes="modal-title")
            with VerticalScroll(classes="modal-scroll form-fields"):
                for field in self.fields:
                    key = str(field["key"])
                    yield Label(str(field.get("label", key)), classes="form-label")
                    field_type = field.get("type", "text")
                    value = field.get("value", "")
                    if field_type == "select":
                        options = [
                            (str(label), str(item_value))
                            for label, item_value in field.get("options", [])
                        ]
                        yield Select(
                            options,
                            value=Select.NULL if value == "" else str(value),
                            allow_blank=bool(field.get("allow_blank", False)),
                            id=f"field-{key}",
                        )
                    elif field_type == "switch":
                        yield Switch(value=bool(value), id=f"field-{key}")
                    else:
                        yield Input(
                            value=str(value),
                            placeholder=str(field.get("placeholder", "")),
                            password=bool(field.get("password", False)),
                            id=f"field-{key}",
                        )
            with Horizontal(classes="modal-buttons"):
                yield Button("Cancel", id="modal-cancel")
                yield Button(self.submit_label, id="modal-submit", variant="primary")

    def on_mount(self) -> None:
        for field in self.fields:
            if field.get("type", "text") in ("text", "select"):
                try:
                    self.query_one(f"#field-{field['key']}").focus()
                except Exception:
                    continue
                break

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id != "modal-submit":
            self.dismiss(None)
            return

        result: dict[str, Any] = {}
        for field in self.fields:
            key = str(field["key"])
            field_type = field.get("type", "text")
            try:
                widget = self.query_one(f"#field-{key}")
            except Exception:
                result[key] = field.get("value", "")
                continue
            if field_type == "switch":
                result[key] = widget.value  # type: ignore[union-attr]
            elif field_type == "select":
                result[key] = "" if widget.is_blank() else widget.value  # type: ignore[union-attr]
            else:
                result[key] = widget.value  # type: ignore[union-attr]
        self.dismiss(result)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ApprovalModal(ModalScreen[str]):
    """Ask whether a tool call may run."""

    BINDINGS = [
        ("escape", "deny", "Deny"),
        ("n", "deny", "Deny"),
        ("y", "allow_once", "Allow once"),
        ("a", "allow_always", "Always allow"),
    ]

    def __init__(self, name: str, permission: str, args: dict[str, Any]) -> None:
        super().__init__()
        self.tool_name = name
        self.permission = permission
        self.args = args

    def compose(self) -> ComposeResult:
        details = json.dumps(self.args, indent=2, ensure_ascii=False)
        if len(details) > 1600:
            details = details[:1600] + "..."
        with Vertical(classes="modal-dialog modal-wide"):
            yield Static("Tool approval required", classes="modal-title")
            yield Static(
                f"[b]{self.tool_name}[/b] requests [b]{self.permission}[/b] permission.",
                classes="modal-message",
            )
            with VerticalScroll(classes="modal-scroll"):
                yield Static(details, classes="modal-message")
            with Horizontal(classes="modal-buttons"):
                yield Button("Deny", id="modal-deny", variant="error")
                yield Button("Allow once", id="modal-allow", variant="primary")
                yield Button("Always allow", id="modal-always", variant="warning")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "modal-allow":
                self.dismiss("once")
            case "modal-always":
                self.dismiss("always")
            case _:
                self.dismiss("deny")

    def action_allow_once(self) -> None:
        self.dismiss("once")

    def action_allow_always(self) -> None:
        self.dismiss("always")

    def action_deny(self) -> None:
        self.dismiss("deny")
