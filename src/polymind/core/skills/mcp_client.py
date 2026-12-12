"""Model Context Protocol (MCP) client.

Supports two transports:

- ``stdio``: spawn a local MCP server and speak JSON-RPC over stdin/stdout.
- ``http``: Streamable HTTP (JSON or SSE responses), plus legacy
  ``text/event-stream`` response bodies.

The client keeps a session alive for the lifetime of the process so stateful
MCP servers work correctly, and applies request timeouts so a broken server
cannot hang the agent.
"""

from __future__ import annotations

import atexit
import json
import os
import re
import subprocess
import threading
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from polymind.core.paths import artifact_dir
from polymind.core.skills.types import SkillResult

MCP_PROTOCOL_VERSION = "2024-11-05"
CLIENT_NAME = "polymind"
CLIENT_VERSION = "0.2.0"


class MCPError(RuntimeError):
    """JSON-RPC or transport error from an MCP server."""

    def __init__(self, message: str, code: int | None = None, data: Any = None):
        super().__init__(message)
        self.code = code
        self.data = data


class _Transport:
    def start(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def request(self, payload: dict, timeout: float) -> dict:  # pragma: no cover
        raise NotImplementedError

    def notify(self, payload: dict) -> None:  # pragma: no cover
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover
        raise NotImplementedError


class StdioTransport(_Transport):
    """JSON-RPC over a child process's stdin/stdout."""

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.proc: subprocess.Popen | None = None
        self._messages: deque[dict | None] = deque()
        self._condition = threading.Condition()
        self._stderr: deque[str] = deque(maxlen=100)
        self._reader: threading.Thread | None = None
        self._stderr_reader: threading.Thread | None = None
        self._closed = False
        self._write_lock = threading.Lock()

    def start(self) -> None:
        if self.proc is not None:
            return

        command = self.config.get("command", "")
        if not command:
            raise MCPError("MCP stdio server is missing 'command'")
        args = [str(arg) for arg in self.config.get("args", [])]
        env = _merged_env(self.config.get("env"))
        cwd = self.config.get("cwd") or None

        try:
            self.proc = subprocess.Popen(
                [command, *args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                env=env,
                cwd=cwd,
            )
        except Exception as exc:
            raise MCPError(f"Failed to start MCP server '{command}': {exc}") from exc

        self._reader = threading.Thread(target=self._read_stdout, daemon=True)
        self._reader.start()
        self._stderr_reader = threading.Thread(target=self._read_stderr, daemon=True)
        self._stderr_reader.start()

    def _read_stdout(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        try:
            for line in self.proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    # Servers sometimes log to stdout; keep going.
                    self._stderr.append(f"[stdout] {line[:500]}")
                    continue
                with self._condition:
                    self._messages.append(message)
                    self._condition.notify_all()
        finally:
            with self._condition:
                self._closed = True
                self._messages.append(None)
                self._condition.notify_all()

    def _read_stderr(self) -> None:
        assert self.proc is not None and self.proc.stderr is not None
        for line in self.proc.stderr:
            line = line.rstrip()
            if line:
                self._stderr.append(line)

    def send(self, payload: dict) -> None:
        self.start()
        assert self.proc is not None and self.proc.stdin is not None
        data = json.dumps(payload, separators=(",", ":"))
        with self._write_lock:
            try:
                self.proc.stdin.write(data + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise MCPError(
                    f"MCP server closed the connection: {exc}{self._stderr_tail()}"
                ) from exc

    def request(self, payload: dict, timeout: float) -> dict:
        self.send(payload)
        deadline = threading.Event()
        request_id = payload.get("id")
        end_time = _monotonic() + timeout

        while True:
            remaining = end_time - _monotonic()
            if remaining <= 0:
                raise MCPError(f"MCP request timed out after {timeout:.1f}s")

            with self._condition:
                if not self._messages:
                    self._condition.wait(remaining)
                while self._messages:
                    message = self._messages.popleft()
                    if message is None:
                        raise MCPError(f"MCP server closed the connection{self._stderr_tail()}")
                    if message.get("id") == request_id:
                        return _unwrap_response(message)
                    # Ignore notifications and unrelated responses.
            if deadline.is_set():  # pragma: no cover - defensive
                break

    def notify(self, payload: dict) -> None:
        self.send(payload)

    def close(self) -> None:
        proc = self.proc
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        self.proc = None

    def _stderr_tail(self) -> str:
        if not self._stderr:
            return ""
        tail = "\n".join(list(self._stderr)[-5:])
        return f"\n[server stderr]\n{tail}"


class HttpTransport(_Transport):
    """MCP Streamable HTTP transport using JSON or SSE responses."""

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.url = str(config.get("url") or config.get("serverUrl") or config.get("endpoint") or "")
        if not self.url:
            raise MCPError("MCP HTTP server is missing 'url'")
        self.headers = {
            str(key): _expand_env(str(value))
            for key, value in (config.get("headers") or {}).items()
        }
        self.session_id = ""
        self._lock = threading.Lock()

    def start(self) -> None:
        return

    def request(self, payload: dict, timeout: float) -> dict:
        with self._lock:
            response = self._post(payload, timeout)
        return response

    def notify(self, payload: dict) -> None:
        with self._lock:
            self._post(payload, 10.0, expect_response=False)

    def _post(
        self,
        payload: dict,
        timeout: float,
        expect_response: bool = True,
    ) -> dict:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
            **self.headers,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        request = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                session_id = response.headers.get("Mcp-Session-Id")
                if session_id:
                    self.session_id = session_id
                content_type = response.headers.get("Content-Type", "")
                raw = response.read()
        except urllib.error.HTTPError as exc:
            detail = _read_error_body(exc)
            raise MCPError(f"MCP HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise MCPError(f"MCP HTTP connection failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise MCPError(f"MCP HTTP request timed out after {timeout:.1f}s") from exc

        if not expect_response:
            return {}

        if not raw.strip():
            return {}
        if "text/event-stream" in content_type.lower() or raw.lstrip().startswith(b"data:"):
            return _parse_sse_response(raw, payload.get("id"))
        return _parse_json_response(raw, payload.get("id"))

    def close(self) -> None:
        # Streamable HTTP servers may support session deletion. Best effort.
        if not self.session_id:
            return
        try:
            request = urllib.request.Request(
                self.url,
                headers={**self.headers, "Mcp-Session-Id": self.session_id},
                method="DELETE",
            )
            urllib.request.urlopen(request, timeout=3).close()
        except Exception:
            pass


class SseTransport(_Transport):
    """Legacy MCP SSE transport (GET event stream + POST message endpoint).

    The server's first SSE event is ``endpoint`` with the URL used for client
    messages. JSON-RPC responses arrive asynchronously on the event stream.
    """

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.url = str(config.get("url") or config.get("serverUrl") or config.get("endpoint") or "")
        if not self.url:
            raise MCPError("MCP SSE server is missing 'url'")
        self.headers = {
            str(key): _expand_env(str(value))
            for key, value in (config.get("headers") or {}).items()
        }
        self.endpoint = ""
        self._response = None
        self._reader: threading.Thread | None = None
        self._responses: dict[Any, dict] = {}
        self._condition = threading.Condition()
        self._closed = False
        self._error: str = ""
        self._post_lock = threading.Lock()

    def start(self) -> None:
        if self._reader is not None:
            return

        headers = {
            "Accept": "text/event-stream",
            "Cache-Control": "no-cache",
            **self.headers,
        }
        request = urllib.request.Request(self.url, headers=headers, method="GET")
        try:
            self._response = urllib.request.urlopen(request, timeout=self._timeout())
        except urllib.error.HTTPError as exc:
            raise MCPError(f"MCP SSE HTTP {exc.code}: {_read_error_body(exc)}") from exc
        except urllib.error.URLError as exc:
            raise MCPError(f"MCP SSE connection failed: {exc.reason}") from exc

        self._reader = threading.Thread(target=self._read_events, daemon=True)
        self._reader.start()

        timeout = self._timeout()
        end = _monotonic() + timeout
        with self._condition:
            while not self.endpoint and not self._closed and not self._error:
                remaining = end - _monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(remaining)
            if self._error:
                raise MCPError(f"MCP SSE server error: {self._error}")
            if not self.endpoint:
                raise MCPError(
                    f"MCP SSE server did not send an endpoint event within {timeout:.1f}s"
                )

    def _timeout(self) -> float:
        return float(self.config.get("timeout", 30) or 30)

    def _read_events(self) -> None:
        event_name = "message"
        data_lines: list[str] = []
        try:
            assert self._response is not None
            for raw_line in self._response:
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                if line == "":
                    self._dispatch_event(event_name, data_lines)
                    event_name = "message"
                    data_lines = []
                elif line.startswith(":"):
                    continue
                elif line.startswith("event:"):
                    event_name = line[6:].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[5:].lstrip())
            self._dispatch_event(event_name, data_lines)
        except Exception as exc:  # noqa: BLE001 - propagated to waiters
            with self._condition:
                self._error = str(exc)
        finally:
            with self._condition:
                self._closed = True
                self._condition.notify_all()

    def _dispatch_event(self, event_name: str, data_lines: list[str]) -> None:
        if not data_lines:
            return
        data = "\n".join(data_lines)
        with self._condition:
            if event_name == "endpoint":
                self.endpoint = urljoin(self.url, data.strip())
                self._condition.notify_all()
                return
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                return
            items = payload if isinstance(payload, list) else [payload]
            for item in items:
                if isinstance(item, dict) and "id" in item:
                    self._responses[item["id"]] = item
            self._condition.notify_all()

    def request(self, payload: dict, timeout: float) -> dict:
        self.start()
        self._post(payload, timeout)
        end = _monotonic() + timeout
        with self._condition:
            while payload.get("id") not in self._responses:
                if self._error:
                    raise MCPError(f"MCP SSE server error: {self._error}")
                if self._closed:
                    raise MCPError("MCP SSE connection closed before a response arrived")
                remaining = end - _monotonic()
                if remaining <= 0:
                    raise MCPError(f"MCP SSE request timed out after {timeout:.1f}s")
                self._condition.wait(remaining)
            return _unwrap_response(self._responses.pop(payload["id"]))

    def notify(self, payload: dict) -> None:
        self.start()
        self._post(payload, self._timeout())

    def _post(self, payload: dict, timeout: float) -> None:
        if not self.endpoint:
            raise MCPError("MCP SSE transport has no endpoint")
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = {"Content-Type": "application/json", **self.headers}
        request = urllib.request.Request(
            self.endpoint,
            data=body,
            headers=headers,
            method="POST",
        )
        with self._post_lock:
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    response.read(1024 * 1024)
            except urllib.error.HTTPError as exc:
                raise MCPError(f"MCP SSE HTTP {exc.code}: {_read_error_body(exc)}") from exc
            except urllib.error.URLError as exc:
                raise MCPError(f"MCP SSE POST failed: {exc.reason}") from exc

    def close(self) -> None:
        response = self._response
        self._response = None
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
        with self._condition:
            self._closed = True
            self._condition.notify_all()


class MCPClient:
    """A persistent MCP session for one server."""

    def __init__(self, server_name: str, config: dict[str, Any] | None = None):
        self.server_name = server_name
        self.config = dict(config or {})
        transport_name = str(
            self.config.get("transport")
            or self.config.get("type")
            or ("http" if self.config.get("url") else "stdio")
        ).lower()
        self.transport_name = transport_name
        if transport_name in ("sse", "legacy-sse", "legacy_sse"):
            self.transport: _Transport = SseTransport(self.config)
        elif transport_name in ("http", "https", "streamable-http", "streamable_http"):
            self.transport = HttpTransport(self.config)
        else:
            self.transport = StdioTransport(self.config)
        self.timeout = float(self.config.get("timeout", 30) or 30)
        self._next_id = 1
        self._lock = threading.Lock()
        self._connected = False
        self.initialize_result: dict[str, Any] = {}

    @property
    def connected(self) -> bool:
        return self._connected

    def connect(self) -> dict[str, Any]:
        """Start the transport (if needed) and complete the MCP handshake."""
        with self._lock:
            if self._connected:
                return self.initialize_result
            self.transport.start()
            result = self._request_unlocked(
                "initialize",
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
                },
            )
            self.initialize_result = result or {}
            self.transport.notify({"jsonrpc": "2.0", "method": "notifications/initialized"})
            self._connected = True
            return self.initialize_result

    def list_tools(self) -> list[dict[str, Any]]:
        self.connect()
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            params = {"cursor": cursor} if cursor else {}
            result = self.request("tools/list", params)
            batch = result.get("tools", []) if isinstance(result, dict) else []
            tools.extend(item for item in batch if isinstance(item, dict))
            cursor = result.get("nextCursor") if isinstance(result, dict) else None
            if not cursor or cursor in seen_cursors:
                break
            seen_cursors.add(cursor)
        return tools

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> SkillResult:
        self.connect()
        result = self.request("tools/call", {"name": tool_name, "arguments": arguments})
        return _tool_result(result, self.server_name, tool_name)

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            return self._request_unlocked(method, params)

    def _request_unlocked(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        request_id = self._next_id
        self._next_id += 1
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = params
        response = self.transport.request(payload, self.timeout)
        if not isinstance(response, dict):
            raise MCPError(f"Invalid response from MCP server for {method}")
        return response

    def close(self) -> None:
        try:
            self.transport.close()
        finally:
            self._connected = False


class MCPManager:
    """Cache MCP clients so each configured server is started at most once."""

    def __init__(self, servers: dict[str, dict] | None = None):
        self.servers = load_mcp_servers() if servers is None else dict(servers)
        self._clients: dict[str, MCPClient] = {}
        self._lock = threading.Lock()
        _MANAGERS.append(self)

    def enabled_servers(self) -> dict[str, dict]:
        return {
            name: cfg
            for name, cfg in self.servers.items()
            if isinstance(cfg, dict) and cfg.get("enabled", True)
        }

    def get_client(self, server_name: str) -> MCPClient:
        if server_name not in self.servers:
            raise MCPError(f"Unknown MCP server: {server_name}")
        cfg = self.servers[server_name]
        if not cfg.get("enabled", True):
            raise MCPError(f"MCP server is disabled: {server_name}")
        with self._lock:
            client = self._clients.get(server_name)
            if client is None:
                client = MCPClient(server_name, cfg)
                self._clients[server_name] = client
            return client

    def list_tools(self, server_name: str) -> list[dict[str, Any]]:
        client = self.get_client(server_name)
        try:
            return client.list_tools()
        except MCPError:
            # Reconnect once for crashed/restarted servers.
            client.close()
            raise

    def call_tool(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> SkillResult:
        client = self.get_client(server_name)
        try:
            return client.call_tool(tool_name, arguments)
        except MCPError as exc:
            # One reconnect attempt for transport failures.
            client.close()
            try:
                return client.call_tool(tool_name, arguments)
            except MCPError:
                return SkillResult(
                    success=False,
                    error=f"MCP tool '{tool_name}' on '{server_name}' failed: {exc}",
                    metadata={"mcp_server": server_name, "tool": tool_name},
                )

    def discover_all(self) -> tuple[dict[str, list[dict]], dict[str, str]]:
        tools: dict[str, list[dict]] = {}
        errors: dict[str, str] = {}
        for name in self.enabled_servers():
            try:
                tools[name] = self.list_tools(name)
            except Exception as exc:
                errors[name] = str(exc)
        return tools, errors

    def close_all(self) -> None:
        with self._lock:
            clients = list(self._clients.values())
            self._clients = {}
        for client in clients:
            try:
                client.close()
            except Exception:
                pass


_MANAGERS: list[MCPManager] = []


def close_all_managers() -> None:
    for manager in list(_MANAGERS):
        try:
            manager.close_all()
        except Exception:
            pass
    _MANAGERS.clear()


atexit.register(close_all_managers)


# ── Config ──────────────────────────────────────────────


def mcp_config_path() -> Path:
    return artifact_dir() / "mcp_servers.yaml"


def load_mcp_servers(*, yaml_path: Path | None = None) -> dict[str, dict]:
    """Load MCP servers from project YAML and optional standard `.mcp.json`."""
    servers: dict[str, dict] = {}

    json_path = Path.cwd() / ".mcp.json"
    if json_path.exists():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
            raw = data.get("mcpServers", data.get("servers", {}))
            if isinstance(raw, dict):
                for name, cfg in raw.items():
                    if isinstance(cfg, dict):
                        servers[str(name)] = _normalize_server_config(cfg)
        except (OSError, json.JSONDecodeError):
            pass

    yaml_path = yaml_path or mcp_config_path()
    if yaml_path.exists():
        try:
            import yaml

            data = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
            raw = data.get("servers", data)
            if isinstance(raw, dict):
                for name, cfg in raw.items():
                    if isinstance(cfg, dict):
                        servers[str(name)] = _normalize_server_config(cfg)
        except Exception:
            pass

    return servers


def save_mcp_servers(servers: dict[str, dict], *, yaml_path: Path | None = None) -> None:
    import yaml

    path = yaml_path or mcp_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump({"servers": servers}, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )


def _normalize_server_config(config: dict) -> dict:
    normalized = dict(config)
    if "inputSchema" in normalized and "input_schema" not in normalized:
        normalized["input_schema"] = normalized.pop("inputSchema")
    transport = str(normalized.get("transport") or normalized.get("type") or "").lower()
    if transport in ("sse", "legacy-sse", "legacy_sse"):
        normalized["transport"] = "sse"
    elif transport in ("http", "https", "streamable-http", "streamable_http"):
        normalized["transport"] = "http"
    elif normalized.get("url") or normalized.get("serverUrl"):
        normalized["transport"] = "http"
    else:
        normalized["transport"] = "stdio"
    if "env" in normalized and isinstance(normalized["env"], dict):
        normalized["env"] = {
            str(key): _expand_env(str(value)) for key, value in normalized["env"].items()
        }
    if "headers" in normalized and isinstance(normalized["headers"], dict):
        normalized["headers"] = {
            str(key): _expand_env(str(value)) for key, value in normalized["headers"].items()
        }
    if "args" in normalized and isinstance(normalized["args"], list):
        normalized["args"] = [
            _expand_env(str(value)) if isinstance(value, str) else value
            for value in normalized["args"]
        ]
    for key in ("url", "serverUrl", "endpoint", "cwd"):
        if isinstance(normalized.get(key), str):
            normalized[key] = _expand_env(normalized[key])
    return normalized


# ── Convenience helpers (open, use, close) ──────────────


def list_mcp_tools(server_cfg: dict) -> list[dict]:
    """Connect to an MCP server and list its tools.

    Returns an empty list on any failure to keep discovery fault-tolerant.
    """
    client: MCPClient | None = None
    try:
        client = MCPClient("discovery", server_cfg)
        return client.list_tools()
    except Exception:
        return []
    finally:
        if client is not None:
            client.close()


def call_mcp_tool(server_cfg: dict, tool_name: str, arguments: dict[str, Any]) -> SkillResult:
    """Connect to an MCP server, call one tool, and close the session."""
    client: MCPClient | None = None
    try:
        client = MCPClient("tool", server_cfg)
        return client.call_tool(tool_name, arguments)
    except Exception as exc:
        return SkillResult(success=False, error=f"MCP error: {exc}")
    finally:
        if client is not None:
            client.close()


# ── Internal helpers ────────────────────────────────────


def _monotonic() -> float:
    import time

    return time.monotonic()


def _merged_env(extra: dict[str, str] | None) -> dict[str, str] | None:
    if not extra:
        return None
    env = dict(os.environ)
    env.update({str(key): _expand_env(str(value)) for key, value in extra.items()})
    return env


_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def _expand_env(value: str) -> str:
    def replace(match: re.Match) -> str:
        name = match.group(1)
        fallback = match.group(2)
        return os.environ.get(name, fallback or "")

    return _ENV_RE.sub(replace, value)


def _unwrap_response(message: dict) -> dict:
    if "error" in message:
        error = message.get("error") or {}
        raise MCPError(
            str(error.get("message", "Unknown MCP error")),
            code=error.get("code"),
            data=error.get("data"),
        )
    result = message.get("result", {})
    return result if isinstance(result, dict) else {"value": result}


def _parse_json_response(raw: bytes, request_id: Any) -> dict:
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise MCPError(f"Invalid JSON from MCP HTTP server: {exc}") from exc

    items = payload if isinstance(payload, list) else [payload]
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("id") == request_id or "result" in item or "error" in item:
            return _unwrap_response(item)
    raise MCPError("MCP HTTP response did not contain the matching request id")


def _parse_sse_response(raw: bytes, request_id: Any) -> dict:
    text = raw.decode("utf-8", errors="replace")
    data_lines: list[str] = []
    events: list[str] = []
    for line in text.splitlines():
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
        elif line.strip() == "" and data_lines:
            events.append("\n".join(data_lines))
            data_lines = []
    if data_lines:
        events.append("\n".join(data_lines))

    for event in events:
        try:
            payload = json.loads(event)
        except json.JSONDecodeError:
            continue
        items = payload if isinstance(payload, list) else [payload]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("id") == request_id or "result" in item or "error" in item:
                return _unwrap_response(item)
    raise MCPError("MCP SSE response did not contain the matching request id")


def _read_error_body(error: urllib.error.HTTPError) -> str:
    try:
        body = error.read().decode("utf-8", errors="replace")
    except Exception:
        return error.reason or "unknown error"
    try:
        payload = json.loads(body)
        if isinstance(payload, dict) and "error" in payload:
            return str(payload["error"])
    except json.JSONDecodeError:
        pass
    return body[:1000] or (error.reason or "unknown error")


def _tool_result(result: dict, server_name: str, tool_name: str) -> SkillResult:
    is_error = bool(result.get("isError", False))
    content = result.get("content")
    texts: list[str] = []

    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type", "")
            if item_type == "text":
                texts.append(str(item.get("text", "")))
            elif item_type == "resource":
                resource = item.get("resource") or {}
                if isinstance(resource, dict):
                    if "text" in resource:
                        texts.append(str(resource["text"]))
                    else:
                        texts.append(json.dumps(resource, ensure_ascii=False))
            elif item_type == "image":
                texts.append("[image content returned by MCP server]")
            else:
                texts.append(json.dumps(item, ensure_ascii=False))
    elif isinstance(content, str):
        texts.append(content)

    if not texts and "structuredContent" in result:
        texts.append(json.dumps(result["structuredContent"], ensure_ascii=False))
    if not texts:
        texts.append(json.dumps(result, ensure_ascii=False))

    output = "\n".join(texts)
    return SkillResult(
        success=not is_error,
        output="" if is_error else output,
        error=output if is_error else "",
        metadata={"mcp_server": server_name, "tool": tool_name},
    )
