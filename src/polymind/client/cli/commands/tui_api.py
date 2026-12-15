"""Internal JSON bridge used by the Rust TUI.

The Rust frontend does not re-implement Polymind's core logic. It talks to
``CoreBackend`` through this small, local JSON protocol instead, so the Python
and Rust interfaces always expose the same behavior.
"""

from __future__ import annotations

import dataclasses
import inspect
import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import typer

app = typer.Typer(help="Internal JSON bridge for the Rust TUI.", hidden=True)

_backend: Any = None


class _StdioApprovalTransport:
    """Ask the Rust frontend for approval over the bridge's stdin/stdout."""

    def __init__(self, reader: Any, writer: Any) -> None:
        self.reader = reader
        self.writer = writer

    def __call__(self, name: str, permission: str, args: dict[str, Any]) -> bool | str:
        event = {
            "event": "approval",
            "tool": name,
            "permission": permission,
            "args": _jsonable(args),
        }
        self.writer.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
        self.writer.flush()

        line = self.reader.readline()
        if not line:
            return False
        try:
            response = json.loads(line)
        except json.JSONDecodeError:
            return False
        if not isinstance(response, dict):
            return False
        decision = response.get("approval", response.get("decision"))
        if isinstance(decision, bool):
            return decision
        if isinstance(decision, str):
            decision = decision.strip().lower()
            if decision in ("once", "always"):
                return decision
        return False


def _get_backend() -> Any:
    global _backend
    if _backend is None:
        from polymind.client.tui.backend import CoreBackend

        _backend = CoreBackend()
    return _backend


def _jsonable(value: Any) -> Any:
    """Convert backend return values into JSON-safe structures."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _jsonable(getattr(value, field.name)) for field in dataclasses.fields(value)
        }
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _invoke(method: str, args: dict[str, Any]) -> Any:
    from polymind.client.tui.backend import TuiBackend

    if not isinstance(args, dict):
        raise ValueError("Arguments must be a JSON object.")
    if method.startswith("_") or not hasattr(TuiBackend, method):
        raise ValueError(f"Unknown TUI method: {method}")

    target = getattr(_get_backend(), method, None)
    if not callable(target):
        raise ValueError(f"Unknown TUI method: {method}")

    signature = inspect.signature(target)
    try:
        signature.bind(**args)
    except TypeError as exc:
        raise ValueError(f"Invalid arguments for {method}: {exc}") from exc
    return target(**args)


def _call(method: str, args: dict[str, Any]) -> dict[str, Any]:
    captured_out = io.StringIO()
    captured_err = io.StringIO()
    try:
        with redirect_stdout(captured_out), redirect_stderr(captured_err):
            result = _invoke(method, args)
    except Exception as exc:  # noqa: BLE001 - errors are part of the protocol
        response: dict[str, Any] = {
            "ok": False,
            "error": str(exc),
            "kind": type(exc).__name__,
        }
    else:
        response = {"ok": True, "result": _jsonable(result)}

    output = captured_out.getvalue()
    error_output = captured_err.getvalue()
    if output:
        response["output"] = output
    if error_output:
        response["stderr"] = error_output
    return response


def _handle(request: dict[str, Any]) -> dict[str, Any]:
    request_id = request.get("id")

    if "batch" in request:
        batch = request["batch"]
        if not isinstance(batch, list):
            return {"id": request_id, "ok": False, "error": "batch must be a list"}
        results: list[dict[str, Any]] = []
        for item in batch:
            if not isinstance(item, dict):
                results.append({"ok": False, "error": "batch entries must be objects"})
                continue
            method = item.get("method")
            if not isinstance(method, str) or not method:
                results.append({"ok": False, "error": "batch entries need a method"})
                continue
            results.append(_call(method, item.get("args") or {}))
        return {"id": request_id, "ok": True, "results": results}

    method = request.get("method")
    if not isinstance(method, str) or not method:
        return {"id": request_id, "ok": False, "error": "method is required"}
    response = _call(method, request.get("args") or {})
    response["id"] = request_id
    return response


def _emit(response: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(response, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


@app.command("call")
def call(
    method: str = typer.Argument(help="Backend method name."),
    args: str = typer.Option("{}", "--args", help="JSON object of keyword arguments."),
) -> None:
    """Call one backend method and print a JSON envelope."""
    try:
        parsed = json.loads(args)
    except json.JSONDecodeError as exc:
        _emit({"ok": False, "error": f"Invalid JSON: {exc}"})
        raise typer.Exit(code=1) from exc
    if not isinstance(parsed, dict):
        _emit({"ok": False, "error": "Arguments must be a JSON object."})
        raise typer.Exit(code=1)

    response = _call(method, parsed)
    _emit(response)
    if not response.get("ok"):
        raise typer.Exit(code=1)


@app.command("serve")
def serve() -> None:
    """Serve newline-delimited JSON requests on stdin/stdout."""
    backend = _get_backend()
    transport = _StdioApprovalTransport(sys.stdin, sys.stdout)
    previous = getattr(backend, "approval_handler", None)
    setter = getattr(backend, "set_approval_handler", None)
    if setter is not None:
        setter(transport)

    try:
        while True:
            raw_line = sys.stdin.readline()
            if not raw_line:
                break
            line = raw_line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError as exc:
                _emit({"id": None, "ok": False, "error": f"Invalid JSON: {exc}"})
                continue
            if not isinstance(request, dict):
                _emit({"id": None, "ok": False, "error": "Request must be a JSON object."})
                continue
            if request.get("op") == "shutdown":
                break
            _emit(_handle(request))
    finally:
        if setter is not None:
            setter(previous)
