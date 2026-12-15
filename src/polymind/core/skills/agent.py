"""Agent loop — reliable ReAct-style orchestration for any LLM.

The loop supports two tool-call modes and can switch automatically:

- **native**: OpenAI-style ``tool_calls`` returned by the provider.
- **prompt**: text tool calls parsed from the model output, which works with
  every local model, including ones whose chat template has no function
  calling support.

Both modes share the same sandbox, approval, truncation, and history logic.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any

from polymind.core.skills.memory import (
    COMPACTION_SYSTEM_PROMPT,
    CompactionOutcome,
    ContextCompactor,
    MemoryConfig,
    TokenEstimator,
    make_summary_message,
)
from polymind.core.skills.parser import ToolCallParser, _safe_json_loads, parse_tool_calls
from polymind.core.skills.prompt import (
    build_system_prompt,
    finalization_nudge,
    parse_failure_nudge,
)
from polymind.core.skills.provider import LlamaProvider, LLMProvider
from polymind.core.skills.registry import SkillRegistry
from polymind.core.skills.sandbox import SandboxConfig, SandboxEnforcer
from polymind.core.skills.types import (
    AgentEvent,
    AgentResult,
    AgentStep,
    Permission,
    SkillManifest,
    SkillResult,
    StepStatus,
    ToolCall,
    ToolMode,
)

__all__ = [
    "AGENT_SYSTEM_PROMPT",
    "AgentConfig",
    "AgentLoop",
    "LlamaProvider",
    "LLMProvider",
]

# Kept for backwards compatibility with code that imported this constant.
AGENT_SYSTEM_PROMPT = (
    "You are an intelligent assistant with access to tools.\n\n"
    "When you need to use a tool, output EXACTLY this format:\n\n"
    '<tool_call>\n{"name": "tool_name", "arguments": {"param1": "value1"}}\n</tool_call>\n\n'
    "After receiving a tool result, decide whether to call another tool or answer."
)


@dataclass
class AgentConfig:
    """Configuration for :class:`AgentLoop`."""

    max_steps: int = 15
    max_tool_calls_per_step: int = 5
    temperature: float = 0.2
    max_tokens: int = 2048
    verbose: bool = False
    tool_mode: str = ToolMode.AUTO.value
    max_observation_chars: int = 6000
    context_reserve_tokens: int = 512
    max_parse_retries: int = 2
    repeat_limit: int = 3
    approval_callback: Any = None
    event_callback: Any = None
    auto_approve: bool = False
    system_prompt: str = ""

    # Memory and context compaction
    compaction_enabled: bool = True
    compaction_summarize: bool = True
    compact_threshold: float = 0.80
    compact_target: float = 0.45
    preserve_turns: int = 3
    observation_keep_chars: int = 400
    summary_max_tokens: int = 400
    summary_input_tokens: int = 4096
    max_summary_chars: int = 4000
    min_compact_tokens: int = 512

    def __post_init__(self) -> None:
        try:
            self.tool_mode = ToolMode(self.tool_mode).value
        except ValueError:
            self.tool_mode = ToolMode.AUTO.value

        memory = MemoryConfig(
            compact_threshold=self.compact_threshold,
            compact_target=self.compact_target,
            preserve_turns=self.preserve_turns,
            observation_keep_chars=self.observation_keep_chars,
            summary_max_tokens=self.summary_max_tokens,
            summary_input_tokens=self.summary_input_tokens,
            max_summary_chars=self.max_summary_chars,
            min_compact_tokens=self.min_compact_tokens,
        )
        self.compact_threshold = memory.compact_threshold
        self.compact_target = memory.compact_target
        self.preserve_turns = memory.preserve_turns
        self.observation_keep_chars = memory.observation_keep_chars
        self.summary_max_tokens = memory.summary_max_tokens
        self.summary_input_tokens = memory.summary_input_tokens
        self.max_summary_chars = memory.max_summary_chars
        self.min_compact_tokens = memory.min_compact_tokens


class AgentLoop:
    """Run a model with tools until it produces a final answer."""

    def __init__(
        self,
        provider,
        registry: SkillRegistry,
        sandbox_config: SandboxConfig | None = None,
        config: AgentConfig | None = None,
    ) -> None:
        self.provider = provider
        self.registry = registry
        self.sandbox = SandboxEnforcer(sandbox_config or SandboxConfig())
        self.config = config or AgentConfig()
        self._parser = ToolCallParser()
        self._session_approvals: set[str] = set()
        self._cancelled = False
        self._tokens = TokenEstimator()
        self._tool_tokens = 0
        self._compactor = ContextCompactor(
            MemoryConfig(
                compact_threshold=self.config.compact_threshold,
                compact_target=self.config.compact_target,
                preserve_turns=self.config.preserve_turns,
                observation_keep_chars=self.config.observation_keep_chars,
                summary_max_tokens=self.config.summary_max_tokens,
                summary_input_tokens=self.config.summary_input_tokens,
                max_summary_chars=self.config.max_summary_chars,
                min_compact_tokens=self.config.min_compact_tokens,
            ),
            estimator=self._tokens,
        )

    # ── Public API ─────────────────────────────────────────

    def run(
        self,
        prompt: str,
        context: dict[str, Any] | None = None,
    ) -> AgentResult:
        """Run the agent on ``prompt`` and return the final result."""
        started = time.time()
        context = dict(context or {})
        working_dir = str(context.get("working_dir") or os.getcwd())

        self.registry.discover()
        self._parser.tool_names = set(self.registry.list_names())

        mode = ToolMode(self.config.tool_mode)
        system_prompt = (
            self.config.system_prompt
            or context.get("system_prompt")
            or build_system_prompt(
                self.registry,
                tool_mode=mode,
                working_dir=working_dir,
            )
        )

        memory_prompt = str(context.get("memory_prompt") or "").strip()
        if memory_prompt:
            system_prompt = (
                f"{system_prompt}\n\n## Long-term memory\n"
                "The following notes were saved in earlier sessions. Use them when relevant, "
                "but verify anything that may be stale.\n"
                f"{memory_prompt}"
            )

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        summary = str(context.get("summary") or "").strip()
        if summary:
            messages.append(make_summary_message(summary))
        history = context.get("history") or []
        for message in history:
            if not isinstance(message, dict):
                continue
            role = message.get("role")
            content = message.get("content")
            if role in ("user", "assistant") and isinstance(content, str):
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": prompt})

        tools = None
        if mode in (ToolMode.AUTO, ToolMode.NATIVE):
            tools = self.registry.to_openai_tools() or None
        self._tool_tokens = (
            self._tokens.count_text(json.dumps(tools, ensure_ascii=False, default=str))
            if tools
            else 0
        )

        steps: list[AgentStep] = []
        tools_used: list[str] = []
        parse_failures = 0
        repeated = 0
        last_signature = ""

        for step_number in range(1, max(0, self.config.max_steps) + 1):
            if self._cancelled:
                return self._result(
                    "Agent run cancelled.",
                    steps,
                    step_number - 1,
                    tools_used,
                    success=False,
                    error="Cancelled",
                    started=started,
                    messages=messages,
                )

            step = AgentStep(step_number=step_number, status=StepStatus.THINKING)
            steps.append(step)
            self._emit("thinking", step_number)

            self._compact_messages(messages, step_number)
            try:
                response = self.provider.complete(
                    messages=messages,
                    tools=tools,
                    temperature=self.config.temperature,
                    max_tokens=self.config.max_tokens,
                )
            except Exception as exc:  # noqa: BLE001 - surfaced to the caller
                step.status = StepStatus.ERROR
                self._emit("error", step_number, error=str(exc))
                return self._result(
                    f"Agent error at step {step_number}: {exc}",
                    steps,
                    step_number,
                    tools_used,
                    success=False,
                    error=str(exc),
                    started=started,
                    messages=messages,
                )

            content, native_calls = _read_response(response)

            if native_calls:
                native_calls = _valid_native_calls(native_calls)[
                    : max(1, self.config.max_tool_calls_per_step)
                ]
                if not native_calls:
                    # Malformed native call: treat it as plain content.
                    pass
                else:
                    step.thought = content.strip()
                    step.status = StepStatus.CALLING
                    _append_native_assistant(messages, content, native_calls)
                    self._execute_native_calls(
                        native_calls,
                        step,
                        messages,
                        tools_used,
                        working_dir,
                        step_number,
                    )
                    step.status = StepStatus.COMPLETE
                    signature = _native_signature(native_calls)
                    repeated = repeated + 1 if signature and signature == last_signature else 1
                    last_signature = signature
                    if repeated >= self.config.repeat_limit:
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "The same tool call has been repeated "
                                    f"{repeated} times. Do not repeat it again; "
                                    "change approach or provide your final answer."
                                ),
                            }
                        )
                    continue

            tool_call = self._parse_tool_call(content)
            if tool_call:
                call = ToolCall(
                    name=tool_call["name"],
                    arguments=tool_call.get("arguments") or {},
                    raw=content,
                )
                step.thought = _extract_thought(content)
                step.tool_name = call.name
                step.tool_args = call.arguments
                step.tool_calls = [{"name": call.name, "arguments": call.arguments}]
                step.status = StepStatus.CALLING
                self._emit(
                    "tool_call",
                    step_number,
                    tool=call.name,
                    arguments=call.arguments,
                )

                signature = _signature(call.name, call.arguments)
                repeated = repeated + 1 if signature == last_signature else 1
                last_signature = signature

                result = self._exec(call.name, call.arguments, working_dir)
                step.tool_result = result
                step.status = StepStatus.COMPLETE if result.success else StepStatus.ERROR
                if call.name not in tools_used:
                    tools_used.append(call.name)
                self._emit(
                    "tool_result",
                    step_number,
                    tool=call.name,
                    success=result.success,
                    output=result.output,
                    error=result.error,
                )

                messages.append({"role": "assistant", "content": content})
                observation = self._format_observation(result)
                if repeated >= self.config.repeat_limit:
                    observation += (
                        "\n\nThe same tool call has been repeated "
                        f"{repeated} times. Do not repeat it again; change approach "
                        "or provide your final answer."
                    )
                messages.append({"role": "user", "content": observation})
                continue

            # No tool call: if the model clearly *tried* to call one, nudge it.
            if _looks_like_failed_call(content) and parse_failures < self.config.max_parse_retries:
                parse_failures += 1
                self._emit("parse_error", step_number)
                messages.append({"role": "assistant", "content": content})
                messages.append(
                    {"role": "user", "content": parse_failure_nudge("invalid tool-call syntax")}
                )
                step.status = StepStatus.ERROR
                continue

            step.thought = content.strip()
            step.status = StepStatus.COMPLETE
            messages.append({"role": "assistant", "content": content})
            self._emit("final", step_number, response=content)
            result = self._result(
                content.strip(),
                steps,
                step_number,
                tools_used,
                success=True,
                started=started,
                messages=messages,
            )
            return result

        # Step limit reached: make one final attempt without tools so the user
        # gets a useful answer instead of an opaque error.
        messages.append({"role": "user", "content": finalization_nudge()})
        final_text = ""
        try:
            response = self.provider.complete(
                messages=messages,
                tools=None,
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
            )
            final_text, _ = _read_response(response)
        except Exception:
            final_text = ""

        final_text = final_text.strip()
        if final_text and _looks_like_failed_call(final_text):
            stripped = _extract_thought(final_text).strip()
            if stripped:
                final_text = stripped
        if not final_text:
            for previous in reversed(messages):
                if previous.get("role") == "assistant" and previous.get("content"):
                    final_text = _extract_thought(str(previous["content"]))
                    if final_text:
                        break
        if not final_text:
            final_text = "Agent reached the maximum number of steps without a final answer."
        messages.append({"role": "assistant", "content": final_text})
        self._emit("max_steps", self.config.max_steps, response=final_text)
        return self._result(
            final_text,
            steps,
            min(self.config.max_steps, len(steps)),
            tools_used,
            success=False,
            error="Max steps reached",
            started=started,
            messages=messages,
        )

    def stream(self, prompt: str, context: dict[str, Any] | None = None):
        """Run to completion and yield each step (compatibility helper)."""
        result = self.run(prompt, context)
        yield from result.steps

    def cancel(self) -> None:
        """Request cancellation at the next safe boundary."""
        self._cancelled = True

    # ── Tool parsing ───────────────────────────────────────

    def _parse_tool_call(self, text: str) -> dict[str, Any] | None:
        """Backward-compatible parser entry point returning a plain dict."""
        call = self._parser.parse(text or "")
        if call is None:
            return None
        return {"name": call.name, "arguments": call.arguments}

    # ── Native tool calls ──────────────────────────────────

    def _execute_native_calls(
        self,
        native_calls: list[dict[str, Any]],
        step: AgentStep,
        messages: list[dict[str, Any]],
        tools_used: list[str],
        working_dir: str,
        step_number: int,
    ) -> None:
        calls = native_calls[: max(1, self.config.max_tool_calls_per_step)]
        for index, raw_call in enumerate(calls):
            function = raw_call.get("function") or {}
            name = str(function.get("name") or raw_call.get("name") or "").strip()
            arguments = function.get("arguments", raw_call.get("arguments", {}))
            if isinstance(arguments, str):
                parsed = _safe_json_loads(arguments)
                arguments = parsed if isinstance(parsed, dict) else {}
            if not isinstance(arguments, dict):
                arguments = {}
            call_id = str(raw_call.get("id") or f"call_{step_number}_{index + 1}")

            step.tool_calls.append({"name": name, "arguments": arguments})
            if not step.tool_name:
                step.tool_name = name
                step.tool_args = arguments
            self._emit("tool_call", step_number, tool=name, arguments=arguments)

            result = self._exec(name, arguments, working_dir)
            step.tool_results.append(result)
            if not step.tool_result:
                step.tool_result = result
            if name not in tools_used:
                tools_used.append(name)
            self._emit(
                "tool_result",
                step_number,
                tool=name,
                success=result.success,
                output=result.output,
                error=result.error,
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": name,
                    "content": self._format_observation(result),
                }
            )

    # ── Execution ──────────────────────────────────────────

    def _exec(self, name: str, args: dict[str, Any], working_dir: str) -> SkillResult:
        skill = self.registry.get(name)
        if skill is None:
            available = self.registry.list_enabled_names()
            suggestion = _suggest_name(name, available)
            hint = f" Did you mean '{suggestion}'?" if suggestion else ""
            return SkillResult(
                success=False,
                error=f"Unknown tool: {name}.{hint} Available tools: {', '.join(available)}",
            )

        manifest = self.registry.get_manifest(name)
        if manifest is None:
            return SkillResult(success=False, error=f"Tool '{name}' has no manifest")

        permission_error = self._check_permissions(name, manifest, args)
        if permission_error is not None:
            return permission_error

        validation_error, validated = self._validate_arguments(manifest, args)
        if validation_error is not None:
            return validation_error

        timeout = manifest.timeout_seconds or 30
        ctx = self.sandbox.create_context(
            skill_name=name,
            working_dir=working_dir,
            timeout=timeout,
        )
        ctx.call_args = dict(validated)

        started = time.time()
        try:
            result = skill.execute(ctx, **validated)
            result = _coerce_result(result)
            result.output, truncated = self.sandbox.truncate_output(result.output)
            if truncated:
                result.truncated = True
            result.metadata.setdefault("execution_time_s", f"{time.time() - started:.2f}")
            return result
        except Exception as exc:  # noqa: BLE001 - tool failures are observations
            return SkillResult(success=False, error=f"Tool execution failed: {exc}")

    def _check_permissions(
        self,
        name: str,
        manifest: SkillManifest,
        args: dict[str, Any],
    ) -> SkillResult | None:
        permissions = list(manifest.permissions)
        if manifest.requires_approval and Permission.APPROVAL not in permissions:
            permissions.append(Permission.APPROVAL)

        for permission in permissions:
            if not self.sandbox.check_permission(name, permission):
                return SkillResult(
                    success=False,
                    error=(
                        f"Permission denied: '{name}' requires {permission.value}, "
                        "which is disabled by the sandbox policy."
                    ),
                )

        approval_permissions = [
            permission
            for permission in permissions
            if self.sandbox.needs_approval(name, permission)
        ]
        if manifest.requires_approval and Permission.APPROVAL not in approval_permissions:
            approval_permissions.append(Permission.APPROVAL)
        if not approval_permissions:
            return None

        if self.config.auto_approve or name in self._session_approvals:
            return None

        callback = self.config.approval_callback
        if callback is None:
            if name in self.sandbox.config.auto_approved_skills:
                return None
            return SkillResult(
                success=False,
                error=(
                    f"Tool '{name}' requires approval. Re-run with --approve or "
                    "configure auto_approved_skills."
                ),
            )

        permission = approval_permissions[0]
        try:
            approved = callback(name, permission.value, args)
        except Exception:
            approved = False
        if isinstance(approved, str):
            answer = approved.strip().lower()
            if answer in ("a", "always"):
                self._session_approvals.add(name)
                approved = True
            else:
                approved = answer in ("y", "yes", "once", "allow")
        if not approved:
            return SkillResult(success=False, error=f"User denied {permission.value} access")
        # A one-off "yes" must not silently approve every later call; callbacks
        # that support "always" handle their own session state.
        return None

    def _validate_arguments(
        self,
        manifest: SkillManifest,
        args: dict[str, Any],
    ) -> tuple[SkillResult | None, dict[str, Any]]:
        if manifest.raw_schema:
            # MCP tools validate server-side; still drop obvious non-mapping junk.
            return None, dict(args)

        known = {param.name: param for param in manifest.params}
        if not known:
            return None, dict(args)

        missing = [
            param.name
            for param in manifest.params
            if param.required and param.default is None and param.name not in args
        ]
        if missing:
            return (
                SkillResult(
                    success=False,
                    error=(
                        f"Missing required parameter(s) for '{manifest.name}': "
                        + ", ".join(missing)
                    ),
                ),
                {},
            )

        validated: dict[str, Any] = {}
        for param_name, param in known.items():
            if param_name in args:
                try:
                    validated[param_name] = param.validate(args[param_name])
                except ValueError as exc:
                    return SkillResult(success=False, error=str(exc)), {}
            else:
                try:
                    validated[param_name] = param.validate(None)
                except ValueError as exc:
                    return SkillResult(success=False, error=str(exc)), {}
        return None, validated

    # ── Context management ─────────────────────────────────

    def compact(
        self,
        messages: list[dict[str, Any]],
        *,
        force: bool = True,
    ) -> CompactionOutcome:
        """Compact ``messages`` in place (public hook used by ``/compact``)."""
        return self._compactor.compact(
            messages,
            budget_tokens=self._context_budget_tokens(),
            summarizer=self._summarize if self.config.compaction_summarize else None,
            force=force,
        )

    def _compact_messages(
        self,
        messages: list[dict[str, Any]],
        step_number: int = 0,
    ) -> None:
        if not self.config.compaction_enabled:
            return
        outcome = self._compactor.compact(
            messages,
            budget_tokens=self._context_budget_tokens(),
            summarizer=self._summarize if self.config.compaction_summarize else None,
        )
        if outcome.compacted:
            self._emit("compaction", step_number, **outcome.to_dict())

    def _summarize(self, transcript: str, max_tokens: int) -> str:
        """Ask the active model for a rolling summary."""
        response = self.provider.complete(
            messages=[
                {"role": "system", "content": COMPACTION_SYSTEM_PROMPT},
                {"role": "user", "content": transcript},
            ],
            tools=None,
            temperature=0.0,
            max_tokens=max_tokens,
        )
        content, _ = _read_response(response)
        return content

    def _trim_messages(self, messages: list[dict[str, Any]]) -> None:
        """Backward-compatible alias for the old trim hook."""
        self._compact_messages(messages)

    def _context_budget_tokens(self) -> int:
        window = 0
        context_window = getattr(self.provider, "context_window", None)
        if callable(context_window):
            try:
                value = context_window()
                if isinstance(value, int) and value > 0:
                    window = value
            except Exception:
                window = 0
        if window <= 0:
            return 0
        budget = (
            window
            - max(256, self.config.context_reserve_tokens)
            - self.config.max_tokens
            - self._tool_tokens
        )
        return max(512, budget)

    def _format_observation(self, result: SkillResult) -> str:
        text = result.to_text()
        limit = max(500, int(self.config.max_observation_chars))
        if len(text) > limit:
            text = text[:limit].rstrip() + f"\n... [observation truncated, {len(text)} chars total]"
        return text

    # ── Events / result helpers ────────────────────────────

    def _emit(self, event_type: str, step: int = 0, **data: Any) -> None:
        callback = self.config.event_callback
        if callback is None:
            return
        try:
            callback(AgentEvent(type=event_type, step=step, data=data))
        except Exception:
            pass

    def _result(
        self,
        response: str,
        steps: list[AgentStep],
        total_steps: int,
        tools_used: list[str],
        *,
        success: bool,
        error: str = "",
        started: float,
        messages: list[dict[str, Any]],
    ) -> AgentResult:
        return AgentResult(
            response=response,
            steps=steps,
            total_steps=total_steps,
            tools_used=tools_used,
            success=success,
            error=error,
            duration_s=time.time() - started,
            messages=[dict(message) for message in messages],
        )


# ── Response helpers ─────────────────────────────────────


def _read_response(response: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    if not isinstance(response, dict):
        raise TypeError("Provider returned a non-dict response")

    choices = response.get("choices") or []
    choice = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}

    content = message.get("content", choice.get("text", "")) or ""
    if isinstance(content, list):
        content = "".join(
            str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content
        )
    content = str(content)

    native_calls = message.get("tool_calls") or choice.get("tool_calls") or []
    if not isinstance(native_calls, list):
        native_calls = []
    return content, [call for call in native_calls if isinstance(call, dict)]


def _valid_native_calls(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop native calls that have no function name."""
    valid = []
    for call in calls:
        function = call.get("function") or {}
        name = str(function.get("name") or call.get("name") or "").strip()
        if name:
            valid.append(call)
    return valid


