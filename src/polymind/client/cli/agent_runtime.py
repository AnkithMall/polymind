"""Shared runtime for agent-powered CLI commands.

Loads an installed model with its optimized runtime config, builds the tool
sandbox and skill registry, and exposes a small session object used by
``polymind agent``, ``polymind skills run``, and ``polymind runtime run
--agent``.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from polymind.core.config import get_agent_config, get_memory_config
from polymind.core.model.registry import InstalledModel, ModelRegistry
from polymind.core.runtime.artifact import load_runtime_config
from polymind.core.runtime.config import default_runtime_config
from polymind.core.skills.agent import AgentConfig, AgentLoop
from polymind.core.skills.memory import (
    CompactionOutcome,
    MemoryStore,
    SessionState,
    SessionStore,
    extract_history,
    extract_summary,
    make_summary_message,
)
from polymind.core.skills.provider import LlamaProvider
from polymind.core.skills.registry import SkillRegistry
from polymind.core.skills.sandbox import SandboxConfig, SandboxEnforcer
from polymind.core.skills.types import AgentEvent, AgentResult, SandboxPolicy, ToolMode

console = Console()


class AgentSetupError(RuntimeError):
    """Raised when a model or runtime dependency is not available."""


ApprovalCallback = Callable[[str, str, dict[str, Any]], bool | str]


@dataclass
class AgentOptions:
    """User-facing options shared by all agent entry points."""

    model_id: str = ""
    working_dir: str = ""
    tool_mode: str = ""
    max_steps: int = 0
    approve: bool = False
    read_only: bool = False
    network: bool | None = None
    no_mcp: bool = False
    verbose: bool = False
    quiet: bool = False
    json_output: bool = False
    max_tokens: int = 0
    temperature: float | None = None
    extra_auto_approved: list[str] = field(default_factory=list)
    memory: bool = True
    session_id: str = ""
    continue_session: bool = False
    persist_session: bool = False
    approval_callback: ApprovalCallback | None = None


class ApprovalManager:
    """Ask the user for permission, with per-skill "always" support."""

    def __init__(
        self,
        approve_all: bool = False,
        *,
        quiet: bool = False,
        callback: ApprovalCallback | None = None,
    ):
        self.approve_all = approve_all
        self.quiet = quiet
        self.callback = callback
        self.always: set[str] = set()

    def __call__(self, name: str, permission: str, args: dict[str, Any]) -> bool:
        if self.approve_all or name in self.always:
            return True

        if self.callback is not None:
            try:
                answer = self.callback(name, permission, args)
            except Exception:
                return False
            if isinstance(answer, str):
                answer = answer.strip().lower()
                if answer in ("a", "always"):
                    self.always.add(name)
                    return True
                return answer in ("y", "yes", "once", "allow")
            return bool(answer)

        if self.quiet:
            return False

        console.print(
            f"\n[yellow]⚠  Tool '[bold]{name}[/]' requests [bold]{permission}[/] permission.[/]"
        )
        details = json.dumps(args, indent=2, ensure_ascii=False)
        if len(details) > 600:
            details = details[:600] + "..."
        console.print(f"[dim]{details}[/]")
        answer = typer.prompt("Allow? [y]es / [n]o / [a]lways", default="n")
        answer = answer.strip().lower()
        if answer in ("a", "always"):
            self.always.add(name)
            return True
        return answer in ("y", "yes")


class AgentRuntime:
    """A loaded model plus tools, reusable across multiple turns."""

    def __init__(self, options: AgentOptions | None = None):
        self.options = options or AgentOptions()
        if self.options.json_output:
            # Keep stdout machine-readable: suppress banners, model logs, prompts.
            self.options.quiet = True
        self.console = console
        self.registry: SkillRegistry | None = None
        self.provider: LlamaProvider | None = None
        self.agent: AgentLoop | None = None
        self.model: InstalledModel | None = None
        self.llm = None
        self.sandbox_config: SandboxConfig | None = None
        self.approvals = ApprovalManager(
            self.options.approve,
            quiet=self.options.quiet,
            callback=self.options.approval_callback,
        )
        self.history: list[dict[str, str]] = []
        self.summary = ""
        self.session_id = self.options.session_id
        self.session_store = SessionStore()
        self.memory_store: MemoryStore | None = None
        self._memory_config: dict[str, Any] = {}
        self._last_messages: list[dict[str, Any]] = []
        self._persist = False
        self._loaded = False

    # ── Setup ──────────────────────────────────────────────

    def load(self) -> AgentRuntime:
        if self._loaded:
            return self

        self.model = _select_model(self.options.model_id)
        self.llm = _load_llama(self.model, quiet=self.options.quiet)
        self.provider = LlamaProvider(self.llm)
        self._memory_config = get_memory_config()
        self._setup_memory()

        if not self.options.quiet:
            console.print(
                f"[dim]Model:[/] [cyan]{self.model.filename}[/]"
                f"[dim]  ·  tools: {self._effective_tool_mode()}[/]"
            )

        self.registry = SkillRegistry(include_mcp=not self.options.no_mcp)
        self.registry.discover()
        self.sandbox_config = self._build_sandbox_config()
        self._build_agent()
        self._restore_session()
        self._configure_persistence()
        self._loaded = True
        return self

    def _setup_memory(self) -> None:
        cfg = self._memory_config
        if not self.options.memory or not bool(cfg.get("enabled", True)):
            return
        if not bool(cfg.get("long_term", True)):
            return
        self.memory_store = MemoryStore(
            max_entries=int(cfg.get("max_memories", 500)),
            recall_limit=int(cfg.get("recall_limit", 8)),
            recall_chars=int(cfg.get("recall_chars", 1200)),
        )

    def _restore_session(self) -> None:
        if not (self.options.continue_session or self.options.session_id):
            return

        state = None
        if self.options.session_id:
            try:
                self.session_store.path_for(self.options.session_id)
            except ValueError as exc:
                raise AgentSetupError(str(exc)) from exc
            state = self.session_store.load(self.options.session_id)
        else:
            state = self.session_store.latest()

        if state is None:
            return
        self.session_id = state.id
        self.summary = state.summary
        self.history = list(state.history)
        if not self.options.quiet:
            console.print(f"[dim]Resumed session:[/] {state.id} [dim]({state.turns} turn(s))[/]")

    def _configure_persistence(self) -> None:
        cfg = self._memory_config
        self._persist = bool(self.options.persist_session) and bool(cfg.get("sessions", True))
        if self._persist and not self.session_id:
            model_id = str(self.model.id) if self.model is not None else ""
            self.session_id = SessionStore.generate_id(model_id)

    def _build_agent(self) -> None:
        if self.registry is None or self.provider is None or self.sandbox_config is None:
            raise AgentSetupError("Agent runtime is not initialized")

        agent_cfg = get_agent_config()
        memory_cfg = self._memory_config or get_memory_config()
        max_steps = self.options.max_steps or int(agent_cfg.get("max_steps", 15))
        max_tokens = self.options.max_tokens or int(agent_cfg.get("max_tokens", 1024))
        temperature = (
            self.options.temperature
            if self.options.temperature is not None
            else float(agent_cfg.get("temperature", 0.2))
        )

        config = AgentConfig(
            max_steps=max_steps,
            max_tool_calls_per_step=int(agent_cfg.get("max_tool_calls_per_step", 5)),
            temperature=temperature,
            max_tokens=max_tokens,
            verbose=self.options.verbose,
            tool_mode=self._effective_tool_mode(),
            max_observation_chars=int(agent_cfg.get("max_observation_chars", 6000)),
            context_reserve_tokens=int(agent_cfg.get("context_reserve_tokens", 512)),
            compaction_enabled=bool(memory_cfg.get("compaction", True)) and self.options.memory,
            compaction_summarize=bool(memory_cfg.get("summarize", True)),
            compact_threshold=float(memory_cfg.get("compact_threshold", 0.80)),
            compact_target=float(memory_cfg.get("compact_target", 0.45)),
            preserve_turns=int(memory_cfg.get("preserve_turns", 3)),
            observation_keep_chars=int(memory_cfg.get("observation_keep_chars", 400)),
            summary_max_tokens=int(memory_cfg.get("summary_max_tokens", 400)),
            summary_input_tokens=int(memory_cfg.get("summary_input_tokens", 4096)),
            max_summary_chars=int(memory_cfg.get("max_summary_chars", 4000)),
            min_compact_tokens=int(memory_cfg.get("min_compact_tokens", 512)),
            approval_callback=self.approvals,
            event_callback=None if self.options.json_output else self._render_event,
            auto_approve=self.options.approve,
        )
        self.agent = AgentLoop(self.provider, self.registry, self.sandbox_config, config)

    def _build_sandbox_config(self) -> SandboxConfig:
        agent_cfg = get_agent_config()
        working_dir = self.working_dir
        home = str(Path.home())

        allowed_dirs = list(agent_cfg.get("allowed_dirs") or [])
        if not allowed_dirs:
            allowed_dirs = [working_dir, home, "/tmp"]

        policy_value = str(agent_cfg.get("sandbox_policy", "basic"))
        try:
            policy = SandboxPolicy(policy_value)
        except ValueError:
            policy = SandboxPolicy.BASIC

        network_allowed = (
            self.options.network
            if self.options.network is not None
            else bool(agent_cfg.get("network_allowed", True))
        )

        auto_approved = list(agent_cfg.get("auto_approved_skills") or [])
        auto_approved.extend(self.options.extra_auto_approved)
        read_only = self.options.read_only or bool(agent_cfg.get("read_only", False))
        # Keep the session flags in sync with the effective policy so toggles
        # such as /read-only and /network reflect reality.
        self.options.read_only = read_only
        self.options.network = network_allowed

        return SandboxConfig(
            policy=policy,
            allowed_dirs=allowed_dirs,
            blocked_commands=list(agent_cfg.get("blocked_commands") or []),
            max_output_bytes=int(agent_cfg.get("max_output_bytes", 102400)),
            default_timeout=int(agent_cfg.get("timeout_seconds", 30)),
            network_allowed=network_allowed,
            read_only=read_only,
            require_approval_for=list(
                agent_cfg.get("require_approval_for", ["fs_write", "shell", "python", "network"])
            ),
            auto_approved_skills=auto_approved,
        )

    def _effective_tool_mode(self) -> str:
        if self.options.tool_mode:
            return self.options.tool_mode
        return str(get_agent_config().get("tool_mode", ToolMode.AUTO.value))

    @property
    def working_dir(self) -> str:
        return str(Path(self.options.working_dir or Path.cwd()).expanduser().resolve())

    # ── Turns ──────────────────────────────────────────────

    def ask(self, prompt: str, *, include_history: bool = True) -> AgentResult:
        if not self._loaded:
            self.load()
        assert self.agent is not None

        context: dict[str, Any] = {"working_dir": self.working_dir}
        if include_history and self.history:
            context["history"] = self.history
        if self.summary:
            context["summary"] = self.summary
        if self.memory_store is not None:
            memory_prompt = self.memory_store.to_prompt(prompt)
            if memory_prompt:
                context["memory_prompt"] = memory_prompt

        result = self.agent.run(prompt, context)
        self._last_messages = [dict(message) for message in result.messages]
        self._after_turn(prompt, result)
        return result

    def _after_turn(self, prompt: str, result: AgentResult) -> None:
        summary = extract_summary(result.messages)
        if summary:
            self.summary = summary

        extracted = extract_history(result.messages)
        if extracted:
            self.history = extracted

        # Keep the current prompt even when the run failed before producing a
        # final assistant message.
        prompt_value = prompt.strip()
        recent = self.history[-2:]
        if not any(
            message.get("role") == "user"
            and str(message.get("content", "")).strip() == prompt_value
            for message in recent
        ):
            self.history.append({"role": "user", "content": prompt})
            if result.response:
                self.history.append({"role": "assistant", "content": result.response})

        if self.memory_store is not None and bool(self._memory_config.get("auto_capture", True)):
            self.memory_store.capture(prompt)

        self._save_session()

    def _save_session(self) -> None:
        if not self._persist or not self.session_id:
            return
        existing = self.session_store.load(self.session_id)
        state = SessionState(
            id=self.session_id,
            model_id=str(self.model.id) if self.model is not None else "",
            working_dir=self.working_dir,
            summary=self.summary,
            history=list(self.history),
            created_at=existing.created_at if existing is not None else time.time(),
        )
        self.session_store.save(state)
        self.session_store.prune(int(self._memory_config.get("max_sessions", 20)))

    def compact(self) -> CompactionOutcome | None:
        """Force a compaction pass over the most recent turn."""
        if not self._loaded:
            self.load()
        if self.agent is None:
            return None

        if self._last_messages:
            messages = [dict(message) for message in self._last_messages]
        else:
            if not self.history and not self.summary:
                return None
            messages = []
            if self.summary:
                messages.append(make_summary_message(self.summary))
            messages.extend(
                {"role": message["role"], "content": message["content"]} for message in self.history
            )

        outcome = self.agent.compact(messages, force=True)
        self.summary = extract_summary(messages)
        self.history = extract_history(messages)
        self._last_messages = messages
        self._save_session()
        return outcome

    def remember(self, text: str, *, kind: str = "fact"):
        if self.memory_store is None:
            raise AgentSetupError("Long-term memory is disabled (use --memory).")
        return self.memory_store.remember(text, kind=kind)

    def forget(self, query: str) -> int:
        if self.memory_store is None:
            raise AgentSetupError("Long-term memory is disabled (use --memory).")
        return self.memory_store.forget(query)

    def memories(self, limit: int = 50):
        if self.memory_store is None:
            return []
        return self.memory_store.list(limit=limit)

    def new_session(self) -> str:
        self.clear()
        model_id = str(self.model.id) if self.model is not None else ""
        self.session_id = SessionStore.generate_id(model_id)
        if self._persist:
            self._save_session()
        return self.session_id

    def load_skill(self, name: str, args: str = "") -> AgentResult:
        """Load a SKILL.md package and ask the agent to follow it."""
        if not self._loaded:
            self.load()
        assert self.registry is not None

        skill = self.registry.get_agent_skill(name)
        if skill is None:
            available = (
                ", ".join(item.name for item in self.registry.list_agent_skills()) or "(none)"
            )
            raise AgentSetupError(f"Unknown skill '{name}'. Available skills: {available}")

        body = self.registry.load_agent_skill(name)
        prompt = (
            f"Use the '{name}' skill to handle the user's request.\n\n"
            f"# Skill instructions\n\n{body}\n\n"
            f"# User request\n\n{args or 'Follow the skill instructions above.'}"
        )
        return self.ask(prompt)

    def clear(self) -> None:
        self.history.clear()
        self.summary = ""
        self._last_messages = []
        if self.agent is not None:
            self.agent._session_approvals.clear()

    def set_tool_mode(self, mode: str) -> None:
        if self.agent is None:
            raise AgentSetupError("Agent runtime is not initialized")
        try:
            normalized = ToolMode(mode)
        except ValueError as exc:
            raise AgentSetupError("Tool mode must be auto, native, prompt, or off") from exc
        self.options.tool_mode = normalized.value
        self.agent.config.tool_mode = normalized.value

    def set_verbose(self, verbose: bool) -> None:
        self.options.verbose = verbose
        if self.agent is not None:
            self.agent.config.verbose = verbose

    def set_read_only(self, read_only: bool) -> None:
        self.options.read_only = read_only
        if self.agent is not None:
            self.agent.sandbox.config.read_only = read_only

    def set_network(self, allowed: bool) -> None:
        self.options.network = allowed
        if self.agent is not None:
            self.agent.sandbox.config.network_allowed = allowed

    def close(self) -> None:
        self._save_session()
        if self.registry is not None:
            self.registry.close()

    # ── Rendering ──────────────────────────────────────────

    def _render_event(self, event: AgentEvent) -> None:
        verbose = self.options.verbose

        if event.type == "tool_call":
            tool = event.data.get("tool", "")
            args = json.dumps(event.data.get("arguments", {}), ensure_ascii=False)
            if len(args) > 160:
                args = args[:157] + "..."
            console.print(f"[dim]  ⚙ step {event.step}:[/] [bold]{tool}[/]({args})")
        elif event.type == "tool_result":
            success = event.data.get("success", False)
            icon = "[green]✓[/]" if success else "[red]✗[/]"
            if verbose:
                text = event.data.get("output") or event.data.get("error") or ""
                preview = _preview(text, 500)
                console.print(f"  {icon} [dim]{preview}[/]")
            else:
                console.print(f"  {icon}")
        elif event.type == "parse_error":
            if verbose:
                console.print("[yellow]  ⚠ malformed tool call — retrying[/]")
        elif event.type == "compaction":
            method = event.data.get("method", "")
            before = event.data.get("before_tokens", 0)
            after = event.data.get("after_tokens", 0)
            if verbose:
                console.print(
                    f"[dim]  ⚡ compacted context ({method}): {before} → {after} tokens[/]"
                )
            else:
                console.print("[dim]  ⚡ context compacted[/]")

    def render_result(self, result: AgentResult) -> None:
        console.print()
        if result.response:
            console.print(
                Panel(
                    Markdown(result.response)
                    if _looks_like_markdown(result.response)
                    else result.response,
                    title="Response",
                    border_style="green" if result.success else "yellow",
                )
            )
        if self.options.verbose and result.steps:
            table = Table(show_header=True, header_style="bold", box=None)
            table.add_column("#", width=3)
            table.add_column("Tool", width=20)
            table.add_column("Status", width=10)
            table.add_column("Result", width=60)
            for step in result.steps:
                if not step.tool_name and not step.thought:
                    continue
                outcome = ""
                if step.tool_result:
                    outcome = (
                        step.tool_result.output
                        if step.tool_result.success
                        else step.tool_result.error
                    )
                table.add_row(
                    str(step.step_number),
                    step.tool_name or "(answer)",
                    step.status.value,
                    _preview(outcome, 80),
                )
            console.print(table)
        if result.tools_used:
            console.print(f"[dim]Tools used: {', '.join(result.tools_used)}[/]")
        console.print(f"[dim]{result.duration_s:.1f}s · {result.total_steps} step(s)[/]")


# ── One-shot helper ────────────────────────────────────────


def run_agent_once(prompt: str, options: AgentOptions | None = None) -> AgentResult:
    """Load a model, run one prompt, render the result, and clean up."""
    options = options or AgentOptions()
    runtime = AgentRuntime(options)
    try:
        result = runtime.load().ask(prompt)
        if options.json_output:
            typer.echo(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
        else:
            runtime.render_result(result)
        return result
    finally:
        runtime.close()


# ── Interactive REPL ───────────────────────────────────────


def run_interactive(options: AgentOptions | None = None) -> None:
    """Run a Claude-Code-style interactive agent session."""
    options = options or AgentOptions()
    runtime = AgentRuntime(options)
    try:
        runtime.load()
    except AgentSetupError as exc:
        console.print(f"[red]{exc}[/]")
        runtime.close()
        raise typer.Exit(code=1)

    assert runtime.registry is not None
    console.print()
    console.print(
        Panel(
            "[bold]Polymind Agent[/]\n"
            "[dim]Tools are enabled. Type a request, or /help for commands.[/]",
            border_style="cyan",
        )
    )
    _print_slash_hint(runtime)

    try:
        while True:
            try:
                line = console.input("[bold cyan]you ›[/] ").strip()
            except (EOFError, KeyboardInterrupt):
                console.print()
                break

            if not line:
                continue

            if line.startswith("/"):
                should_continue = _handle_slash(runtime, line)
                if not should_continue:
                    break
                continue

            try:
                result = runtime.ask(line)
            except KeyboardInterrupt:
                console.print("\n[yellow]Interrupted.[/]")
                continue
            except Exception as exc:  # noqa: BLE001 - keep the session alive
                console.print(f"[red]Error: {exc}[/]")
                continue

            if options.json_output:
                typer.echo(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
            else:
                runtime.render_result(result)
    finally:
        runtime.close()
        console.print("[dim]Session closed.[/]")


def _handle_slash(runtime: AgentRuntime, line: str) -> bool:
    """Handle a slash command. Returns False when the session should exit."""
    parts = line[1:].split(maxsplit=1)
    command = parts[0].lower() if parts else ""
    argument = parts[1].strip() if len(parts) > 1 else ""
    registry = runtime.registry
    assert registry is not None

    if command in ("exit", "quit", "q"):
        return False

    if command in ("help", "?"):
        _print_slash_help()
        return True

    if command == "clear":
        runtime.clear()
        console.print("[dim]Conversation history cleared.[/]")
        return True

    if command == "new":
        session_id = runtime.new_session()
        console.print(f"[green]Started new session:[/] {session_id}")
        return True

    if command == "memory":
        if runtime.memory_store is not None and argument:
            records = runtime.memory_store.search(argument)
        else:
            records = runtime.memories()
        if not records:
            console.print("[yellow]No long-term memories stored.[/]")
            console.print("[dim]Save one with: /remember <text>[/]")
            return True
        table = Table(show_header=True, header_style="bold")
        table.add_column("ID", style="cyan", width=12)
        table.add_column("Kind", width=11)
        table.add_column("Memory", width=80)
        for record in records[:25]:
            table.add_row(record.id, record.kind, _preview(record.text, 100))
        console.print(table)
        console.print("[dim]Use /remember <text> or /forget <id|text>.[/]")
        return True

    if command == "remember":
        if not argument:
            console.print("[yellow]Usage: /remember <fact or preference>[/]")
            return True
        try:
            record, created = runtime.remember(argument)
        except (AgentSetupError, ValueError) as exc:
            console.print(f"[red]{exc}[/]")
            return True
        action = "Saved" if created else "Updated"
        console.print(f"[green]{action} memory[/] [dim]({record.id})[/]")
        return True

    if command == "forget":
        if not argument:
            console.print("[yellow]Usage: /forget <id or text>[/]")
            return True
        try:
            removed = runtime.forget(argument)
        except AgentSetupError as exc:
            console.print(f"[red]{exc}[/]")
            return True
        if removed:
            console.print(f"[green]Forgot {removed} memory record(s).[/]")
        else:
            console.print("[yellow]No matching memory found.[/]")
        return True

    if command == "compact":
        outcome = runtime.compact()
        if outcome is None:
            console.print("[yellow]Nothing to compact yet.[/]")
        elif outcome.compacted:
            console.print(
                f"[green]Compacted ({outcome.method}):[/] "
                f"{outcome.before_tokens} → {outcome.after_tokens} tokens, "
                f"{outcome.observations_stubbed} observation(s) stubbed"
            )
            if outcome.error:
                console.print(f"[yellow]Summary fallback: {outcome.error}[/]")
        else:
            console.print("[dim]Context is already compact.[/]")
        return True

    if command == "session":
        turns = len(runtime.history) // 2
        session = runtime.session_id or "(not persisted)"
        console.print(f"[bold]Session:[/] {session}")
        console.print(
            f"[dim]Turns: {turns} · summary: {len(runtime.summary)} chars · "
            f"memory notes: {len(runtime.memories())}[/]"
        )
        return True

    if command == "tools":
        manifests = registry.list_enabled()
        table = Table(show_header=True, header_style="bold")
        table.add_column("Tool", style="cyan", width=24)
        table.add_column("Source", width=10)
        table.add_column("Description", width=60)
        for manifest in manifests:
            table.add_row(
                manifest.name,
                manifest.source.value,
                _preview(manifest.description, 60),
            )
        console.print(table)
        return True

    if command == "skills":
        skills = registry.list_agent_skills()
        if not skills:
            console.print("[yellow]No SKILL.md packages discovered.[/]")
            console.print("[dim]Add one under .agents/skills/<name>/SKILL.md.[/]")
        else:
            table = Table(show_header=True, header_style="bold")
            table.add_column("Skill", style="cyan", width=20)
            table.add_column("Source", width=10)
            table.add_column("Description", width=70)
            for skill in skills:
                table.add_row(skill.name, skill.source, _preview(skill.description, 70))
            console.print(table)
            console.print("[dim]Load one with: /skill <name> [request][/]")
        return True

    if command == "mcp":
        servers = _mcp_status(registry)
        if not servers:
            console.print("[yellow]No MCP servers configured.[/]")
        else:
            table = Table(show_header=True, header_style="bold")
            table.add_column("Server", style="cyan")
            table.add_column("Transport")
            table.add_column("Tools", justify="right")
            table.add_column("Status")
            for name, transport, count, status in servers:
                table.add_row(name, transport, str(count), status)
            console.print(table)
        return True

    if command == "skill":
        if not argument:
            console.print("[yellow]Usage: /skill <name> [request][/]")
            return True
        name, _, request = argument.partition(" ")
        _run_skill(runtime, name, request.strip(), json_output=runtime.options.json_output)
        return True

    if command == "mode":
        try:
            runtime.set_tool_mode(argument or "auto")
            console.print(
                f"[green]Tool mode: {runtime.agent.config.tool_mode if runtime.agent else argument}[/]"
            )
        except AgentSetupError as exc:
            console.print(f"[red]{exc}[/]")
        return True

    if command == "steps":
        if runtime.agent is None:
            return True
        try:
            value = int(argument)
        except ValueError:
            console.print(f"[dim]Current max steps: {runtime.agent.config.max_steps}[/]")
            return True
        runtime.agent.config.max_steps = max(1, value)
        console.print(f"[green]Max steps: {runtime.agent.config.max_steps}[/]")
        return True

    if command == "verbose":
        runtime.set_verbose(not runtime.options.verbose)
        console.print(f"[green]Verbose: {'on' if runtime.options.verbose else 'off'}[/]")
        return True

    if command == "read-only":
        runtime.set_read_only(not runtime.options.read_only)
        console.print(f"[green]Read-only: {'on' if runtime.options.read_only else 'off'}[/]")
        return True

    if command == "network":
        runtime.set_network(not bool(runtime.options.network))
        console.print(f"[green]Network: {'on' if runtime.options.network else 'off'}[/]")
        return True

    if command == "approve":
        runtime.approvals.approve_all = not runtime.approvals.approve_all
        console.print(f"[green]Auto-approve: {'on' if runtime.approvals.approve_all else 'off'}[/]")
        return True

    if command == "history":
        for message in runtime.history:
            console.print(f"[bold]{message['role']}:[/] {_preview(message['content'], 300)}")
        return True

    # Any other /name is treated as a skill name (/brag ...).
    if registry.get_agent_skill(command):
        _run_skill(
            runtime,
            command,
            argument,
            json_output=runtime.options.json_output,
        )
        return True

    console.print(f"[red]Unknown command: /{command}[/] [dim](try /help)[/]")
    return True


def _run_skill(
    runtime: AgentRuntime,
    name: str,
    request: str,
    *,
    json_output: bool = False,
) -> None:
    try:
        result = runtime.load_skill(name, request)
    except AgentSetupError as exc:
        console.print(f"[red]{exc}[/]")
        return
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/]")
        return
    if json_output:
        typer.echo(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        runtime.render_result(result)


def _print_slash_hint(runtime: AgentRuntime) -> None:
    assert runtime.registry is not None
    skills = runtime.registry.list_agent_skills()
    if skills:
        names = ", ".join(f"/{skill.name}" for skill in skills[:6])
        console.print(f"[dim]Skills: {names}[/]")
    if runtime.memory_store is not None and len(runtime.memory_store):
        console.print(f"[dim]Memory: {len(runtime.memory_store)} saved note(s)[/]")
    console.print("[dim]Try /help, /tools, /skills, /memory, /compact, /approve[/]\n")


def _print_slash_help() -> None:
    table = Table(show_header=True, header_style="bold", title="Agent commands")
    table.add_column("Command", style="cyan", width=22)
    table.add_column("Description", width=60)
    rows = [
        ("/help", "Show this help"),
        ("/tools", "List enabled tools"),
        ("/skills", "List SKILL.md packages"),
        ("/mcp", "Show MCP servers and tool counts"),
        ("/skill <name> [req]", "Load a skill and run it"),
        ("/<skill> [req]", "Shorthand for /skill"),
        ("/mode auto|native|prompt|off", "Choose tool-call mode"),
        ("/steps <n>", "Set maximum agent steps"),
        ("/approve", "Toggle auto-approval"),
        ("/read-only", "Toggle filesystem read-only mode"),
        ("/network", "Toggle network access"),
        ("/verbose", "Toggle verbose tool output"),
        ("/history", "Show conversation history"),
        ("/compact", "Summarize old turns and reclaim context"),
        ("/memory [query]", "List or search long-term memory"),
        ("/remember <text>", "Save a fact or preference"),
        ("/forget <id|text>", "Delete a memory record"),
        ("/session", "Show the current session"),
        ("/new", "Start a fresh session"),
        ("/clear", "Clear the conversation (keep memory)"),
        ("/exit", "End the session"),
    ]
    for command, description in rows:
        table.add_row(command, description)
    console.print(table)


# ── Model / sandbox helpers ────────────────────────────────


def _select_model(model_id: str) -> InstalledModel:
    models = ModelRegistry().load()
    if not models:
        raise AgentSetupError("No models installed. Run: polymind model download <repo>")

    if not model_id:
        return models[0]

    selected = next((model for model in models if str(model.id) == model_id), None)
    if selected is None:
        selected = next((model for model in models if model.filename == model_id), None)
    if selected is None:
        selected = next((model for model in models if model.repo_id == model_id), None)
    if selected is None:
        raise AgentSetupError(f"Model not found: {model_id}")
    return selected


def _load_llama(model: InstalledModel, *, quiet: bool = False):
    model_path = Path(model.local_path)
    if not model_path.exists():
        raise AgentSetupError(f"Model file does not exist: {model_path}")

    try:
        from llama_cpp import Llama
    except ImportError as exc:  # pragma: no cover - dependency is optional at runtime
        raise AgentSetupError("llama-cpp-python is not installed. Run: uv sync") from exc

    config = load_runtime_config(str(model.id))
    if config is None:
        config = default_runtime_config(
            str(model.id),
            model_size_bytes=model.size_bytes,
        )
        if not quiet:
            console.print(
                "[yellow]No optimized runtime config found. "
                f"Using defaults (run: polymind runtime optimize -m {model.id}).[/]"
            )

    # Agent sessions need room for tool descriptions and observations.
    context_size = max(2048, int(config.context_size))
    kwargs = {
        "model_path": str(model_path),
        "n_gpu_layers": config.gpu_layers,
        "n_threads": config.threads,
        "n_ctx": context_size,
        "n_batch": config.batch_size,
        "verbose": False,
    }

    if not quiet:
        console.print("[dim]Loading model...[/]")
    try:
        return Llama(**kwargs)
    except Exception as exc:  # noqa: BLE001 - GPU fallback is expected
        if not quiet:
            console.print(f"[yellow]GPU load failed ({exc}); falling back to CPU.[/]")
        kwargs["n_gpu_layers"] = 0
        try:
            return Llama(**kwargs)
        except Exception as cpu_exc:  # noqa: BLE001 - report a clean setup error
            raise AgentSetupError(f"Failed to load model {model.filename}: {cpu_exc}") from cpu_exc


def _mcp_status(registry: SkillRegistry) -> list[tuple[str, str, int, str]]:
    from polymind.core.skills.mcp_client import load_mcp_servers

    servers = load_mcp_servers()
    if not servers:
        return []

    rows: list[tuple[str, str, int, str]] = []
    for name, cfg in servers.items():
        transport = str(cfg.get("transport") or ("http" if cfg.get("url") else "stdio"))
        tools = [
            manifest
            for manifest in registry.list_skills()
            if manifest.source_detail == f"mcp:{name}"
        ]
        enabled = cfg.get("enabled", True)
        if not enabled:
            status = "[dim]disabled[/]"
        elif tools:
            status = "[green]connected[/]"
        else:
            status = "[yellow]no tools[/]"
        rows.append((name, transport, len(tools), status))
    return rows


def _preview(text: Any, limit: int) -> str:
    value = str(text or "").replace("\n", " ").strip()
    if len(value) > limit:
        value = value[: limit - 1] + "…"
    return value


def _looks_like_markdown(text: str) -> bool:
    markers = ("```", "## ", "- ", "* ", "1. ", "|", "**")
    return any(marker in text for marker in markers)


def sandbox_summary(enforcer: SandboxEnforcer) -> str:
    """Human-readable sandbox state (used by diagnostics)."""
    config = enforcer.config
    roots = ", ".join(config.allowed_dirs) if config.allowed_dirs else "(none)"
    return (
        f"policy={config.policy.value}, read_only={config.read_only}, "
        f"network={config.network_allowed}, dirs=[{roots}], "
        f"cwd={os.getcwd()}"
    )
