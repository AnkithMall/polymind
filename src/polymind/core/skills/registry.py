"""Skill registry — discovers, loads, and manages skills.

Skills are discovered from:
1. Built-in tool skills (polymind.core.skills.builtin.*)
2. User tool skills (.polymind/skills/<name>.py or <name>/)
3. Agent instruction skills (.agents/skills/<name>/SKILL.md, .polymind/skills/)
4. MCP servers (stdio or HTTP)
5. Plugin skills (reserved)

Each tool skill has a manifest (YAML or code-based) that defines its name,
description, parameters, and permissions. Agent skills are progressive-
disclosure Markdown packages loaded through the built-in ``skill`` tool.
"""

from __future__ import annotations

import importlib
import importlib.util
import re
from pathlib import Path

import yaml

from polymind.core.paths import artifact_dir
from polymind.core.skills.base import Skill
from polymind.core.skills.builtin.skill import SkillLoaderSkill
from polymind.core.skills.mcp_client import (
    MCPManager,
    call_mcp_tool,
    list_mcp_tools,
    load_mcp_servers,
    save_mcp_servers,
)
from polymind.core.skills.skills_md import AgentSkillCatalog
from polymind.core.skills.types import (
    AgentSkill,
    DiscoveryIssue,
    Permission,
    SkillManifest,
    SkillParam,
    SkillSource,
    SkillStatus,
)


def _skills_config_path() -> Path:
    """Path to skills configuration (enable/disable state)."""
    return artifact_dir() / "skills.yaml"


def _load_skills_config() -> dict:
    """Load skills config (which skills are enabled/disabled)."""
    path = _skills_config_path()
    if path.exists():
        try:
            with path.open() as f:
                data = yaml.safe_load(f) or {}
            return data.get("skills", {})
        except Exception:
            return {}
    return {}


def _save_skills_config(skills_state: dict[str, dict]) -> None:
    """Save skills config (enable/disable state)."""
    path = _skills_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        yaml.dump({"skills": skills_state}, f, default_flow_style=False)


