"""Approval behavior shared by the CLI and both TUI frontends."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from polymind.client.cli.agent_runtime import AgentOptions, AgentRuntime, ApprovalManager
from polymind.client.tui.backend import CoreBackend, _write_paths_inside
from polymind.core.skills.agent import AgentConfig, AgentLoop
from polymind.core.skills.sandbox import SandboxConfig
from polymind.core.skills.types import Permission, SkillManifest


def test_approval_manager_delegates_to_tui_callback() -> None:
    calls: list[tuple[str, str, dict]] = []

    def callback(name: str, permission: str, args: dict) -> str:
        calls.append((name, permission, args))
        return "always"

    manager = ApprovalManager(callback=callback)

    assert manager("write_file", "fs_write", {"path": "/tmp/outside.txt"}) is True
    assert calls == [("write_file", "fs_write", {"path": "/tmp/outside.txt"})]
    # "always" is remembered for the rest of the session.
    assert manager("write_file", "fs_write", {"path": "/tmp/again.txt"}) is True
    assert len(calls) == 1


def test_approval_manager_honors_denials_and_quiet_mode() -> None:
    denied = ApprovalManager(callback=lambda *_: False)
    assert denied("shell", "shell", {"command": "ls"}) is False

    quiet = ApprovalManager(quiet=True)
    assert quiet("shell", "shell", {"command": "ls"}) is False


def test_agent_options_install_the_tui_callback() -> None:
    runtime = AgentRuntime(AgentOptions(approval_callback=lambda *_: "once"))
    assert runtime.approvals.callback is not None
    assert runtime.approvals("read_file", "fs_read", {}) is True


def test_write_paths_inside_only_allows_workspace_targets(tmp_path: Path) -> None:
    root = str(tmp_path)

    assert _write_paths_inside(root, {"path": "notes.txt"}) is True
    assert _write_paths_inside(root, {"path": str(tmp_path / "nested" / "a.txt")}) is True
    assert _write_paths_inside(root, {"path": "../outside.txt"}) is False
    assert _write_paths_inside(root, {"path": "/tmp/elsewhere.txt"}) is False
    assert _write_paths_inside(root, {}) is False


def _approval_agent(manager: ApprovalManager) -> AgentLoop:
    return AgentLoop(
        MagicMock(),
        MagicMock(),
        SandboxConfig(require_approval_for=["fs_write", "shell"]),
        AgentConfig(approval_callback=manager),
    )


def test_agent_loop_asks_again_after_a_one_off_approval() -> None:
    prompts: list[str] = []

    def callback(name: str, permission: str, args: dict) -> str:
        prompts.append(str(args["path"]))
        return "once" if len(prompts) == 1 else "deny"

    agent = _approval_agent(ApprovalManager(callback=callback))
    manifest = SkillManifest(
        name="write_file",
        description="Write a file.",
        permissions=[Permission.FS_WRITE],
    )

    assert agent._check_permissions("write_file", manifest, {"path": "inside.txt"}) is None
    denied = agent._check_permissions("write_file", manifest, {"path": "outside.txt"})

    assert denied is not None
    assert "denied" in denied.error
    assert prompts == ["inside.txt", "outside.txt"]


def test_agent_loop_remembers_an_always_approval() -> None:
    prompts: list[str] = []
    manager = ApprovalManager(
        callback=lambda name, permission, args: prompts.append(name) or "always"
    )
    agent = _approval_agent(manager)
    manifest = SkillManifest(
        name="write_file",
        description="Write a file.",
        permissions=[Permission.FS_WRITE],
    )

    assert agent._check_permissions("write_file", manifest, {"path": "a.txt"}) is None
    assert agent._check_permissions("write_file", manifest, {"path": "b.txt"}) is None
    assert prompts == ["write_file"]


def test_core_backend_approves_workspace_writes_and_prompts_outside(tmp_path: Path) -> None:
    backend = CoreBackend()
    requested: list[tuple[str, str, dict]] = []

    def handler(name: str, permission: str, args: dict) -> str:
        requested.append((name, permission, args))
        return "once"

    backend.set_approval_handler(handler)
    decide = backend._agent_approval_callback(str(tmp_path))

    assert decide("write_file", "fs_write", {"path": "inside.txt"}) is True
    assert requested == []

    assert decide("write_file", "fs_write", {"path": "/tmp/outside.txt"}) == "once"
    assert requested == [("write_file", "fs_write", {"path": "/tmp/outside.txt"})]

    assert decide("shell", "shell", {"command": "git status"}) == "once"
    assert len(requested) == 2

    backend.set_approval_handler(None)
    assert decide("shell", "shell", {"command": "ls"}) is False
