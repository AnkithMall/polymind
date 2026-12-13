"""Core types for the skills system."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class Permission(StrEnum):
    """Skill permission levels — granular access control."""

    FS_READ = "fs_read"  # Read files and directories
    FS_WRITE = "fs_write"  # Create, modify, delete files
    SHELL = "shell"  # Execute shell commands
    NETWORK = "network"  # HTTP requests, API calls
    PYTHON = "python"  # Execute Python code
    APPROVAL = "approval"  # Requires user approval before execution


class SkillSource(StrEnum):
    """Where a skill comes from."""

    BUILTIN = "builtin"  # Ships with polymind
    USER = "user"  # Installed by user to .polymind/skills/
    MCP = "mcp"  # Discovered from an MCP server
    PLUGIN = "plugin"  # Installed via plugin system


class SkillStatus(StrEnum):
    """Whether a skill is enabled or disabled."""

    ENABLED = "enabled"
    DISABLED = "disabled"
    ERROR = "error"  # Failed to load


class SandboxPolicy(StrEnum):
    """Sandbox enforcement policies."""

    DISABLED = "disabled"  # No sandboxing (trusted skills only)
    BASIC = "basic"  # Timeouts + output limits
    STRICT = "strict"  # chroot + timeouts + network block
    CUSTOM = "custom"  # User-defined rules


class StepStatus(StrEnum):
    """Status of an agent step."""

    THINKING = "thinking"
    CALLING = "calling"
    COMPLETE = "complete"
    ERROR = "error"
    APPROVED = "approved"
    DENIED = "denied"


class ToolMode(StrEnum):
    """How the agent asks the model to call tools."""

    AUTO = "auto"  # Try native function calling, fall back to text protocol
    NATIVE = "native"  # Only native OpenAI-style function calling
    PROMPT = "prompt"  # Only text-based tool calls (works with any model)
    OFF = "off"  # Disable tools entirely


@dataclass
class SkillParam:
    """A single parameter for a skill."""

    name: str
    type: str  # "string", "integer", "number", "boolean", "array", "object"
    description: str = ""
    required: bool = True
    default: Any = None
    enum: list[str] = field(default_factory=list)

    def to_schema(self) -> dict:
        """Convert to JSON Schema property."""
        schema: dict[str, Any] = {"type": self.type, "description": self.description}
        if self.enum:
            schema["enum"] = self.enum
        if self.default is not None:
            schema["default"] = self.default
        return schema

    def validate(self, value: Any) -> Any:
        """Validate and coerce a parameter value."""
        if value is None:
            if self.required and self.default is None:
                raise ValueError(f"Parameter '{self.name}' is required")
            return self.default

        if self.enum and value not in self.enum:
            raise ValueError(f"Parameter '{self.name}' must be one of: {self.enum}")

        if self.type == "boolean":
            return self._coerce_bool(value)

        if self.type == "integer":
            try:
                return int(value)
            except (ValueError, TypeError):
                raise ValueError(
                    f"Parameter '{self.name}' expected integer, got {type(value).__name__}"
                )

        if self.type == "number":
            try:
                return float(value)
            except (ValueError, TypeError):
                raise ValueError(
                    f"Parameter '{self.name}' expected number, got {type(value).__name__}"
                )

        if self.type in ("array", "object"):
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except json.JSONDecodeError:
                    raise ValueError(f"Parameter '{self.name}' expected valid JSON")
            expected = list if self.type == "array" else dict
            if not isinstance(value, expected):
                raise ValueError(
                    f"Parameter '{self.name}' expected {self.type}, got {type(value).__name__}"
                )
            return value

        try:
            return str(value)
        except (ValueError, TypeError):
            raise ValueError(f"Parameter '{self.name}' expected string, got {type(value).__name__}")

    def _coerce_bool(self, value: Any) -> bool:
        """Coerce common LLM boolean spellings."""
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in ("true", "1", "yes", "y", "on"):
                return True
            if normalized in ("false", "0", "no", "n", "off", ""):
                return False
        raise ValueError(f"Parameter '{self.name}' expected boolean, got {value!r}")


@dataclass
class SkillManifest:
    """Metadata for a skill — discovered from YAML manifests or code."""

    name: str
    description: str
    version: str = "1.0.0"
    author: str = "polymind"
    permissions: list[Permission] = field(default_factory=list)
    params: list[SkillParam] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    timeout_seconds: int = 30
    requires_approval: bool = False
    sandbox_policy: SandboxPolicy = SandboxPolicy.BASIC
    source: SkillSource = SkillSource.BUILTIN
    status: SkillStatus = SkillStatus.ENABLED
    source_detail: str = ""  # e.g. MCP server name, file path
    raw_schema: dict[str, Any] | None = None  # Full JSON schema (e.g. from MCP)

    def to_tool_description(self, compact: bool = False) -> str:
        """Format as a tool description for the LLM system prompt."""
        description = self.description
        if compact and len(description) > 220:
            description = description[:217].rstrip() + "..."

        lines = [f"## {self.name}", description, "", "Parameters:"]
        if self.raw_schema:
            schema = json.dumps(self.raw_schema, separators=(",", ":"), ensure_ascii=False)
            if len(schema) > 1200:
                schema = schema[:1197] + "..."
            lines.append(f"  JSON schema: {schema}")
        else:
            for p in self.params:
                req = "(required)" if p.required else f"(optional, default={p.default})"
                lines.append(f"  - {p.name} ({p.type}) {req}: {p.description}")
                if p.enum:
                    lines.append(f"    Allowed values: {', '.join(p.enum)}")

        if self.examples and not compact:
            lines.append("")
            lines.append("Examples:")
            for ex in self.examples:
                lines.append(f"  {ex}")
        return "\n".join(lines)

    def to_openai_tool(self) -> dict:
        """Convert to OpenAI function-calling schema format."""
        parameters = self.raw_schema
        if not parameters:
            properties = {}
            required = []
            for p in self.params:
                properties[p.name] = p.to_schema()
                if p.required:
                    required.append(p.name)
            parameters = {
                "type": "object",
                "properties": properties,
                "required": required,
            }

        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": parameters,
            },
        }


@dataclass
class AgentSkill:
    """A Claude-style skill loaded from a SKILL.md file.

    Agent skills are knowledge/instruction packages. They are not executed
    like tools; the agent loads their body on demand with the ``skill`` tool.
    """

    name: str
    description: str
    directory: str
    path: str
    source: str = "project"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "directory": self.directory,
            "path": self.path,
            "source": self.source,
            "metadata": self.metadata,
        }


@dataclass
class DiscoveryIssue:
    """A non-fatal error encountered while loading skills or MCP servers."""

    source: str
    name: str
    error: str

    def to_dict(self) -> dict[str, str]:
        return {"source": self.source, "name": self.name, "error": self.error}


@dataclass
class ToolCall:
    """A normalized tool invocation from either native or text mode."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    call_id: str = ""
    raw: str = ""


