"""Skills CLI — manage and use skills with local LLMs."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

app = typer.Typer(help="Manage and use skills (tools) with local LLMs.")
console = Console()


@app.command("list")
def list_skills(
    source: str = typer.Option("", "--source", "-s", help="Filter by source: builtin, user, mcp"),
    all: bool = typer.Option(False, "--all", "-a", help="Show disabled skills too"),
) -> None:
    """List all available skills."""
    from polymind.core.skills.registry import SkillRegistry
    from polymind.core.skills.types import SkillSource

    registry = SkillRegistry()
    registry.discover()

    if all:
        manifests = registry.list_skills()
    else:
        manifests = registry.list_enabled()

    if source:
        try:
            src = SkillSource(source)
            manifests = [m for m in manifests if m.source == src]
        except ValueError:
            console.print(f"[red]Unknown source '{source}'. Use: builtin, user, mcp[/]")
            raise typer.Exit(code=1)

    if not manifests:
        console.print("[yellow]No skills available.[/]")
        return

    table = Table(show_header=True, header_style="bold")
    table.add_column("Name", style="cyan", width=20)
    table.add_column("Status", width=10)
    table.add_column("Source", width=10)
    table.add_column("Description", width=45)
    table.add_column("Permissions", width=18)
    table.add_column("Approval", width=10)

    for m in manifests:
        status_icon = "✓" if m.status.value == "enabled" else "✗"
        status_style = "green" if m.status.value == "enabled" else "dim"
        perms = ", ".join(p.value for p in m.permissions) or "—"
        approval = "⚠️ Yes" if m.requires_approval else "No"
        desc = m.description[:45] + "…" if len(m.description) > 45 else m.description

        table.add_row(
            m.name,
            f"[{status_style}]{status_icon} {m.status.value}[/]",
            m.source.value,
            desc,
            perms,
            approval,
        )

    console.print(table)
    total = len(registry.list_skills())
    enabled = len(registry.list_enabled())
    console.print(f"\n[dim]{enabled}/{total} tool skill(s) enabled[/]")

    agent_skills = registry.list_agent_skills()
    if agent_skills:
        names = ", ".join(skill.name for skill in agent_skills)
        console.print(f"[dim]SKILL.md packages: {names} (see: polymind skills agents)[/]")


@app.command("show")
def show_skill(name: str = typer.Argument(help="Skill name")) -> None:
    """Show detailed information about a skill."""
    from polymind.core.skills.registry import SkillRegistry

    registry = SkillRegistry()
    registry.discover()

    manifest = registry.get_manifest(name)
    if manifest is None:
        skill = registry.get_agent_skill(name)
        if skill is None:
            console.print(f"[red]Skill '{name}' not found.[/]")
            raise typer.Exit(code=1)
        body = registry.load_agent_skill(name)
        console.print(
            Panel(
                f"[bold]Name:[/] {skill.name}\n"
                f"[bold]Source:[/] {skill.source}\n"
                f"[bold]Directory:[/] {skill.directory}\n\n{body}",
                title=f"SKILL.md: {skill.name}",
                border_style="cyan",
            )
        )
        return

    status_color = "green" if manifest.status.value == "enabled" else "red"

    lines = [
        f"[bold]Name:[/] {manifest.name}",
        f"[bold]Status:[/] [{status_color}]{manifest.status.value}[/]",
        f"[bold]Source:[/] {manifest.source.value}"
        + (f" ({manifest.source_detail})" if manifest.source_detail else ""),
        f"[bold]Version:[/] {manifest.version}",
        f"[bold]Author:[/] {manifest.author}",
        f"[bold]Description:[/] {manifest.description}",
        "",
        "[bold]Permissions:[/]",
    ]
    for p in manifest.permissions:
        lines.append(f"  • {p.value}")

    lines.append("")
    lines.append("[bold]Parameters:[/]")
    for p in manifest.params:
        req = "(required)" if p.required else f"(optional, default={p.default})"
        lines.append(f"  • {p.name} ({p.type}) {req}: {p.description}")
        if p.enum:
            lines.append(f"    Allowed: {', '.join(p.enum)}")

    if manifest.examples:
        lines.append("")
        lines.append("[bold]Examples:[/]")
        for ex in manifest.examples:
            lines.append(f"  {ex}")

    lines.append("")
    lines.append(f"[bold]Timeout:[/] {manifest.timeout_seconds}s")
    lines.append(f"[bold]Requires approval:[/] {'Yes' if manifest.requires_approval else 'No'}")

    console.print(Panel("\n".join(lines), title=f"Skill: {manifest.name}", border_style="cyan"))


@app.command("status")
def skill_status() -> None:
    """Show status of all skills — installed, enabled, source, and health."""
    from polymind.core.skills.registry import SkillRegistry
    from polymind.core.skills.types import SkillSource

    registry = SkillRegistry()
    registry.discover()

    all_manifests = registry.list_skills()
    enabled = registry.list_enabled()
    disabled = registry.list_disabled()

    # Summary panel
    builtin = registry.list_by_source(SkillSource.BUILTIN)
    user = registry.list_by_source(SkillSource.USER)
    mcp = registry.list_by_source(SkillSource.MCP)

    summary = Table(show_header=False, box=None, padding=(0, 2))
    summary.add_column("Metric", style="bold")
    summary.add_column("Value")
    summary.add_row("Total skills", str(len(all_manifests)))
    summary.add_row("[green]Enabled[/]", str(len(enabled)))
    summary.add_row("[dim]Disabled[/]", str(len(disabled)))
    summary.add_row("Built-in", str(len(builtin)))
    summary.add_row("User-installed", str(len(user)))
    summary.add_row("MCP servers", str(len(mcp)))

    console.print(Panel(summary, title="Skills Status", border_style="cyan"))

    # Per-source breakdown
    for source_label, source_val in [
        ("Built-in Skills", SkillSource.BUILTIN),
        ("User Skills", SkillSource.USER),
        ("MCP Skills", SkillSource.MCP),
    ]:
        skills = registry.list_by_source(source_val)
        if not skills:
            continue

        table = Table(show_header=True, header_style="bold", box=None)
        table.add_column("Name", style="cyan", width=20)
        table.add_column("Status", width=10)
        table.add_column("Description", width=50)

        for m in skills:
            status_icon = "✓" if m.status.value == "enabled" else "✗"
            status_style = "green" if m.status.value == "enabled" else "dim"
            desc = m.description[:50] + "…" if len(m.description) > 50 else m.description
            table.add_row(
                m.name,
                f"[{status_style}]{status_icon} {m.status.value}[/]",
                desc,
            )

        console.print(Panel(table, title=source_label, border_style="dim"))

    # Check for errors
    error_skills = [m for m in all_manifests if m.status.value == "error"]
    if error_skills:
        console.print("\n[bold red]Skills with errors:[/]")
        for m in error_skills:
            console.print(f"  ✗ {m.name}: {m.source_detail or 'unknown error'}")

    issues = registry.discovery_issues
    if issues:
        console.print("\n[bold yellow]Discovery issues:[/]")
        for issue in issues:
            console.print(f"  • [{issue.source}] {issue.name}: {issue.error}")


@app.command("agents")
def list_agent_skills(
    json_output: bool = typer.Option(False, "--json", help="Emit JSON."),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show discovery issues."),
) -> None:
    """List Claude-style SKILL.md packages discovered from the workspace."""
    from polymind.core.skills.registry import SkillRegistry

    registry = SkillRegistry(include_mcp=False)
    registry.discover()
    skills = registry.list_agent_skills()

    if json_output:
        payload = {
            "skills": [skill.to_dict() for skill in skills],
            "issues": [issue.to_dict() for issue in registry.discovery_issues],
        }
        typer.echo(json.dumps(payload, indent=2))
        return

    if not skills:
        console.print("[yellow]No SKILL.md packages discovered.[/]")
        console.print(
            "[dim]Add one under .agents/skills/<name>/SKILL.md or $POLYMIND_SKILLS_DIR.</]"
        )
    else:
        table = Table(show_header=True, header_style="bold")
        table.add_column("Skill", style="cyan", no_wrap=True)
        table.add_column("Source", no_wrap=True)
        table.add_column("Description", overflow="fold")
        table.add_column("Directory", overflow="fold")
        for skill in skills:
            table.add_row(
                skill.name,
                skill.source,
                skill.description[:60],
                skill.directory,
            )
        console.print(table)
        console.print("[dim]Load from an agent session with: /skill <name> or the `skill` tool.[/]")

    if verbose and registry.discovery_issues:
        console.print("\n[bold yellow]Discovery issues:[/]")
        for issue in registry.discovery_issues:
            console.print(f"  • [{issue.source}] {issue.name}: {issue.error}")


@app.command("enable")
def enable_skill(name: str = typer.Argument(help="Skill name to enable")) -> None:
    """Enable a skill."""
    from polymind.core.skills.registry import SkillRegistry

    registry = SkillRegistry()
    if registry.enable(name, persist=True):
        console.print(f"[green]✓ Enabled skill '{name}'[/]")
    else:
        console.print(f"[red]Skill '{name}' not found.[/]")
        raise typer.Exit(code=1)


@app.command("disable")
def disable_skill(name: str = typer.Argument(help="Skill name to disable")) -> None:
    """Disable a skill."""
    from polymind.core.skills.registry import SkillRegistry

    registry = SkillRegistry()
    if registry.disable(name, persist=True):
        console.print(f"[yellow]✗ Disabled skill '{name}'[/]")
    else:
        console.print(f"[red]Skill '{name}' not found.[/]")
        raise typer.Exit(code=1)


@app.command("test")
def test_skill(
    name: str = typer.Argument(help="Skill name to test"),
    args_json: str = typer.Option("{}", "--args", "-a", help="JSON arguments for the skill"),
) -> None:
    """Test a skill directly (bypasses the agent loop)."""
    from polymind.core.skills.registry import SkillRegistry
    from polymind.core.skills.sandbox import SandboxConfig, SandboxEnforcer

    registry = SkillRegistry()
    registry.discover()

    skill = registry.get(name)
    if skill is None:
        console.print(f"[red]Skill '{name}' not found.[/]")
        raise typer.Exit(code=1)

    try:
        args = json.loads(args_json)
    except json.JSONDecodeError:
        console.print("[red]Invalid JSON in --args[/]")
        raise typer.Exit(code=1)

    enforcer = SandboxEnforcer(SandboxConfig())
    ctx = enforcer.create_context(skill_name=name)

    console.print(f"[dim]Testing skill '{name}' with args: {args}[/]")
    result = skill.execute(ctx, **args)

    if result.success:
        console.print(Panel(result.output, title="Result", border_style="green"))
    else:
        console.print(Panel(result.error, title="Error", border_style="red"))


@app.command("run")
def run_agent(
    prompt: str = typer.Argument(help="Prompt to process with the agent"),
    model_id: str = typer.Option("", "--model", "-m", help="Model ID to use"),
    approve: bool = typer.Option(False, "--approve", help="Auto-approve all tool calls"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show agent reasoning steps"),
    read_only: bool = typer.Option(False, "--read-only", help="Disable write tools"),
    json_output: bool = typer.Option(False, "--json", help="Emit JSON output"),
    memory: bool = typer.Option(
        True,
        "--memory/--no-memory",
        help="Use long-term memory and context compaction.",
    ),
    session: str = typer.Option("", "--session", help="Resume or create a named session."),
    tool_mode: str = typer.Option(
        "",
        "--tool-mode",
        help="Tool-call protocol: auto (default), native, prompt, or off.",
    ),
) -> None:
    """Run the agent loop with skills enabled."""
    from polymind.client.cli.agent_runtime import (
        AgentOptions,
        AgentSetupError,
        run_agent_once,
    )

    if tool_mode:
        from polymind.core.skills.types import ToolMode

        try:
            ToolMode(tool_mode)
        except ValueError:
            console.print("[red]--tool-mode must be auto, native, prompt, or off[/]")
            raise typer.Exit(code=1)

    options = AgentOptions(
        model_id=model_id,
        approve=approve,
        verbose=verbose,
        read_only=read_only,
        json_output=json_output,
        tool_mode=tool_mode,
        memory=memory,
        session_id=session,
        persist_session=bool(session),
    )
    try:
        result = run_agent_once(prompt, options)
    except AgentSetupError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(code=1)

    if not result.success and not json_output:
        raise typer.Exit(code=1)


@app.command("install")
def install_skill(
    path: str = typer.Argument(help="Path to skill .py file or directory"),
) -> None:
    """Install a user skill to .polymind/skills/."""
    from polymind.core.paths import artifact_dir

    source = Path(path)
    if not source.exists():
        console.print(f"[red]Path not found: {path}[/]")
        raise typer.Exit(code=1)

    skills_dir = artifact_dir() / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)

    if source.is_file():
        dest = skills_dir / source.name
        dest.write_text(source.read_text())
    elif source.is_dir():
        import shutil

        yaml_manifests = [
            item for item in source.iterdir() if item.is_file() and item.suffix in (".yaml", ".yml")
        ]
        if yaml_manifests and not (source / "__init__.py").exists():
            # YAML manifests and their handlers must live directly in the
            # skills directory for discovery to load them.
            for child in source.iterdir():
                target = skills_dir / child.name
                if child.is_dir():
                    shutil.copytree(child, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(child, target)
            dest = skills_dir
        else:
            dest = skills_dir / source.name
            shutil.copytree(source, dest, dirs_exist_ok=True)

    console.print(f"[green]Skill installed to {dest}[/]")


# ── MCP sub-commands ────────────────────────────────────

mcp_app = typer.Typer(help="Manage MCP (Model Context Protocol) servers.")
app.add_typer(mcp_app, name="mcp")


@mcp_app.command("add")
def mcp_add(
    name: str = typer.Argument(help="Server name (e.g., 'filesystem')"),
    command: str = typer.Option("", "--command", "-c", help="Command to run (stdio transport)"),
    args: str = typer.Option("[]", "--args", help="JSON array of arguments"),
    env: str = typer.Option("{}", "--env", help="JSON object of environment variables"),
    cwd: str = typer.Option("", "--cwd", help="Working directory for the server"),
    url: str = typer.Option("", "--url", help="Server URL (HTTP/SSE transport)"),
    transport: str = typer.Option(
        "",
        "--transport",
        help="Transport: stdio (default), http, or sse",
    ),
    headers: str = typer.Option("{}", "--headers", help="JSON object of HTTP headers"),
    timeout: int = typer.Option(30, "--timeout", help="Request timeout in seconds"),
    requires_approval: bool = typer.Option(
        False,
        "--requires-approval",
        help="Require user approval before calling this server's tools.",
    ),
) -> None:
    """Add an MCP server (stdio or HTTP/SSE).

    Examples:
        polymind skills mcp add filesystem --command npx \
            --args '["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]'

        polymind skills mcp add remote --url https://example.com/mcp --transport http
    """
    from polymind.core.skills.registry import _load_mcp_config, _save_mcp_config

    try:
        args_list = json.loads(args)
        env_dict = json.loads(env)
        headers_dict = json.loads(headers)
    except json.JSONDecodeError:
        console.print("[red]Invalid JSON in --args, --env, or --headers[/]")
        raise typer.Exit(code=1)

    if not command and not url:
        console.print("[red]Provide either --command (stdio) or --url (HTTP)[/]")
        raise typer.Exit(code=1)

    normalized_transport = transport.lower()
    if normalized_transport not in ("", "stdio", "http", "sse", "streamable-http"):
        console.print("[red]--transport must be stdio, http, or sse[/]")
        raise typer.Exit(code=1)
    if url and normalized_transport == "stdio":
        console.print("[red]--url cannot be used with --transport stdio[/]")
        raise typer.Exit(code=1)
    if not url and normalized_transport in ("http", "sse", "streamable-http"):
        console.print("[red]--transport http/sse requires --url[/]")
        raise typer.Exit(code=1)

    config: dict = {
        "enabled": True,
        "timeout": timeout,
        "requires_approval": requires_approval,
    }
    if url:
        config["url"] = url
        config["transport"] = "sse" if normalized_transport == "sse" else "http"
        if headers_dict:
            config["headers"] = headers_dict
        if command:
            config["command"] = command
    else:
        config["command"] = command
        config["args"] = args_list
        config["transport"] = "stdio"
    if env_dict:
        config["env"] = env_dict
    if cwd:
        config["cwd"] = cwd

    servers = _load_mcp_config()
    servers[name] = config
    _save_mcp_config(servers)
    console.print(f"[green]✓ Added MCP server '{name}'[/]")
    if url:
        console.print(f"[dim]  URL: {url} ({config['transport']})[/]")
    else:
        console.print(f"[dim]  Command: {command} {' '.join(args_list)}[/]")
    console.print("[dim]  Run 'polymind skills mcp list' to see status[/]")


@mcp_app.command("list")
def mcp_list() -> None:
    """List configured MCP servers and their tools."""
    from polymind.core.skills.registry import SkillRegistry, _load_mcp_config
    from polymind.core.skills.types import SkillSource

    servers = _load_mcp_config()
    if not servers:
        console.print("[yellow]No MCP servers configured.[/]")
        console.print(
            "[dim]Add one with: polymind skills mcp add <name> --command <cmd> --args '[...]'[/]"
        )
        return

    registry = SkillRegistry()
    registry.discover()

    for server_name, cfg in servers.items():
        status = "✓ enabled" if cfg.get("enabled", True) else "✗ disabled"
        status_style = "green" if cfg.get("enabled", True) else "dim"
        transport = str(cfg.get("transport") or ("http" if cfg.get("url") else "stdio"))

        console.print(
            f"\n[bold]MCP Server: {server_name}[/] [{status_style}]{status}[/]"
            f" [dim]({transport})[/]"
        )
        if cfg.get("url"):
            console.print(f"  URL: {cfg.get('url')}")
        else:
            console.print(f"  Command: {cfg.get('command', '')} {' '.join(cfg.get('args', []))}")

        mcp_skills = [
            m
            for m in registry.list_skills()
            if m.source == SkillSource.MCP and m.source_detail == f"mcp:{server_name}"
        ]
        if mcp_skills:
            console.print(f"  Tools ({len(mcp_skills)}):")
            for m in mcp_skills:
                status_icon = "✓" if m.status.value == "enabled" else "✗"
                console.print(f"    {status_icon} {m.name}: {m.description[:60]}")
        else:
            console.print("  [dim]No tools discovered (server may not be reachable)[/]")

    registry.close()


@mcp_app.command("tools")
def mcp_tools(
    name: str = typer.Argument(help="MCP server name"),
    json_output: bool = typer.Option(False, "--json", help="Emit JSON."),
) -> None:
    """List tools exposed by one MCP server."""
    from polymind.core.skills.mcp_client import MCPError, MCPManager

    servers = _load_mcp_config_safe()
    if name not in servers:
        console.print(f"[red]MCP server '{name}' not found.[/]")
        raise typer.Exit(code=1)

    manager = MCPManager({name: servers[name]})
    try:
        tools = manager.list_tools(name)
    except MCPError as exc:
        console.print(f"[red]Failed to list tools: {exc}[/]")
        raise typer.Exit(code=1)
    finally:
        manager.close_all()

    if json_output:
        typer.echo(json.dumps(tools, indent=2))
        return

    if not tools:
        console.print("[yellow]Server returned no tools.[/]")
        return

    table = Table(show_header=True, header_style="bold")
    table.add_column("Tool", style="cyan", width=28)
    table.add_column("Description", width=70)
    for tool in tools:
        table.add_row(str(tool.get("name", "")), str(tool.get("description", ""))[:70])
    console.print(table)


@mcp_app.command("enable")
def mcp_enable(name: str = typer.Argument(help="MCP server name")) -> None:
    """Enable a configured MCP server."""
    _set_mcp_enabled(name, True)


@mcp_app.command("disable")
def mcp_disable(name: str = typer.Argument(help="MCP server name")) -> None:
    """Disable a configured MCP server."""
    _set_mcp_enabled(name, False)


def _set_mcp_enabled(name: str, enabled: bool) -> None:
    from polymind.core.skills.registry import _load_mcp_config, _save_mcp_config

    servers = _load_mcp_config()
    if name not in servers:
        console.print(f"[red]MCP server '{name}' not found.[/]")
        raise typer.Exit(code=1)
    servers[name]["enabled"] = enabled
    _save_mcp_config(servers)
    state = "enabled" if enabled else "disabled"
    color = "green" if enabled else "yellow"
    console.print(f"[{color}]MCP server '{name}' {state}.[/]")


def _load_mcp_config_safe() -> dict:
    from polymind.core.skills.registry import _load_mcp_config

    return _load_mcp_config()


@mcp_app.command("remove")
def mcp_remove(name: str = typer.Argument(help="Server name to remove")) -> None:
    """Remove an MCP server."""
    from polymind.core.skills.registry import _load_mcp_config, _save_mcp_config

    servers = _load_mcp_config()
    if name not in servers:
        console.print(f"[red]MCP server '{name}' not found.[/]")
        raise typer.Exit(code=1)

    del servers[name]
    _save_mcp_config(servers)
    console.print(f"[yellow]Removed MCP server '{name}'[/]")


@mcp_app.command("test")
def mcp_test(
    name: str = typer.Argument(help="Server name to test"),
) -> None:
    """Test connection to an MCP server and list its tools."""
    from polymind.core.skills.mcp_client import MCPError, MCPManager

    servers = _load_mcp_config_safe()
    if name not in servers:
        console.print(f"[red]MCP server '{name}' not found.[/]")
        raise typer.Exit(code=1)

    console.print(f"[dim]Connecting to MCP server '{name}'...[/]")
    manager = MCPManager({name: servers[name]})
    try:
        tools = manager.list_tools(name)
    except MCPError as exc:
        console.print(f"[red]✗ Connection failed: {exc}[/]")
        console.print("[dim]  Check the command/URL, and make sure dependencies are installed.[/]")
        raise typer.Exit(code=1)
    finally:
        manager.close_all()

    if tools:
        console.print(f"[green]✓ Connected! Found {len(tools)} tool(s):[/]")
        for tool in tools:
            console.print(f"  • {tool.get('name', '')}: {str(tool.get('description', ''))[:60]}")
    else:
        console.print("[yellow]Connected, but the server returned no tools.[/]")
