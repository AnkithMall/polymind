"""System prompt construction for the agent loop."""

from __future__ import annotations

from polymind.core.skills.types import ToolMode

_PROMPT_RULES = """You are an autonomous coding assistant running locally with tools.

You can inspect and modify files, run shell commands, execute Python, fetch
web pages, use MCP tools, and load specialized skills. Work step by step:
inspect first, make focused changes, verify with tools, then answer.

## Tool call format

When you need a tool, output EXACTLY one block:

<tool_call>
{{"name": "tool_name", "arguments": {{"param1": "value1"}}}}
</tool_call>

Rules:
1. Use only tools listed below and only their documented parameter names.
2. Call one tool per response. Use valid double-quoted JSON.
3. Wait for the tool result before deciding the next step.
4. Never invent tool output. If a tool fails, read the error and try another approach.
5. When you are done, write the final answer WITHOUT any tool tags.
6. Keep going until the user's request is actually complete. Do not stop
   after describing what you would do if a tool can do it.
"""

_NATIVE_NOTE = """Native function calling is available. Prefer the native tool-call
mechanism when your chat template supports it. If it does not, use the text
format above; both are accepted.
"""


def build_system_prompt(
    registry,
    tool_mode: ToolMode | str = ToolMode.AUTO,
    working_dir: str = ".",
    include_skills: bool = True,
) -> str:
    """Build the agent system prompt including tools and skill catalog."""
    mode = ToolMode(tool_mode) if not isinstance(tool_mode, ToolMode) else tool_mode

    if mode == ToolMode.OFF:
        return (
            "You are a helpful local assistant. Answer the user's request "
            "directly. Tools are disabled for this session."
        )

    tool_block = registry.to_system_prompt_tools(compact=True)
    skills_block = ""
    if include_skills:
        skills_block = registry.agent_skills_prompt()

    sections = [
        _PROMPT_RULES.format(),
        f"## Environment\nWorking directory: {working_dir}",
        "## Available tools\n" + tool_block,
    ]

    if skills_block:
        sections.append(
            "## Available skills\n"
            "These are instruction packages, not tools. When a task matches a "
            "skill, call `skill` with its name to load the full instructions "
            "before acting. Supporting files can be loaded with "
            '`skill(name="...", file="relative/path")`.\n\n' + skills_block
        )

    if mode in (ToolMode.AUTO, ToolMode.NATIVE):
        sections.append(_NATIVE_NOTE)

    sections.append(
        "## Finishing\n"
        "Provide a concise final answer when the task is complete. Include "
        "what you changed or found, and mention any verification you ran."
    )
    return "\n\n".join(sections)


def finalization_nudge() -> str:
    """Instruction appended when the agent reaches its tool-call limit."""
    return (
        "You have reached the tool-call limit for this run. Do not call any "
        "more tools. Using the information already gathered, provide the best "
        "final answer you can. Be explicit about anything you could not verify."
    )


def parse_failure_nudge(detail: str = "") -> str:
    """Instruction appended when a model attempts an invalid tool call."""
    extra = f"\nProblem: {detail}" if detail else ""
    return (
        "Your previous response did not contain a valid tool call. If you still "
        "need a tool, retry using exactly this format and nothing after it:\n\n"
        '<tool_call>\n{"name": "tool_name", "arguments": {"param": "value"}}\n</tool_call>'
        f"{extra}"
    )