def _append_native_assistant(
    messages: list[dict[str, Any]],
    content: str,
    native_calls: list[dict[str, Any]],
) -> None:
    normalized = []
    for index, call in enumerate(native_calls):
        function = call.get("function") or {}
        normalized.append(
            {
                "id": str(call.get("id") or f"call_{index + 1}"),
                "type": "function",
                "function": {
                    "name": str(function.get("name") or call.get("name") or ""),
                    "arguments": function.get("arguments", call.get("arguments", "{}")),
                },
            }
        )
    messages.append({"role": "assistant", "content": content, "tool_calls": normalized})


def _native_signature(calls: list[dict[str, Any]]) -> str:
    parts = []
    for call in calls:
        function = call.get("function") or {}
        parts.append(
            _signature(
                str(function.get("name") or ""),
                function.get("arguments", {}),
            )
        )
    return "|".join(parts)


def _coerce_result(result: Any) -> SkillResult:
    if isinstance(result, SkillResult):
        return result
    if isinstance(result, dict):
        return SkillResult(
            success=bool(result.get("success", True)),
            output=str(result.get("output", "") or ""),
            error=str(result.get("error", "") or ""),
            metadata=result.get("metadata") or {},
        )
    if isinstance(result, str):
        return SkillResult(success=True, output=result)
    return SkillResult(success=True, output=str(result))


def _signature(name: str, arguments: Any) -> str:
    try:
        encoded = json.dumps(arguments, sort_keys=True, default=str)
    except (TypeError, ValueError):
        encoded = str(arguments)
    return f"{name}:{encoded}"


def _extract_thought(content: str) -> str:
    """Return the prose before a tool-call marker."""
    markers = (
        "<tool_call",
        "<|tool_call|>",
        "<|python_tag|>",
        "[TOOL_CALLS]",
        "<function=",
        "\nAction:",
        "Action:",
    )
    cut = len(content)
    for marker in markers:
        index = content.find(marker)
        if index >= 0:
            cut = min(cut, index)
    return content[:cut].strip()


def _looks_like_failed_call(content: str) -> bool:
    lowered = content.lower()
    return any(
        marker in lowered
        for marker in ("<tool_call", "<|tool_call|>", "<function=", "[tool_calls]", "action:")
    )


def _suggest_name(name: str, available: list[str]) -> str:
    import difflib

    matches = difflib.get_close_matches(name, available, n=1, cutoff=0.55)
    return matches[0] if matches else ""


# Re-exported for advanced callers; both parser entry points are public API.
parse_calls = parse_tool_calls
