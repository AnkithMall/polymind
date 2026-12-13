"""MCP transport tests against real local servers (stdio, HTTP, SSE)."""

from __future__ import annotations

import json
import queue
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from polymind.core.skills.mcp_client import (
    MCPClient,
    MCPManager,
    _normalize_server_config,
    _parse_sse_response,
)

STDIO_SERVER = r"""
import json
import os
import sys


def send(payload):
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


while True:
    line = sys.stdin.readline()
    if not line:
        break
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        continue

    method = message.get("method")
    request_id = message.get("id")
    if request_id is None:
        continue

    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "fake", "version": "1.0"},
        }
    elif method == "tools/list":
        if not message.get("params", {}).get("cursor"):
            result = {
                "tools": [
                    {
                        "name": "echo",
                        "description": "Echo text",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                            "required": ["text"],
                        },
                    }
                ],
                "nextCursor": "page2",
            }
        else:
            result = {
                "tools": [
                    {
                        "name": "pid",
                        "description": "Return the server pid",
                        "inputSchema": {"type": "object", "properties": {}},
                    }
                ]
            }
    elif method == "tools/call":
        name = message.get("params", {}).get("name")
        arguments = message.get("params", {}).get("arguments", {})
        if name == "echo":
            result = {"content": [{"type": "text", "text": arguments.get("text", "")}]}
        elif name == "pid":
            result = {"content": [{"type": "text", "text": str(os.getpid())}]}
        else:
            result = {"isError": True, "content": [{"type": "text", "text": "boom"}]}
    else:
        send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": "no"}})
        continue

    send({"jsonrpc": "2.0", "id": request_id, "result": result})
"""


def _stdio_config(script: Path, timeout: float = 10) -> dict:
    return {
        "command": sys.executable,
        "args": ["-u", str(script)],
        "transport": "stdio",
        "timeout": timeout,
    }


class TestStdioTransport:
    def test_persistent_session_pagination_and_calls(self, tmp_path):
        script = tmp_path / "server.py"
        script.write_text(STDIO_SERVER)

        client = MCPClient("fake", _stdio_config(script))
        try:
            tools = client.list_tools()
            assert [tool["name"] for tool in tools] == ["echo", "pid"]

            echoed = client.call_tool("echo", {"text": "hello mcp"})
            assert echoed.success
            assert "hello mcp" in echoed.output

            pid_one = client.call_tool("pid", {})
            pid_two = client.call_tool("pid", {})
            assert pid_one.output == pid_two.output  # same process, not respawned

            failed = client.call_tool("fail", {})
            assert not failed.success
            assert "boom" in failed.error
        finally:
            client.close()

    def test_manager_reuses_client(self, tmp_path):
        script = tmp_path / "server.py"
        script.write_text(STDIO_SERVER)
        manager = MCPManager({"fake": _stdio_config(script)})
        try:
            first = manager.get_client("fake")
            second = manager.get_client("fake")
            assert first is second
            assert manager.call_tool("fake", "echo", {"text": "x"}).success
        finally:
            manager.close_all()

    def test_bad_command_is_an_error(self):
        client = MCPClient("bad", {"command": "no-such-command-xyz", "timeout": 2})
        try:
            client.list_tools()
        except Exception as exc:  # MCPError
            assert "no-such-command" in str(exc).lower() or "failed" in str(exc).lower()
        else:  # pragma: no cover
            raise AssertionError("expected connection failure")
        finally:
            client.close()


class _JsonHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        message = json.loads(self.rfile.read(length) or b"{}")
        request_id = message.get("id")
        method = message.get("method")

        if method == "initialize":
            result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}}
        elif method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "echo",
                        "description": "Echo",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                        },
                    }
                ]
            }
        elif method == "tools/call":
            text = message.get("params", {}).get("arguments", {}).get("text", "")
            result = {"content": [{"type": "text", "text": text}]}
        else:
            result = {}

        if request_id is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        body = json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _SseHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(b"event: endpoint\ndata: /message\n\n")
        self.wfile.flush()

        while True:
            try:
                payload = self.server.events.get(timeout=30)
            except queue.Empty:
                return
            if payload is None:
                return
            data = json.dumps(payload).encode()
            self.wfile.write(b"event: message\ndata: " + data + b"\n\n")
            self.wfile.flush()

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        message = json.loads(self.rfile.read(length) or b"{}")
        request_id = message.get("id")
        method = message.get("method")

        if request_id is not None:
            if method == "initialize":
                result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}}
            elif method == "tools/list":
                result = {
                    "tools": [
                        {
                            "name": "echo",
                            "description": "Echo",
                            "inputSchema": {"type": "object", "properties": {}},
                        }
                    ]
                }
            elif method == "tools/call":
                text = message.get("params", {}).get("arguments", {}).get("text", "")
                result = {"content": [{"type": "text", "text": text}]}
            else:
                result = {}
            self.server.events.put({"jsonrpc": "2.0", "id": request_id, "result": result})

        self.send_response(202)
        self.send_header("Content-Length", "0")
        self.end_headers()


class _LocalServer:
    def __init__(self, handler):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        self.server.events = queue.Queue()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class TestHttpTransport:
    def test_json_http_transport(self):
        local = _LocalServer(_JsonHandler)
        try:
            client = MCPClient(
                "http",
                {"url": local.url + "/mcp", "transport": "http", "timeout": 5},
            )
            try:
                tools = client.list_tools()
                assert tools[0]["name"] == "echo"
                result = client.call_tool("echo", {"text": "over http"})
                assert result.success
                assert "over http" in result.output
            finally:
                client.close()
        finally:
            local.close()

    def test_legacy_sse_transport(self):
        local = _LocalServer(_SseHandler)
        try:
            client = MCPClient(
                "sse",
                {"url": local.url + "/sse", "transport": "sse", "timeout": 5},
            )
            try:
                tools = client.list_tools()
                assert tools[0]["name"] == "echo"
                result = client.call_tool("echo", {"text": "over sse"})
                assert result.success
                assert "over sse" in result.output
            finally:
                client.close()
        finally:
            local.close()

    def test_sse_response_parser(self):
        raw = (
            b'event: message\ndata: {"jsonrpc":"2.0","id":7,"result":{"tools":[{"name":"x"}]}}\n\n'
        )
        assert _parse_sse_response(raw, 7)["tools"][0]["name"] == "x"


class TestConfig:
    def test_normalize_stdio(self):
        config = _normalize_server_config({"command": "npx", "args": []})
        assert config["transport"] == "stdio"

    def test_normalize_http_and_sse(self):
        assert _normalize_server_config({"url": "https://x"})["transport"] == "http"
        assert (
            _normalize_server_config({"url": "https://x", "transport": "sse"})["transport"] == "sse"
        )

    def test_env_expansion(self, monkeypatch):
        monkeypatch.setenv("MCP_TOKEN", "secret")
        config = _normalize_server_config(
            {"url": "https://x", "headers": {"Authorization": "Bearer ${MCP_TOKEN}"}}
        )
        assert config["headers"]["Authorization"] == "Bearer secret"
