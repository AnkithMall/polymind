"""Tests for the hidden JSON bridge used by the Rust TUI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from polymind.client.cli.app import app
from polymind.client.cli.commands import tui_api
from polymind.client.tui.backend import DummyBackend, ModelItem, TuiBackend

runner = CliRunner()


@pytest.fixture
def dummy(monkeypatch: pytest.MonkeyPatch) -> DummyBackend:
    backend = DummyBackend()
    monkeypatch.setattr(tui_api, "_backend", backend)
    return backend


def envelopes(output: str) -> list[dict]:
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def test_call_returns_a_json_envelope(dummy: DummyBackend) -> None:
    result = runner.invoke(app, ["tui-api", "call", "summary"])

    assert result.exit_code == 0, result.output
    payload = envelopes(result.stdout)[0]
    assert payload["ok"] is True
    assert payload["result"]["models"] == 3
    assert payload["result"]["pipeline_ready"] is True


def test_call_serializes_dataclasses(dummy: DummyBackend) -> None:
    result = runner.invoke(app, ["tui-api", "call", "list_models"])

    payload = envelopes(result.stdout)[0]
    assert payload["ok"] is True
    assert payload["result"][0] == {
        "id": "1",
        "repo_id": "demo/llama-3",
        "filename": "llama-3-Q4_K_M.gguf",
        "size": "4.1 GiB",
        "quantization": "Q4_K_M",
        "status": "available",
        "path": "/models/llama-3.gguf",
    }


def test_call_rejects_unknown_methods(dummy: DummyBackend) -> None:
    result = runner.invoke(app, ["tui-api", "call", "not_a_method"])

    assert result.exit_code == 1
    payload = envelopes(result.stdout)[0]
    assert payload["ok"] is False
    assert "Unknown TUI method" in payload["error"]
    assert payload["kind"] == "ValueError"


def test_call_rejects_invalid_arguments(dummy: DummyBackend) -> None:
    result = runner.invoke(
        app,
        ["tui-api", "call", "search_models", "--args", '{"bogus": true}'],
    )

    assert result.exit_code == 1
    payload = envelopes(result.stdout)[0]
    assert payload["ok"] is False
    assert "Invalid arguments for search_models" in payload["error"]


def test_serve_handles_batches_and_single_calls(dummy: DummyBackend) -> None:
    requests = [
        json.dumps(
            {
                "id": 7,
                "batch": [
                    {"method": "summary", "args": {}},
                    {"method": "search_models", "args": {"query": "qwen"}},
                    {"method": "not_a_method", "args": {}},
                ],
            }
        ),
        json.dumps({"id": 8, "method": "list_models", "args": {}}),
    ]

    result = runner.invoke(app, ["tui-api", "serve"], input="\n".join(requests) + "\n")

    assert result.exit_code == 0, result.output
    first, second = envelopes(result.stdout)
    assert first["id"] == 7
    assert first["ok"] is True
    assert [item["ok"] for item in first["results"]] == [True, True, False]
    assert first["results"][0]["result"]["models"] == 3
    assert first["results"][1]["result"][0]["repo_id"] == "demo/llama-3-GGUF"
    assert "Unknown TUI method" in first["results"][2]["error"]
    assert second["id"] == 8
    assert second["ok"] is True
    assert len(second["result"]) == 3


class ApprovalBackend(TuiBackend):
    """Fake backend whose agent asks for approval through the bridge."""

    def agent_ask(self, prompt: str, options: dict | None = None) -> str | bool:
        handler = self.approval_handler
        assert handler is not None
        return handler("write_file", "fs_write", {"path": "/tmp/outside.txt"})


@pytest.mark.parametrize(
    ("decision", "expected"),
    [("once", "once"), ("always", "always"), ("not-a-decision", False)],
)
def test_serve_routes_tool_approval_requests(
    monkeypatch: pytest.MonkeyPatch,
    decision: str,
    expected: str | bool,
) -> None:
    monkeypatch.setattr(tui_api, "_backend", ApprovalBackend())
    request = json.dumps({"id": 5, "method": "agent_ask", "args": {"prompt": "write a file"}})

    result = runner.invoke(
        app,
        ["tui-api", "serve"],
        input=request + "\n" + json.dumps({"id": 5, "approval": decision}) + "\n",
    )

    assert result.exit_code == 0, result.output
    event, response = envelopes(result.stdout)
    assert event["event"] == "approval"
    assert event["tool"] == "write_file"
    assert event["permission"] == "fs_write"
    assert event["args"] == {"path": "/tmp/outside.txt"}
    assert response["id"] == 5
    assert response["ok"] is True
    assert response["result"] == expected


def test_serve_survives_invalid_json(dummy: DummyBackend) -> None:
    result = runner.invoke(
        app,
        ["tui-api", "serve"],
        input="{not json}\n" + json.dumps({"id": 2, "method": "summary"}) + "\n",
    )

    assert result.exit_code == 0
    error, ok = envelopes(result.stdout)
    assert error["id"] is None
    assert error["ok"] is False
    assert "Invalid JSON" in error["error"]
    assert ok["id"] == 2
    assert ok["ok"] is True


def test_bridge_captures_stdout_and_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class NoisyBackend(DummyBackend):
        def scan_models(self, directory: str = "", scan_all: bool = False) -> str:
            print(f"scanning {directory or 'defaults'}")
            print("a warning", file=sys.stderr)
            return "scan complete"

    monkeypatch.setattr(tui_api, "_backend", NoisyBackend())
    result = runner.invoke(app, ["tui-api", "call", "scan_models"])

    payload = envelopes(result.stdout)[0]
    assert payload["ok"] is True
    assert payload["result"] == "scan complete"
    assert "scanning defaults" in payload["output"]
    assert "a warning" in payload["stderr"]


def test_jsonable_converts_paths_and_dataclasses() -> None:
    model = ModelItem("1", "repo", "file.gguf", "1 GiB", "Q4", "available", Path("/tmp/model.gguf"))

    converted = tui_api._jsonable(model)

    assert converted["path"] == "/tmp/model.gguf"
    assert tui_api._jsonable(Path("/tmp/x")) == "/tmp/x"
    assert tui_api._jsonable({"path": Path("/tmp/y")}) == {"path": "/tmp/y"}


def test_tui_api_is_hidden_from_root_help() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "tui-api" not in result.stdout
