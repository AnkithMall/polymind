"""Built-in skill loader — progressive disclosure for SKILL.md packages."""

from __future__ import annotations

from polymind.core.skills.base import Skill
from polymind.core.skills.skills_md import AgentSkillCatalog
from polymind.core.skills.types import (
    Permission,
    SkillContext,
    SkillManifest,
    SkillParam,
    SkillResult,
)


class SkillLoaderSkill(Skill):
    """Load the full instructions (or a supporting file) for a skill."""

    def __init__(self, catalog: AgentSkillCatalog | None = None):
        self._catalog = catalog or AgentSkillCatalog()

    def manifest(self) -> SkillManifest:
        return SkillManifest(
            name="skill",
            description=(
                "Load the full instructions for an available skill. Skills are "
                "instruction packages (SKILL.md). Call this when a task matches "
                "a listed skill, before following its workflow. Optionally load "
                "a supporting file relative to the skill directory."
            ),
            permissions=[Permission.FS_READ],
            params=[
                SkillParam(
                    name="name",
                    type="string",
                    description="Skill name from the available skills list",
                ),
                SkillParam(
                    name="file",
                    type="string",
                    description="Optional supporting file, relative to the skill directory",
                    required=False,
                    default=None,
                ),
            ],
            examples=[
                'skill(name="brag")',
                'skill(name="brag", file="references/step-1-inspect.md")',
            ],
            tags=["skill", "instructions"],
            timeout_seconds=10,
        )

    def execute(self, ctx: SkillContext, **kwargs) -> SkillResult:
        try:
            validated = self.validate_params(**kwargs)
            name = validated["name"]
            relative = validated.get("file")

            skill = self._catalog.get(name)
            if skill is None:
                available = ", ".join(s.name for s in self._catalog.list()) or "(none)"
                return SkillResult(
                    success=False,
                    error=f"Unknown skill: {name}. Available skills: {available}",
                )

            if relative:
                content = self._catalog.load_file(name, relative)
                return SkillResult(
                    success=True,
                    output=(
                        f"# Skill file: {name}/{relative}\n"
                        f"Directory: {skill.directory}\n\n{content}"
                    ),
                    metadata={"skill": name, "file": relative},
                )

            body = self._catalog.load_body(name)
            output = (
                f"# Skill: {skill.name}\n"
                f"{skill.description}\n\n"
                f"Skill directory: {skill.directory}\n"
                f'Supporting files can be loaded with skill(name="{skill.name}", '
                f'file="relative/path").\n\n'
                f"---\n\n{body}"
            )
            encoded = output.encode("utf-8")
            truncated = len(encoded) > ctx.max_output_bytes
            if truncated:
                output = encoded[: ctx.max_output_bytes].decode("utf-8", errors="replace")
            return SkillResult(
                success=True,
                output=output,
                truncated=truncated,
                metadata={"skill": name},
            )
        except Exception as exc:
            return SkillResult(success=False, error=str(exc))
