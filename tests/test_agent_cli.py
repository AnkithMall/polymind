"""CLI integration tests for agent, skills, and MCP commands."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from typer.testing import CliRunner

from polymind.client.cli.app import app
from polymind.core.skills.types import AgentResult

runner = CliRunner()

_ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _plain(text: str) -> str:
    """Strip ANSI styling so help assertions work with and without color."""
    return _ANSI_ESCAPE.sub("", text)


def _fake_result(response: str = "agent response") -> AgentResult:
    return AgentResult(
        response=response,
        total_steps=1,
        tools_used=["read_file"],
        success=True,
    )


class TestTopLevelRegistration:
    def test_agent_help(self):
        result = runner.invoke(app, ["agent", "--help"])
        assert result.exit_code == 0
        output = _plain(result.stdout)
        assert "--tool-mode" in output
        assert "--approve" in output
        assert "--continue" in output
        assert "--no-memory" in output

    def test_skills_help_mentions_agents(self):
        result = runner.invoke(app, ["skills", "--help"])
        assert result.exit_code == 0
        assert "agents" in result.stdout


class TestRuntimeOptions:
    def test_json_output_implies_quiet(self):
        from polymind.client.cli.agent_runtime import AgentOptions, AgentRuntime

        options = AgentOptions(json_output=True)
        AgentRuntime(options)
        assert options.quiet is True


class TestAgentCommand:
    def test_one_shot_json(self, monkeypatch):
        captured = {}

        def fake_run(prompt, options):
            captured["prompt"] = prompt
            captured["options"] = options
            return _fake_result()

        monkeypatch.setattr(
            "polymind.client.cli.commands.agent.run_agent_once",
            fake_run,
        )
        result = runner.invoke(
            app,
            ["agent", "hello", "--json", "--tool-mode", "prompt", "--max-steps", "3"],
        )
        assert result.exit_code == 0
        assert captured["prompt"] == "hello"
        assert captured["options"].tool_mode == "prompt"
        assert captured["options"].max_steps == 3
        assert captured["options"].persist_session is False

    def test_session_options_are_forwarded(self, monkeypatch):
        captured = {}

        def fake_run(prompt, options):
            captured["options"] = options
            return _fake_result()

        monkeypatch.setattr(
            "polymind.client.cli.commands.agent.run_agent_once",
            fake_run,
        )
        result = runner.invoke(
            app,
            ["agent", "hi", "--session", "work", "--no-memory"],
        )
        assert result.exit_code == 0
        options = captured["options"]
        assert options.session_id == "work"
        assert options.persist_session is True
        assert options.memory is False

        result = runner.invoke(
            app,
            ["agent", "hi", "--continue", "--no-persist"],
        )
        assert result.exit_code == 0
        assert captured["options"].continue_session is True
        assert captured["options"].persist_session is False

        result = runner.invoke(
            app,
            ["agent", "hi", "--session", "work", "--no-persist"],
        )
        assert result.exit_code == 0
        assert captured["options"].session_id == "work"
        assert captured["options"].persist_session is False

    def test_invalid_tool_mode(self):
        result = runner.invoke(app, ["agent", "hello", "--tool-mode", "bogus"])
        assert result.exit_code == 1
        assert "tool-mode" in result.stdout

    def test_failed_result_exits_nonzero(self, monkeypatch):
        def fake_run(prompt, options):
            return AgentResult(response="failed", success=False, error="Max steps reached")

        monkeypatch.setattr(
            "polymind.client.cli.commands.agent.run_agent_once",
            fake_run,
        )
        result = runner.invoke(app, ["agent", "hello"])
        assert result.exit_code == 1


class TestSkillsRunCommand:
    def test_skills_run_delegates(self, monkeypatch):
        captured = {}

        def fake_run(prompt, options):
            captured["prompt"] = prompt
            captured["model"] = options.model_id
            return _fake_result("from skills run")

        monkeypatch.setattr(
            "polymind.client.cli.agent_runtime.run_agent_once",
            fake_run,
        )
        result = runner.invoke(app, ["skills", "run", "do it", "-m", "2"])
        assert result.exit_code == 0
        assert captured["prompt"] == "do it"
        assert captured["model"] == "2"


class TestRuntimeAgentFlag:
    def test_runtime_run_agent_delegates(self, monkeypatch):
        captured = {}

        def fake_run(prompt, options):
            captured["prompt"] = prompt
            captured["model"] = options.model_id
            return _fake_result("from runtime")

        monkeypatch.setattr(
            "polymind.client.cli.agent_runtime.run_agent_once",
            fake_run,
        )
        result = runner.invoke(
            app,
            ["runtime", "run", "-m", "1", "--agent", "--prompt", "hi"],
        )
        assert result.exit_code == 0
        assert captured["prompt"] == "hi"
        assert captured["model"] == "1"


class TestSkillsAgentsCommand:
    def test_discovers_skill_md(self, tmp_path, monkeypatch):
        directory = tmp_path / ".agents" / "skills" / "demo"
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text(
            "---\nname: demo\ndescription: A demo skill\n---\n\n# Demo\n"
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")

        result = runner.invoke(app, ["skills", "agents"])
        assert result.exit_code == 0
        assert "demo" in result.stdout
        assert "A demo skill" in result.stdout

    def test_agents_json(self, tmp_path, monkeypatch):
        directory = tmp_path / ".agents" / "skills" / "demo"
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text(
            "---\nname: demo\ndescription: A demo skill\n---\n\nbody\n"
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")

        result = runner.invoke(app, ["skills", "agents", "--json"])
        assert result.exit_code == 0
        payload = json.loads(result.stdout)
        assert payload["skills"][0]["name"] == "demo"


class TestSkillsInstallCommand:
    def test_install_yaml_skill_directory(self, tmp_path, monkeypatch):
        monkeypatch.setenv("POLYMIND_ARTIFACT_DIR", str(tmp_path))
        source = tmp_path / "echo-skill"
        source.mkdir()
        (source / "echo_manual.yaml").write_text(
            "name: echo_manual\n"
            "description: Echo text.\n"
            "handler: echo_handler.py\n"
            "params:\n"
            "  - name: text\n"
            "    type: string\n"
            "    required: true\n"
        )
        (source / "echo_handler.py").write_text(
            "def execute(ctx, **kwargs):\n"
            "    from polymind.core.skills.types import SkillResult\n"
            "    return SkillResult(success=True, output=str(kwargs.get('text', '')))\n"
        )

        result = runner.invoke(app, ["skills", "install", str(source)])
        assert result.exit_code == 0, result.stdout
        assert (tmp_path / "skills" / "echo_manual.yaml").exists()
        assert (tmp_path / "skills" / "echo_handler.py").exists()
        assert not (tmp_path / "skills" / "echo-skill").exists()

        result = runner.invoke(
            app,
            ["skills", "test", "echo_manual", "--args", '{"text":"installed-ok"}'],
        )
        assert result.exit_code == 0, result.stdout
        assert "installed-ok" in result.stdout


class TestMcpCli:
    def test_add_http_server_and_toggle(self, tmp_path, monkeypatch):
        monkeypatch.setenv("POLYMIND_ARTIFACT_DIR", str(tmp_path))
        monkeypatch.chdir(tmp_path)

        result = runner.invoke(
            app,
            [
                "skills",
                "mcp",
                "add",
                "remote",
                "--url",
                "https://example.com/mcp",
                "--transport",
                "sse",
                "--headers",
                '{"Authorization": "Bearer token"}',
            ],
        )
        assert result.exit_code == 0, result.stdout

        config_path = tmp_path / "mcp_servers.yaml"
        data = yaml.safe_load(config_path.read_text())
        assert data["servers"]["remote"]["url"] == "https://example.com/mcp"
        assert data["servers"]["remote"]["transport"] == "sse"
        assert data["servers"]["remote"]["headers"]["Authorization"] == "Bearer token"

        result = runner.invoke(app, ["skills", "mcp", "disable", "remote"])
        assert result.exit_code == 0
        data = yaml.safe_load(config_path.read_text())
        assert data["servers"]["remote"]["enabled"] is False

        result = runner.invoke(app, ["skills", "mcp", "enable", "remote"])
        assert result.exit_code == 0
        data = yaml.safe_load(config_path.read_text())
        assert data["servers"]["remote"]["enabled"] is True

    def test_add_requires_command_or_url(self, tmp_path, monkeypatch):
        monkeypatch.setenv("POLYMIND_ARTIFACT_DIR", str(tmp_path))
        result = runner.invoke(app, ["skills", "mcp", "add", "empty"])
        assert result.exit_code == 1
        assert "command" in result.stdout.lower() or "url" in result.stdout.lower()
