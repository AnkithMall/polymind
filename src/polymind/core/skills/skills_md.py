"""Discovery and loading of Claude-style ``SKILL.md`` instruction packages.

Agent skills use progressive disclosure: the agent prompt only contains each
skill's name and description. The full Markdown body is loaded on demand via
the built-in ``skill`` tool (or a ``/skill-name`` command).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from polymind.core.paths import artifact_dir
from polymind.core.skills.types import AgentSkill, DiscoveryIssue


class AgentSkillCatalog:
    """Discover and load ``SKILL.md`` packages."""

    def __init__(self, roots: list[Path] | None = None, cwd: Path | None = None):
        self.cwd = (cwd or Path.cwd()).expanduser().resolve()
        self.roots = _default_roots(self.cwd) if roots is None else [Path(r) for r in roots]
        self._skills: dict[str, AgentSkill] = {}
        self._bodies: dict[str, str] = {}
        self._issues: list[DiscoveryIssue] = []
        self._discovered = False

    # ── Discovery ───────────────────────────────────────────

    def discover(self, force: bool = False) -> dict[str, AgentSkill]:
        if self._discovered and not force:
            return dict(self._skills)

        self._skills = {}
        self._bodies = {}
        self._issues = []
        seen_roots: set[Path] = set()

        for root in self.roots:
            try:
                resolved_root = root.expanduser().resolve()
            except OSError:
                continue
            if resolved_root in seen_roots:
                continue
            seen_roots.add(resolved_root)
            self._discover_root(resolved_root)

        self._discovered = True
        return dict(self._skills)

    def _discover_root(self, root: Path) -> None:
        if not root.exists() or not root.is_dir():
            return

        # The root may itself be a skill directory.
        if (root / "SKILL.md").is_file():
            self._load_skill_dir(root, root)
            return

        try:
            children = sorted(root.iterdir())
        except OSError as exc:
            self._issues.append(DiscoveryIssue("agent", str(root), str(exc)))
            return

        for child in children:
            if not child.is_dir() or child.name.startswith("."):
                continue
            if (child / "SKILL.md").is_file():
                self._load_skill_dir(child, root)

    def _load_skill_dir(self, directory: Path, root: Path) -> None:
        skill_path = directory / "SKILL.md"
        try:
            text = skill_path.read_text(encoding="utf-8", errors="replace")
            metadata, body = split_frontmatter(text)
            name = str(metadata.get("name") or directory.name).strip()
            description = str(metadata.get("description") or _first_paragraph(body)).strip()
            if not name:
                raise ValueError("skill has no name")
            if name in self._skills:
                # Earlier roots win (project overrides user/global).
                return
            source = _source_for(root, self.cwd)
            skill = AgentSkill(
                name=name,
                description=description,
                directory=str(directory),
                path=str(skill_path),
                source=source,
                metadata=metadata,
            )
            self._skills[name] = skill
            self._bodies[name] = body
        except Exception as exc:
            self._issues.append(DiscoveryIssue("agent", str(skill_path), str(exc)))

    # ── Access ─────────────────────────────────────────────

    @property
    def issues(self) -> list[DiscoveryIssue]:
        self.discover()
        return list(self._issues)

    def list(self) -> list[AgentSkill]:
        self.discover()
        return sorted(self._skills.values(), key=lambda skill: skill.name)

    def get(self, name: str) -> AgentSkill | None:
        self.discover()
        return self._skills.get(name)

    def load_body(self, name: str) -> str:
        """Return the Markdown body for a skill."""
        self.discover()
        skill = self._skills.get(name)
        if skill is None:
            raise KeyError(f"Unknown skill: {name}")
        return self._bodies.get(name, "")

    def load_file(self, name: str, relative_path: str) -> str:
        """Load a supporting file relative to a skill directory."""
        self.discover()
        skill = self._skills.get(name)
        if skill is None:
            raise KeyError(f"Unknown skill: {name}")

        base = Path(skill.directory).resolve()
        candidate = (base / relative_path).expanduser().resolve()
        if not (candidate == base or candidate.is_relative_to(base)):
            raise PermissionError("Skill supporting file must stay inside the skill directory")
        if not candidate.is_file():
            raise FileNotFoundError(f"Skill file not found: {relative_path}")
        return candidate.read_text(encoding="utf-8", errors="replace")

    def to_prompt(self) -> str:
        """Return the compact catalog shown in the system prompt."""
        skills = self.list()
        if not skills:
            return ""
        lines = ["Load a skill before following its instructions:"]
        for skill in skills:
            description = skill.description.replace("\n", " ").strip()
            if len(description) > 240:
                description = description[:237].rstrip() + "..."
            lines.append(f"- {skill.name}: {description}")
        return "\n".join(lines)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Split YAML frontmatter from a SKILL.md body."""
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, text

    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text

    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            end = index
            break
    if end is None:
        return {}, text

    frontmatter = "".join(lines[1:end])
    body = "".join(lines[end + 1 :]).lstrip("\n")
    try:
        metadata = yaml.safe_load(frontmatter) or {}
    except yaml.YAMLError:
        metadata = {}
    if not isinstance(metadata, dict):
        metadata = {}
    return metadata, body


def discover_agent_skills(cwd: Path | None = None) -> AgentSkillCatalog:
    """Convenience factory for the default skill locations."""
    return AgentSkillCatalog(cwd=cwd)


def _first_paragraph(body: str) -> str:
    for block in body.split("\n\n"):
        block = block.strip()
        if not block or block.startswith("#"):
            continue
        return " ".join(block.split())
    return ""


def _default_roots(cwd: Path) -> list[Path]:
    roots: list[Path] = []

    env = os.environ.get("POLYMIND_SKILLS_DIR", "")
    if env:
        roots.extend(Path(part) for part in env.split(os.pathsep) if part.strip())

    roots.extend(
        [
            cwd / ".agents" / "skills",
            cwd / ".polymind" / "skills",
            artifact_dir() / "skills",
            Path.home() / ".polymind" / "skills",
            Path.home() / ".agents" / "skills",
        ]
    )

    deduped: list[Path] = []
    seen: set[Path] = set()
    for root in roots:
        try:
            resolved = root.expanduser().resolve()
        except OSError:
            continue
        if resolved not in seen:
            seen.add(resolved)
            deduped.append(resolved)
    return deduped


def _source_for(root: Path, cwd: Path) -> str:
    try:
        if root == cwd or root.is_relative_to(cwd):
            return "project"
        if root.is_relative_to(Path.home()):
            return "user"
    except OSError:
        pass
    return "custom"