@dataclass
class SkillResult:
    """Result of a skill execution."""

    success: bool
    output: str = ""
    error: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    truncated: bool = False

    def to_text(self) -> str:
        """Format as text for feeding back to the LLM."""
        if self.success:
            prefix = "[Tool result:"
            if self.truncated:
                prefix += " (truncated)"
            output = self.output if self.output else "(no output)"
            return f"{prefix} {output}]"
        return f"[Tool error: {self.error or 'unknown error'}]"


@dataclass
class SkillContext:
    """Runtime context passed to a skill during execution."""

    working_dir: str = "."
    env: dict[str, str] = field(default_factory=dict)
    timeout_seconds: int = 30
    max_output_bytes: int = 1024 * 100  # 100KB
    user_approved: bool = False
    skill_name: str = ""
    call_args: dict[str, Any] = field(default_factory=dict)

    # Sandbox information — enforced by built-in skills.
    allowed_dirs: list[str] = field(default_factory=list)
    network_allowed: bool = True
    read_only: bool = False
    blocked_commands: list[str] = field(default_factory=list)

    def resolve_path(self, path: str, writing: bool = False) -> Path:
        """Resolve a path and enforce read-only + allowed-directory rules."""
        if writing and self.read_only:
            raise PermissionError("Filesystem writes are disabled (read-only mode)")

        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = Path(self.working_dir).expanduser() / candidate
        candidate = candidate.resolve()

        if self.allowed_dirs:
            allowed = [Path(d).expanduser().resolve() for d in self.allowed_dirs]
            if not any(candidate == root or candidate.is_relative_to(root) for root in allowed):
                raise PermissionError(
                    f"Path '{candidate}' is outside the allowed directories: "
                    + ", ".join(str(root) for root in allowed)
                )
        return candidate

    def check_network(self) -> None:
        """Raise if network access is not allowed."""
        if not self.network_allowed:
            raise PermissionError("Network access is disabled by the sandbox policy")

    def check_command(self, command: str) -> None:
        """Raise if a shell command matches the blocked-command list."""
        normalized = command.strip().lower()
        for blocked in self.blocked_commands:
            if normalized.startswith(blocked.lower()):
                raise PermissionError(f"Command is blocked by the sandbox policy: {blocked}")


@dataclass
class AgentStep:
    """A single step in the agent's reasoning loop."""

    step_number: int
    thought: str = ""
    tool_name: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)
    tool_result: SkillResult | None = None
    status: StepStatus = StepStatus.THINKING
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[SkillResult] = field(default_factory=list)

    def to_dict(self) -> dict:
        d: dict[str, Any] = {
            "step": self.step_number,
            "status": self.status.value,
        }
        if self.thought:
            d["thought"] = self.thought
        if self.tool_name:
            d["tool"] = self.tool_name
            d["args"] = self.tool_args
        if len(self.tool_calls) > 1:
            d["calls"] = self.tool_calls
        if self.tool_result:
            d["result"] = {
                "success": self.tool_result.success,
                "output": self.tool_result.output[:500],
                "error": self.tool_result.error[:500],
            }
        if len(self.tool_results) > 1:
            d["results"] = [
                {
                    "success": result.success,
                    "output": result.output[:500],
                    "error": result.error[:500],
                }
                for result in self.tool_results
            ]
        return d


@dataclass
class AgentEvent:
    """Progress event emitted by the agent loop."""

    type: str
    step: int = 0
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "step": self.step, "data": self.data}


@dataclass
class AgentResult:
    """Final result from the agent loop."""

    response: str
    steps: list[AgentStep] = field(default_factory=list)
    total_steps: int = 0
    tools_used: list[str] = field(default_factory=list)
    success: bool = True
    error: str = ""
    duration_s: float = 0.0
    messages: list[dict[str, Any]] = field(default_factory=list, repr=False)

    def to_dict(self) -> dict:
        return {
            "response": self.response,
            "total_steps": self.total_steps,
            "tools_used": self.tools_used,
            "success": self.success,
            "error": self.error,
            "duration_s": round(self.duration_s, 2),
            "steps": [s.to_dict() for s in self.steps],
        }


def env_bool(name: str, default: bool = False) -> bool:
    """Read a boolean env var (small helper used by CLI/config code)."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")