class SkillRegistry:
    """Central registry for all available skills."""

    def __init__(self, include_mcp: bool = True) -> None:
        self.include_mcp = include_mcp
        self._skills: dict[str, Skill] = {}
        self._manifests: dict[str, SkillManifest] = {}
        self._sources: dict[str, SkillSource] = {}
        self._disabled: set[str] = set()
        self._discovered = False
        self._issues: list[DiscoveryIssue] = []
        self._agent_catalog = AgentSkillCatalog()
        self._mcp_servers: dict[str, dict] = {}
        self._mcp_manager: MCPManager | None = None

        # Load persisted enable/disable state
        config = _load_skills_config()
        for name, info in config.items():
            if isinstance(info, dict) and info.get("status") == "disabled":
                self._disabled.add(name)

        self._maybe_create_mcp_manager()

    # ── Properties ──────────────────────────────────────────

    @property
    def skills(self) -> dict[str, Skill]:
        return dict(self._skills)

    @property
    def manifests(self) -> dict[str, SkillManifest]:
        return dict(self._manifests)

    @property
    def agent_skill_catalog(self) -> AgentSkillCatalog:
        return self._agent_catalog

    @property
    def discovery_issues(self) -> list[DiscoveryIssue]:
        self.discover()
        return list(self._issues)

    # ── Discovery ───────────────────────────────────────────

    def _maybe_create_mcp_manager(self) -> None:
        if not self.include_mcp:
            self._mcp_manager = None
            return
        try:
            servers = _load_mcp_config()
            self._mcp_servers = servers
            self._mcp_manager = MCPManager(servers) if servers else MCPManager(servers={})
        except Exception as exc:
            self._issues.append(DiscoveryIssue("mcp", "manager", str(exc)))
            self._mcp_manager = None

    def discover(self) -> None:
        """Discover all available skills (agent + built-in + user + MCP)."""
        if self._discovered:
            return

        self._issues = []
        self._discover_agent_skills()
        self._discover_builtin()
        self._discover_user_skills()
        self._discover_mcp_skills()
        self._discovered = True

    def refresh(self) -> None:
        """Forget discovered state so the next access re-discovers everything."""
        if self._mcp_manager is not None:
            try:
                self._mcp_manager.close_all()
            except Exception:
                pass
        self._skills.clear()
        self._manifests.clear()
        self._sources.clear()
        self._issues = []
        self._agent_catalog = AgentSkillCatalog()
        self._discovered = False
        self._maybe_create_mcp_manager()

    def _discover_agent_skills(self) -> None:
        try:
            self._agent_catalog.discover(force=True)
            self._issues.extend(self._agent_catalog.issues)
        except Exception as exc:
            self._issues.append(DiscoveryIssue("agent", "catalog", str(exc)))

    def _discover_builtin(self) -> None:
        """Load all built-in tool skills."""
        from polymind.core.skills.builtin import BUILTIN_SKILLS

        for skill_cls in BUILTIN_SKILLS:
            skill = skill_cls()
            manifest = skill.manifest()
            manifest.source = SkillSource.BUILTIN
            manifest.status = (
                SkillStatus.DISABLED if manifest.name in self._disabled else SkillStatus.ENABLED
            )
            self._skills[manifest.name] = skill
            self._manifests[manifest.name] = manifest
            self._sources[manifest.name] = SkillSource.BUILTIN

        # The skill loader is registry-aware; register it after the catalog.
        loader = SkillLoaderSkill(self._agent_catalog)
        manifest = loader.manifest()
        manifest.source = SkillSource.BUILTIN
        manifest.status = (
            SkillStatus.DISABLED if manifest.name in self._disabled else SkillStatus.ENABLED
        )
        self._skills[manifest.name] = loader
        self._manifests[manifest.name] = manifest
        self._sources[manifest.name] = SkillSource.BUILTIN

    def _discover_user_skills(self) -> None:
        """Discover user tool skills from .polymind/skills/."""
        skills_dir = artifact_dir() / "skills"
        if not skills_dir.exists():
            return

        try:
            items = list(skills_dir.iterdir())
        except OSError as exc:
            self._issues.append(DiscoveryIssue("user", str(skills_dir), str(exc)))
            return

        yaml_files = [item for item in items if item.is_file() and item.suffix in (".yaml", ".yml")]
        handler_paths = self._yaml_handler_paths(yaml_files)

        for item in items:
            if item.is_file() and item.suffix == ".py" and not item.name.startswith("_"):
                # Handlers referenced by YAML manifests are not standalone skills.
                if item.resolve() in handler_paths:
                    continue
                self._load_skill_module(item)
            elif item.is_dir() and (item / "__init__.py").exists():
                self._load_skill_package(item)
            elif item in yaml_files:
                self._load_skill_yaml(item)

    @staticmethod
    def _yaml_handler_paths(yaml_files: list[Path]) -> set[Path]:
        """Resolve handler paths declared by YAML manifests."""
        handlers: set[Path] = set()
        for yaml_file in yaml_files:
            try:
                with yaml_file.open() as f:
                    data = yaml.safe_load(f) or {}
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            handler = data.get("handler")
            if not handler:
                continue
            resolved = Path(str(handler))
            if not resolved.is_absolute():
                resolved = yaml_file.parent / resolved
            handlers.add(resolved.resolve())
        return handlers

    def _load_skill_module(self, path: Path) -> None:
        """Load a single-file skill from a .py file."""
        try:
            spec = importlib.util.spec_from_file_location(
                f"polymind_user_skill_{path.stem}", str(path)
            )
            if not spec or not spec.loader:
                raise ImportError(f"Cannot load module: {path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            skill: Skill | None = None
            if hasattr(module, "SKILL_CLASS"):
                skill = module.SKILL_CLASS()
            elif hasattr(module, "Skill"):
                for attr_name in dir(module):
                    attr = getattr(module, attr_name)
                    if isinstance(attr, type) and issubclass(attr, Skill) and attr is not Skill:
                        skill = attr()
                        break
            if skill is None:
                raise ValueError("No Skill subclass or SKILL_CLASS found")

            manifest = skill.manifest()
            manifest.source = SkillSource.USER
            manifest.source_detail = str(path)
            manifest.status = (
                SkillStatus.DISABLED if manifest.name in self._disabled else SkillStatus.ENABLED
            )
            self._skills[manifest.name] = skill
            self._manifests[manifest.name] = manifest
            self._sources[manifest.name] = SkillSource.USER
        except Exception as exc:
            self._issues.append(DiscoveryIssue("user", str(path), str(exc)))

    def _load_skill_package(self, path: Path) -> None:
        """Load a skill package (directory with __init__.py)."""
        self._load_skill_module(path / "__init__.py")

    def _load_skill_yaml(self, path: Path) -> None:
        """Load a skill defined by a YAML manifest + Python handler."""
        try:
            with path.open() as f:
                data = yaml.safe_load(f)
            if not data or "name" not in data:
                raise ValueError("YAML skill must define 'name'")

            handler_path = data.pop("handler", None)
            if not handler_path:
                raise ValueError("YAML skill must define 'handler'")
            resolved = Path(handler_path)
            if not resolved.is_absolute():
                resolved = path.parent / resolved
            if not resolved.exists():
                raise FileNotFoundError(f"Skill handler not found: {resolved}")

            spec = importlib.util.spec_from_file_location(
                f"polymind_yaml_skill_{data['name']}", str(resolved)
            )
            if not spec or not spec.loader:
                raise ImportError(f"Cannot load handler: {resolved}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if not hasattr(module, "execute"):
                raise ValueError("YAML skill handler must define execute(ctx, **kwargs)")

            manifest = _manifest_from_yaml(data)
            manifest.source = SkillSource.USER
            manifest.source_detail = str(path)
            manifest.status = (
                SkillStatus.DISABLED if manifest.name in self._disabled else SkillStatus.ENABLED
            )
            skill = _YamlSkillWrapper(manifest, module.execute)
            self._skills[manifest.name] = skill
            self._manifests[manifest.name] = manifest
            self._sources[manifest.name] = SkillSource.USER
        except Exception as exc:
            self._issues.append(DiscoveryIssue("user", str(path), str(exc)))

    def _discover_mcp_skills(self) -> None:
        """Discover tools from configured MCP servers."""
        if not self._mcp_manager:
            return

        self._mcp_servers = _load_mcp_config()
        if not self._mcp_servers:
            return

        manager = self._mcp_manager
        manager.servers = self._mcp_servers
        for server_name, server_cfg in manager.enabled_servers().items():
            try:
                tools = manager.list_tools(server_name)
            except Exception as exc:
                self._issues.append(DiscoveryIssue("mcp", server_name, str(exc)))
                continue

            for tool_info in tools:
                raw_name = str(tool_info.get("name", "")).strip()
                if not raw_name:
                    continue
                namespaced = self._unique_mcp_name(server_name, raw_name)
                skill = _McpToolSkill(
                    tool_info,
                    server_name,
                    manager=manager,
                    namespaced_name=namespaced,
                )
                manifest = skill.manifest()
                manifest.source = SkillSource.MCP
                manifest.source_detail = f"mcp:{server_name}"
                manifest.timeout_seconds = int(server_cfg.get("timeout", 30) or 30)
                manifest.requires_approval = bool(server_cfg.get("requires_approval", False))
                manifest.status = (
                    SkillStatus.DISABLED if manifest.name in self._disabled else SkillStatus.ENABLED
                )
                self._skills[manifest.name] = skill
                self._manifests[manifest.name] = manifest
                self._sources[manifest.name] = SkillSource.MCP

    def _unique_mcp_name(self, server_name: str, tool_name: str) -> str:
        prefix = _sanitize_tool_part(server_name)
        tool = _sanitize_tool_part(tool_name)
        base = f"mcp__{prefix}__{tool}"
        candidate = base
        counter = 2
        while candidate in self._skills or candidate in self._manifests:
            candidate = f"{base}_{counter}"
            counter += 1
        return candidate

    # ── Access ──────────────────────────────────────────────

    def get(self, name: str) -> Skill | None:
        """Get a skill by name."""
        self.discover()
        return self._skills.get(name)

    def get_manifest(self, name: str) -> SkillManifest | None:
        """Get a skill's manifest by name."""
        self.discover()
        return self._manifests.get(name)

    def list_skills(self) -> list[SkillManifest]:
        """List all available tool skill manifests."""
        self.discover()
        return list(self._manifests.values())

    def list_enabled(self) -> list[SkillManifest]:
        """List only enabled tool skill manifests."""
        return [m for m in self.list_skills() if m.status == SkillStatus.ENABLED]

    def list_disabled(self) -> list[SkillManifest]:
        """List only disabled tool skill manifests."""
        return [m for m in self.list_skills() if m.status == SkillStatus.DISABLED]

    def list_by_source(self, source: SkillSource) -> list[SkillManifest]:
        """List skills from a specific source."""
        return [m for m in self.list_skills() if m.source == source]

    def list_names(self) -> list[str]:
        """List all available tool skill names."""
        self.discover()
        return list(self._skills.keys())

    def list_enabled_names(self) -> list[str]:
        """List names of enabled tool skills."""
        return [m.name for m in self.list_enabled()]

    def list_agent_skills(self) -> list[AgentSkill]:
        """List discovered SKILL.md packages."""
        self.discover()
        return self._agent_catalog.list()

    def get_agent_skill(self, name: str) -> AgentSkill | None:
        self.discover()
        return self._agent_catalog.get(name)

    def load_agent_skill(self, name: str) -> str:
        self.discover()
        return self._agent_catalog.load_body(name)

    def agent_skills_prompt(self) -> str:
        self.discover()
        return self._agent_catalog.to_prompt()

    def filter_by_permission(self, permission: Permission) -> list[SkillManifest]:
        """Filter skills that require a specific permission."""
        return [m for m in self.list_skills() if permission in m.permissions]

    def register(self, skill: Skill) -> None:
        """Manually register a skill instance."""
        manifest = skill.manifest()
        self._skills[manifest.name] = skill
        self._manifests[manifest.name] = manifest

    def unregister(self, name: str) -> bool:
        """Remove a skill from the registry."""
        if name in self._skills:
            del self._skills[name]
            self._manifests.pop(name, None)
            self._sources.pop(name, None)
            return True
        return False

    def enable(self, name: str, persist: bool = False) -> bool:
        """Enable a skill. Returns True if the skill exists.

        Persistence is opt-in so short-lived registry instances (tests, embedded
        use) do not rewrite the user's global skill state as a side effect.
        """
        self.discover()
        if name not in self._manifests:
            return False
        self._disabled.discard(name)
        self._manifests[name].status = SkillStatus.ENABLED
        if persist:
            self._persist_state()
        return True

    def disable(self, name: str, persist: bool = False) -> bool:
        """Disable a skill. Returns True if the skill exists."""
        self.discover()
        if name not in self._manifests:
            return False
        self._disabled.add(name)
        self._manifests[name].status = SkillStatus.DISABLED
        if persist:
            self._persist_state()
        return True

    def _persist_state(self) -> None:
        """Save enable/disable state to config file."""
        state = {}
        for name, manifest in self._manifests.items():
            state[name] = {
                "status": manifest.status.value,
                "source": manifest.source.value,
            }
        _save_skills_config(state)

    def to_system_prompt_tools(self, compact: bool = False) -> str:
        """Format enabled tools as descriptions for the LLM system prompt."""
        manifests = self.list_enabled()
        if not manifests:
            return "No tools available."

        lines = ["You have access to the following tools:", ""]
        for m in manifests:
            lines.append(m.to_tool_description(compact=compact))
            lines.append("")
        return "\n".join(lines)

    def to_openai_tools(self) -> list[dict]:
        """Convert enabled skills to OpenAI function-calling format."""
        return [m.to_openai_tool() for m in self.list_enabled()]

    def close(self) -> None:
        """Close persistent MCP sessions owned by this registry."""
        if self._mcp_manager is not None:
            self._mcp_manager.close_all()


class _YamlSkillWrapper(Skill):
    """Wrapper for YAML-defined skills with a Python handler function."""

    def __init__(self, manifest: SkillManifest, handler):
        self._manifest = manifest
        self._handler = handler

    def manifest(self) -> SkillManifest:
        return self._manifest

    def execute(self, ctx, **kwargs):
        return self._handler(ctx, **kwargs)


class _McpToolSkill(Skill):
    """Wrapper that exposes an MCP server tool as a polymind Skill."""

    def __init__(
        self,
        tool_info: dict,
        server_name: str,
        manager: MCPManager | None = None,
        namespaced_name: str | None = None,
    ):
        self._tool_info = tool_info
        self._server_name = server_name
        self._manager = manager
        self._raw_name = str(tool_info.get("name", ""))
        self._manifest = _manifest_from_mcp_tool(
            tool_info, server_name, name=namespaced_name or self._raw_name
        )

    def manifest(self) -> SkillManifest:
        return self._manifest

    def execute(self, ctx, **kwargs):
        if self._manager is not None:
            return self._manager.call_tool(self._server_name, self._raw_name, kwargs)
        server_cfg = _load_mcp_config().get(self._server_name, {})
        return call_mcp_tool(server_cfg, self._raw_name, kwargs)


def _manifest_from_mcp_tool(
    tool_info: dict,
    server_name: str,
    name: str | None = None,
) -> SkillManifest:
    """Convert an MCP tool definition to a SkillManifest."""
    input_schema = tool_info.get("inputSchema", tool_info.get("input_schema", {}))
    properties = input_schema.get("properties", {}) if isinstance(input_schema, dict) else {}
    required = input_schema.get("required", []) if isinstance(input_schema, dict) else []

    params = []
    for pname, pdef in properties.items():
        if not isinstance(pdef, dict):
            pdef = {}
        ptype = pdef.get("type", "string")
        if ptype not in ("string", "integer", "number", "boolean", "array", "object"):
            ptype = "string"
        params.append(
            SkillParam(
                name=pname,
                type=ptype,
                description=str(pdef.get("description", "")),
                required=pname in required,
                default=pdef.get("default"),
                enum=list(pdef.get("enum", []) or []),
            )
        )

    return SkillManifest(
        name=name or str(tool_info.get("name", "")),
        description=str(tool_info.get("description", "")),
        version="1.0.0",
        author=server_name,
        params=params,
        tags=["mcp", server_name],
        timeout_seconds=30,
        source=SkillSource.MCP,
        source_detail=f"mcp:{server_name}",
        raw_schema=input_schema if isinstance(input_schema, dict) and input_schema else None,
    )


# ── MCP config compatibility wrappers ───────────────────


def _mcp_config_path() -> Path:
    """Path to MCP servers configuration."""
    return artifact_dir() / "mcp_servers.yaml"


def _load_mcp_config() -> dict:
    """Load MCP server configurations (YAML + .mcp.json)."""
    return load_mcp_servers(yaml_path=_mcp_config_path())


def _save_mcp_config(servers: dict) -> None:
    """Save MCP server configurations."""
    save_mcp_servers(servers, yaml_path=_mcp_config_path())


def _discover_mcp_tools(server_cfg: dict) -> list[dict]:
    """Connect to an MCP server and discover its tools."""
    return list_mcp_tools(server_cfg)


def _manifest_from_yaml(data: dict) -> SkillManifest:
    """Convert a YAML dict to a SkillManifest."""
    params = []
    for p in data.get("params", []):
        params.append(
            SkillParam(
                name=p["name"],
                type=p.get("type", "string"),
                description=p.get("description", ""),
                required=p.get("required", True),
                default=p.get("default"),
                enum=p.get("enum", []),
            )
        )

    permissions = []
    for perm_str in data.get("permissions", []):
        try:
            permissions.append(Permission(perm_str))
        except ValueError:
            pass

    return SkillManifest(
        name=data["name"],
        description=data.get("description", ""),
        version=data.get("version", "1.0.0"),
        author=data.get("author", "user"),
        permissions=permissions,
        params=params,
        examples=data.get("examples", []),
        tags=data.get("tags", []),
        timeout_seconds=data.get("timeout_seconds", 30),
        requires_approval=data.get("requires_approval", False),
    )


def _sanitize_tool_part(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_")
    return value or "tool"
