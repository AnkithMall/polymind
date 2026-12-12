"""Robust tool-call parsing for local models.

Local models are inconsistent. Some emit OpenAI-style JSON, some use Qwen
XML tags, some write ReAct-style ``Action:`` lines, and some produce Python
function syntax. This module normalizes all of those into ``ToolCall``
objects so the agent loop can work with any chat model.
"""

from __future__ import annotations

import ast
import json
import re
from typing import Any

from polymind.core.skills.types import ToolCall

_FENCE_RE = re.compile(r"```(?:json|python|tool_call)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_TAG_BLOCK_RE = re.compile(r"<tool_call[^>]*>(.*?)(?:</tool_call>|$)", re.DOTALL | re.IGNORECASE)
_PIPE_TAG_RE = re.compile(
    r"<\|tool_call\|>\s*(.*?)(?:<\|/tool_call\|>|<\|tool_call_end\|>|$)",
    re.DOTALL | re.IGNORECASE,
)
_PYTHON_TAG_RE = re.compile(r"<\|python_tag\|>\s*(\{.*?\}|\[.*?\])", re.DOTALL)
_MISTRAL_TAG_RE = re.compile(r"\[TOOL_CALLS\]\s*(\[.*?\]|\{.*?\})", re.DOTALL)
_ACTION_RE = re.compile(
    r"(?:^|\n)\s*Action\s*:\s*([A-Za-z_][\w.-]*)"
    r"(?:\s*\n\s*Action\s+Input\s*:\s*(.*?))?"
    r"(?=\n\s*(?:Observation|Action)\s*:|\Z)",
    re.DOTALL | re.IGNORECASE,
)
_XML_FUNC_RE = re.compile(r"<function\s*=\s*([A-Za-z_][\w.-]*)\s*>(.*?)</function>", re.DOTALL)
_XML_PARAM_RE = re.compile(
    r"<parameter\s*=\s*([A-Za-z_][\w.-]*)\s*>\s*(.*?)\s*</parameter>", re.DOTALL
)
_XML_PARAM_OPEN_RE = re.compile(
    r"<parameter\s*=\s*([A-Za-z_][\w.-]*)\s*>\s*(.*?)(?=<parameter\s*=|</function>|$)",
    re.DOTALL,
)
_FUNC_CALL_RE = re.compile(r"([A-Za-z_][\w.-]*)\s*\(")
_NAME_KEYS = ("name", "tool", "tool_name", "function_name")
_ARGS_KEYS = ("arguments", "args", "parameters", "input", "params")


class ToolCallParser:
    """Parse common tool-call formats emitted by local LLMs."""

    def __init__(self, tool_names: list[str] | None = None):
        self.tool_names = set(tool_names or [])
        self._json_decoder = json.JSONDecoder()

    # ── Public API ─────────────────────────────────────────

    def parse(self, text: str) -> ToolCall | None:
        """Return the first valid tool call found in ``text``."""
        calls = self.parse_all(text)
        return calls[0] if calls else None

    def parse_all(self, text: str) -> list[ToolCall]:
        """Return every tool call found in ``text``."""
        if not text:
            return []

        calls: list[ToolCall] = []
        seen: set[tuple[str, str]] = set()

        def add(call: ToolCall | None) -> None:
            if call is None or not call.name:
                return
            key = (call.name, json.dumps(call.arguments, sort_keys=True, default=str))
            if key not in seen:
                seen.add(key)
                calls.append(call)

        # 1. Explicit <tool_call>...</tool_call> tags.
        for match in _TAG_BLOCK_RE.finditer(text):
            for call in self._parse_block(match.group(1), raw=match.group(0)):
                add(call)
        if calls:
            return calls

        # 2. <|tool_call|> and <|python_tag|> markers.
        for match in _PIPE_TAG_RE.finditer(text):
            for call in self._parse_block(match.group(1), raw=match.group(0)):
                add(call)
        if calls:
            return calls

        for match in _PYTHON_TAG_RE.finditer(text):
            add(self._parse_json_payload(match.group(1), raw=match.group(0)))
        if calls:
            return calls

        # 3. Mistral [TOOL_CALLS][...] format.
        for match in _MISTRAL_TAG_RE.finditer(text):
            payload = _safe_json_loads(match.group(1))
            if isinstance(payload, list):
                for item in payload:
                    add(self._parse_json_object(item, raw=match.group(0)))
            elif isinstance(payload, dict):
                add(self._parse_json_object(payload, raw=match.group(0)))
        if calls:
            return calls

        # 4. ReAct Action: / Action Input: format.
        for match in _ACTION_RE.finditer(text):
            args_raw = (match.group(2) or "").strip()
            args = _safe_json_loads(args_raw) if args_raw else {}
            if not isinstance(args, dict):
                args = {"input": args}
            add(ToolCall(name=match.group(1), arguments=args, raw=match.group(0).strip()))
        if calls:
            return calls

        # 5. Python-style call: read_file(path="x") (only known tool names).
        for match in _FUNC_CALL_RE.finditer(text):
            name = match.group(1)
            if self.tool_names and name not in self.tool_names:
                continue
            parsed = _parse_python_call(text, match.start())
            if parsed:
                add(ToolCall(name=name, arguments=parsed[1], raw=text[match.start() : parsed[0]]))

        # 6. Fenced JSON blocks.
        for match in _FENCE_RE.finditer(text):
            add(self._parse_json_payload(match.group(1), raw=match.group(0)))
            if calls:
                return calls

        # 7. Bare JSON objects with a known tool name.
        if calls:
            return calls
        for call in self._scan_bare_json(text):
            add(call)

        return calls

    # ── Block parsers ──────────────────────────────────────

    def _parse_block(self, block: str, raw: str) -> list[ToolCall]:
        block = block.strip()
        if not block:
            return []

        # XML function/parameter form.
        if "<function" in block:
            results = []
            for match in _XML_FUNC_RE.finditer(block):
                name = match.group(1)
                body = match.group(2)
                params: dict[str, Any] = {}
                for param in _XML_PARAM_RE.finditer(body):
                    params[param.group(1)] = _coerce_text_value(param.group(2).strip())
                if not params:
                    for param in _XML_PARAM_OPEN_RE.finditer(body):
                        params[param.group(1)] = _coerce_text_value(param.group(2).strip())
                results.append(ToolCall(name=name, arguments=params, raw=raw))
            return results

        # Strip code fences, then try JSON / Python call.
        match = _FENCE_RE.search(block)
        if match:
            block = match.group(1).strip()

        call = self._parse_json_payload(block, raw=raw)
        if call:
            return [call]

        parsed = _parse_python_call(block, 0)
        if parsed:
            name = _FUNC_CALL_RE.match(block)
            if name:
                return [ToolCall(name=name.group(1), arguments=parsed[1], raw=raw)]

        # A block may contain a ReAct action.
        react = list(_ACTION_RE.finditer(block))
        if react:
            match = react[0]
            args_raw = (match.group(2) or "").strip()
            args = _safe_json_loads(args_raw) if args_raw else {}
            if not isinstance(args, dict):
                args = {"input": args}
            return [ToolCall(name=match.group(1), arguments=args, raw=raw)]

        return []

    def _parse_json_payload(self, text: str, raw: str = "") -> ToolCall | None:
        text = _strip_fences(text).strip()
        payload = _safe_json_loads(text)
        if isinstance(payload, list):
            for item in payload:
                call = self._parse_json_object(item, raw=raw or text)
                if call:
                    return call
            return None
        return self._parse_json_object(payload, raw=raw or text)

    def _parse_json_object(self, payload: Any, raw: str = "") -> ToolCall | None:
        if not isinstance(payload, dict):
            return None

        name = ""
        for key in _NAME_KEYS:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                name = value.strip()
                break
        if not name:
            nested = payload.get("function")
            if isinstance(nested, dict):
                name = str(nested.get("name", "")).strip()
                if not name:
                    return None
                payload = nested

        if not name:
            return None

        args: Any = None
        for key in _ARGS_KEYS:
            if key in payload:
                args = payload[key]
                break
        if args is None:
            args = {
                key: value
                for key, value in payload.items()
                if key not in _NAME_KEYS and key != "type" and key != "function"
            }
        if isinstance(args, str):
            args = _safe_json_loads(args)
        if not isinstance(args, dict):
            args = {"input": args}
        return ToolCall(name=name, arguments=args, raw=raw)

    def _scan_bare_json(self, text: str) -> list[ToolCall]:
        results: list[ToolCall] = []
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                payload, end = self._json_decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            call = self._parse_json_object(payload, raw=text[index : index + end])
            if call:
                if not self.tool_names or call.name in self.tool_names:
                    results.append(call)
        return results


# ── Helpers ──────────────────────────────────────────────


def _strip_fences(text: str) -> str:
    match = _FENCE_RE.search(text)
    if match:
        return match.group(1)
    return text


def _safe_json_loads(text: str) -> Any:
    """Parse JSON with a few repairs commonly needed for local models."""
    if not text:
        return None
    text = _strip_fences(text).strip()
    for candidate in _repair_candidates(text):
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            pass
        try:
            return ast.literal_eval(candidate)
        except (ValueError, SyntaxError):
            continue
    return None


def _repair_candidates(text: str) -> list[str]:
    candidates = [text]
    # Remove trailing commas before } or ].
    no_trailing = re.sub(r",\s*([}\]])", r"\1", text)
    if no_trailing != text:
        candidates.append(no_trailing)
    # Python literals.
    py_literals = re.sub(r"\btrue\b", "True", no_trailing)
    py_literals = re.sub(r"\bfalse\b", "False", py_literals)
    py_literals = re.sub(r"\bnull\b", "None", py_literals)
    if py_literals != no_trailing:
        candidates.append(py_literals)
    # Quote bare object keys (last resort).
    quoted = re.sub(r"([{,]\s*)([A-Za-z_][\w.-]*)\s*:", r'\1"\2":', no_trailing)
    if quoted != no_trailing:
        candidates.append(quoted)
    return candidates


def _coerce_text_value(value: str) -> Any:
    value = value.strip()
    if value == "":
        return ""
    parsed = _safe_json_loads(value)
    if parsed is None:
        return None if value.lower() in ("null", "none") else value
    if isinstance(parsed, (dict, list, bool, int, float)):
        return parsed
    return value


def _parse_python_call(text: str, start: int) -> tuple[int, dict[str, Any]] | None:
    """Parse ``tool(key=value, ...)`` starting at ``start``.

    Returns (end_index, arguments) or None. Only literal arguments are
    accepted; this is not eval().
    """
    match = _FUNC_CALL_RE.match(text, start)
    if not match:
        return None

    # Find the matching closing parenthesis.
    depth = 0
    end = None
    in_string: str | None = None
    escaped = False
    for index in range(match.end() - 1, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == in_string:
                in_string = None
            continue
        if char in ("'", '"'):
            in_string = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end is None:
        return None

    source = text[start:end]
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        return None
    if not isinstance(tree.body, ast.Call):
        return None

    args: dict[str, Any] = {}
    try:
        for keyword in tree.body.keywords:
            if keyword.arg is None:
                continue
            args[keyword.arg] = ast.literal_eval(keyword.value)
        if tree.body.args and len(tree.body.args) == 1:
            first = ast.literal_eval(tree.body.args[0])
            if isinstance(first, dict):
                args.update(first)
    except (ValueError, SyntaxError):
        return None
    return end, args


def parse_tool_calls(text: str, tool_names: list[str] | None = None) -> list[ToolCall]:
    """Convenience wrapper around :class:`ToolCallParser`."""
    return ToolCallParser(tool_names).parse_all(text)
