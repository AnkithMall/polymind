"""The ``polymind agent`` command — one-shot and interactive agent sessions."""

from __future__ import annotations

import typer
from rich.console import Console

from polymind.client.cli.agent_runtime import (
    AgentOptions,
    AgentSetupError,
    run_agent_once,
    run_interactive,
)
from polymind.core.skills.types import ToolMode

console = Console()


def agent(
    prompt: str | None = typer.Argument(
        None,
        help="Prompt to run. Omit for an interactive session.",
    ),
    model: str = typer.Option(
        "",
        "--model",
        "-m",
        help="Model ID, filename, or repository ID (default: first installed model).",
    ),
    tool_mode: str = typer.Option(
        "",
        "--tool-mode",
        help="Tool-call protocol: auto (default), native, prompt, or off.",
    ),
    max_steps: int = typer.Option(
        0,
        "--max-steps",
        help="Maximum agent steps (default: config value).",
    ),
    approve: bool = typer.Option(
        False,
        "--approve",
        "-y",
        help="Auto-approve all tool permissions for this session.",
    ),
    read_only: bool = typer.Option(
        False,
        "--read-only",
        help="Disable filesystem writes, shell, and Python execution.",
    ),
    network: bool | None = typer.Option(
        None,
        "--network/--no-network",
        help="Override network access (default: config value).",
    ),
    no_mcp: bool = typer.Option(
        False,
        "--no-mcp",
        help="Do not connect to configured MCP servers.",
    ),
    memory: bool = typer.Option(
        True,
        "--memory/--no-memory",
        help="Use long-term memory and context compaction.",
    ),
    session: str = typer.Option(
        "",
        "--session",
        help="Resume or create a named session.",
    ),
    continue_session: bool = typer.Option(
        False,
        "--continue",
        help="Resume the most recent session.",
    ),
    no_persist: bool = typer.Option(
        False,
        "--no-persist",
        help="Do not save session state to disk.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Show model thoughts and full tool output.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Emit machine-readable JSON instead of rendered output.",
    ),
    working_dir: str = typer.Option(
        "",
        "--working-dir",
        "-C",
        help="Working directory for tools (default: current directory).",
    ),
) -> None:
    """Run a model as an autonomous agent.

    Works with models that support native function calling *and* models that
    do not: polymind falls back to a text tool-call protocol automatically.

    Examples:

        polymind agent "Summarize README.md"

        polymind agent "Find the bug in src/app.py and fix it" --approve

        polymind agent --model 2 --tool-mode prompt --read-only

        polymind agent   # interactive session with /help, /tools, /skills

        polymind agent --continue   # resume the last session

        polymind agent "List the tests" --no-memory --no-persist
    """
    if tool_mode:
        try:
            ToolMode(tool_mode)
        except ValueError:
            console.print("[red]--tool-mode must be auto, native, prompt, or off[/]")
            raise typer.Exit(code=1)

    persist = not no_persist and (continue_session or bool(session) or prompt is None)
    options = AgentOptions(
        model_id=model,
        working_dir=working_dir,
        tool_mode=tool_mode,
        max_steps=max_steps,
        approve=approve,
        read_only=read_only,
        network=network,
        no_mcp=no_mcp,
        verbose=verbose,
        json_output=json_output,
        memory=memory,
        session_id=session,
        continue_session=continue_session,
        persist_session=persist,
    )

    if prompt is None:
        run_interactive(options)
        return

    try:
        result = run_agent_once(prompt, options)
    except AgentSetupError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1)
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/]")
        raise typer.Exit(code=130)

    if not result.success and not json_output:
        raise typer.Exit(code=1)
