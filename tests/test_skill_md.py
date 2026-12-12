"""Tests for SKILL.md discovery, progressive disclosure, and loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from polymind.core.skills.builtin.skill import SkillLoaderSkill
from polymind.core.skills.registry import SkillRegistry
from polymind.core.skills.sandbox import SandboxConfig, SandboxEnforcer
from polymind.core.skills.skills_md import AgentSkillCatalog, split_frontmatter


def _write_skill(root: Path, name: str, description: str, body: str) -> Path:
    directory = root / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n",
        encoding="utf-8",
    )
    return directory


class TestFrontmatter:
    def test_split(self):
        metadata, body = split_frontmatter(
            "---\nname: demo\ndescription: A demo\n---\n# Heading\n\nText"
        )
        assert metadata["name"] == "demo"
        assert body.startswith("# Heading")

    def test_no_frontmatter(self):
        metadata, body = split_frontmatter("# Heading\n\nText")
        assert metadata == {}
        assert body.startswith("# Heading")

    def test_broken_frontmatter(self):
        metadata, body = split_frontmatter("---\nname: [broken\n---\nbody")
        assert metadata == {}
        assert "body" in body


class TestAgentSkillCatalog:
    def test_discovers_project_skills(self, tmp_path):
        root = tmp_path / ".agents" / "skills"
        directory = _write_skill(root, "demo", "Demo skill", "# Demo\n\nDo the thing.")
        (directory / "references").mkdir()
        (directory / "references" / "extra.md").write_text("extra instructions")

        catalog = AgentSkillCatalog(roots=[root], cwd=tmp_path)
        skills = catalog.list()
        assert [skill.name for skill in skills] == ["demo"]
        assert skills[0].source == "project"
        assert "Do the thing" in catalog.load_body("demo")
        assert catalog.load_file("demo", "references/extra.md") == "extra instructions"

    def test_description_falls_back_to_body(self, tmp_path):
        root = tmp_path / ".agents" / "skills"
        directory = root / "nodesc"
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text("# Title\n\nFirst paragraph description.")
        catalog = AgentSkillCatalog(roots=[root], cwd=tmp_path)
        skill = catalog.get("nodesc")
        assert skill is not None
        assert "First paragraph" in skill.description

    def test_project_overrides_user_dir(self, tmp_path, monkeypatch):
        home = tmp_path / "home"
        project = tmp_path / "project"
        monkeypatch.setattr(Path, "home", lambda: home)
        _write_skill(project / ".agents" / "skills", "same", "project", "project body")
        _write_skill(home / ".polymind" / "skills", "same", "user", "user body")

        catalog = AgentSkillCatalog(cwd=project)
        skill = catalog.get("same")
        assert skill is not None
        assert skill.source == "project"
        assert "project body" in catalog.load_body("same")

    def test_path_traversal_blocked(self, tmp_path):
        root = tmp_path / ".agents" / "skills"
        _write_skill(root, "demo", "Demo", "body")
        (tmp_path / "secret.txt").write_text("secret")
        catalog = AgentSkillCatalog(roots=[root], cwd=tmp_path)
        with pytest.raises(PermissionError):
            catalog.load_file("demo", "../../secret.txt")

    def test_unknown_skill(self, tmp_path):
        catalog = AgentSkillCatalog(roots=[tmp_path / ".agents" / "skills"], cwd=tmp_path)
        with pytest.raises(KeyError):
            catalog.load_body("missing")

    def test_prompt_is_compact(self, tmp_path):
        root = tmp_path / ".agents" / "skills"
        _write_skill(root, "one", "First " + "x" * 400, "body")
        catalog = AgentSkillCatalog(roots=[root], cwd=tmp_path)
        prompt = catalog.to_prompt()
        assert "one:" in prompt
        assert "body" not in prompt
        assert len(prompt) < 500


class TestSkillLoaderTool:
    def test_load_skill_body(self, tmp_path):
        root = tmp_path / ".agents" / "skills"
        _write_skill(root, "demo", "Demo skill", "# Steps\n\n1. Do it")
        catalog = AgentSkillCatalog(roots=[root], cwd=tmp_path)
        skill = SkillLoaderSkill(catalog)
        ctx = SandboxEnforcer(SandboxConfig(allowed_dirs=[str(tmp_path)])).create_context(
            "skill", working_dir=str(tmp_path)
        )

        result = skill.execute(ctx, name="demo")
        assert result.success
        assert "Skill: demo" in result.output
        assert "1. Do it" in result.output

    def test_load_supporting_file(self, tmp_path):
        root = tmp_path / ".agents" / "skills"
        directory = _write_skill(root, "demo", "Demo", "body")
        (directory / "notes.md").write_text("support")
        catalog = AgentSkillCatalog(roots=[root], cwd=tmp_path)
        skill = SkillLoaderSkill(catalog)
        ctx = SandboxEnforcer(SandboxConfig(allowed_dirs=[str(tmp_path)])).create_context(
            "skill", working_dir=str(tmp_path)
        )

        result = skill.execute(ctx, name="demo", file="notes.md")
        assert result.success
        assert "support" in result.output

    def test_unknown_skill_lists_available(self, tmp_path):
        root = tmp_path / ".agents" / "skills"
        _write_skill(root, "known", "Known", "body")
        catalog = AgentSkillCatalog(roots=[root], cwd=tmp_path)
        skill = SkillLoaderSkill(catalog)
        ctx = SandboxEnforcer(SandboxConfig(allowed_dirs=[str(tmp_path)])).create_context(
            "skill", working_dir=str(tmp_path)
        )
        result = skill.execute(ctx, name="missing")
        assert not result.success
        assert "known" in result.error


class TestRegistryAgentSkills:
    def test_registry_discovers_and_loads(self, tmp_path, monkeypatch):
        root = tmp_path / ".agents" / "skills"
        _write_skill(root, "demo", "Demo skill", "demo body")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")

        registry = SkillRegistry(include_mcp=False)
        registry.discover()
        assert [skill.name for skill in registry.list_agent_skills()] == ["demo"]
        assert "demo body" in registry.load_agent_skill("demo")
        assert "skill" in registry.list_names()
        assert "demo:" in registry.agent_skills_prompt()

    def test_skill_tool_is_registered(self):
        registry = SkillRegistry(include_mcp=False)
        registry.discover()
        manifest = registry.get_manifest("skill")
        assert manifest is not None
        assert manifest.source.value == "builtin"
        assert {param.name for param in manifest.params} == {"name", "file"}
