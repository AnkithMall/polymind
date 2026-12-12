"""Skills system — plug-and-play tool framework for local LLMs.

Enables any LLM (with or without native tool calling) to interact with
the filesystem, shell, and external services through a sandboxed,
permission-gated skill system.

Architecture:
    Skill (base) → SkillManifest (metadata) → SkillRegistry (discovery)
    → AgentLoop (ReAct orchestration) → SkillSandbox (security)

Usage:
    from polymind.core.skills import SkillRegistry, AgentLoop

    registry = SkillRegistry()
    registry.discover()  # loads built-in + user skills

    agent = AgentLoop(model, registry, sandbox_config)
    result = agent.run("Read the file config.yaml and summarize it")
"""

from polymind.core.skills.agent import AgentLoop, AgentResult, AgentStep
from polymind.core.skills.base import Skill, SkillContext, SkillResult
from polymind.core.skills.mcp_client import MCPClient, MCPManager, call_mcp_tool, list_mcp_tools
from polymind.core.skills.registry import SkillRegistry
from polymind.core.skills.sandbox import SandboxConfig, SandboxPolicy
from polymind.core.skills.skills_md import AgentSkillCatalog
from polymind.core.skills.types import (
    AgentSkill,
    Permission,
    SkillSource,
    SkillStatus,
    ToolCall,
    ToolMode,
)

__all__ = [
    "AgentLoop",
    "AgentResult",
    "AgentSkill",
    "AgentSkillCatalog",
    "AgentStep",
    "MCPClient",
    "MCPManager",
    "Permission",
    "SandboxConfig",
    "SandboxPolicy",
    "Skill",
    "SkillContext",
    "SkillRegistry",
    "SkillResult",
    "SkillSource",
    "SkillStatus",
    "ToolCall",
    "ToolMode",
    "call_mcp_tool",
    "list_mcp_tools",
]
