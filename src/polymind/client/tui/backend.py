"""Backend boundary for the Polymind TUI.

Screens talk to :class:`TuiBackend` only. ``DummyBackend`` provides
deterministic data for layout/action tests, while ``CoreBackend`` calls
the real Polymind services. Long-running methods are synchronous and
are dispatched to worker threads by the UI.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from polymind.core.model.utils import format_size


@dataclass(slots=True)
class ModelItem:
    id: str
    repo_id: str
    filename: str
    size: str
    quantization: str
    status: str
    path: str


@dataclass(slots=True)
class SearchItem:
    repo_id: str
    filename: str
    size: str
    quantization: str
    compatibility: str
    downloaded: bool = False


@dataclass(slots=True)
class RuntimeItem:
    model_id: str
    filename: str
    status: str
    backend: str
    gpu_layers: str
    context: str
    threads: str
    speed: str


@dataclass(slots=True)
class DomainItem:
    id: str
    name: str
    description: str
    kind: str
    suites: int
    questions: int
    aliases: str


@dataclass(slots=True)
class SuiteItem:
    domain_id: str
    suite_id: str
    name: str
    difficulty: str
    questions: int


@dataclass(slots=True)
class ConfidenceItem:
    model_id: str
    domain: str
    score: str
    suites: int
    questions: int


@dataclass(slots=True)
class SkillItem:
    name: str
    status: str
    source: str
    description: str
    permissions: str
    approval: str


@dataclass(slots=True)
class McpItem:
    name: str
    transport: str
    tools: str
    status: str
    target: str


@dataclass(slots=True)
class CheckItem:
    name: str
    ok: bool
    detail: str


@dataclass(slots=True)
class CapabilityItem:
    model_id: str
    domain: str
    score: float
    best_domain: str


@dataclass(slots=True)
class DemoItem:
    domain: str
    status: str
    detail: str


_WRITE_PATH_KEYS = frozenset(
    {"path", "file", "filename", "target", "destination", "output", "directory", "workdir"}
)


def _write_paths_inside(working_dir: str, args: dict[str, Any]) -> bool:
    """Return True when every write target stays inside the agent workspace.

    Approval is inferred from common tool argument names. If a write tool does
    not expose a recognizable target, the caller falls back to asking the user.
    """
    targets = [
        str(value)
        for key, value in args.items()
        if key.lower() in _WRITE_PATH_KEYS and isinstance(value, str) and value.strip()
    ]
    if not targets:
        return False

    try:
        root = Path(working_dir).expanduser().resolve()
    except (OSError, RuntimeError):
        return False

    for target in targets:
        candidate = Path(target).expanduser()
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError):
            return False
        if resolved != root and not resolved.is_relative_to(root):
            return False
    return True


class TuiBackend:
    """Default no-op backend used as the interface for all screens."""

    is_dummy = False

    def __init__(self) -> None:
        self.approval_handler: Any = None

    def set_approval_handler(self, handler: Any) -> None:
        """Install a callback used by agents to request tool approval."""
        self.approval_handler = handler

    # ── Dashboard ───────────────────────────────────────────

    def summary(self) -> dict[str, Any]:
        return {
            "models": 0,
            "hardware": "not created",
            "gpus": 0,
            "runtime": 0,
            "confidence": 0,
            "domains": 0,
            "skills": 0,
            "pipeline_ready": False,
        }

    def doctor(self) -> list[CheckItem]:
        return []

    # ── Models ──────────────────────────────────────────────

    def list_models(self) -> list[ModelItem]:
        return []

    def search_models(
        self,
        query: str,
        limit: int = 20,
        quantization: str = "",
        max_size: str = "",
        author: str = "",
        min_size: str = "",
        sort: str = "downloads",
    ) -> list[SearchItem]:
        return []

    def download_model(self, repo_id: str, filename: str, output: str = "") -> str:
        return "Download is unavailable."

    def delete_model(self, identifier: str) -> str:
        return "Delete is unavailable."

    def scan_models(self, directory: str = "", scan_all: bool = False) -> str:
        return "Scan is unavailable."

    def migrate_models(self, source: str = "") -> str:
        return "Migrate is unavailable."

    # ── Hardware ────────────────────────────────────────────

    def hardware_summary(self) -> str:
        return "No hardware profile."

    def scan_hardware(self) -> str:
        return "Hardware scan is unavailable."

    def validate_hardware(self) -> str:
        return "Hardware validation is unavailable."

    # ── Runtime ─────────────────────────────────────────────

    def runtime_profiles(self) -> list[RuntimeItem]:
        return []

    def runtime_detail(self, model_id: str) -> str:
        return "No runtime profile."

    def validate_runtime(self, model_id: str) -> str:
        return "Runtime validation is unavailable."

    def optimize_runtime(
        self,
        model_id: str = "",
        all_models: bool = False,
        workload: str = "default",
        force: bool = False,
    ) -> str:
        return "Runtime optimization is unavailable."

    def chat(self, model_id: str, prompt: str) -> str:
        return "Chat is unavailable."

    # ── Pipelines ───────────────────────────────────────────

    def pipeline_status(self) -> str:
        return "No pipeline status."

    def pipeline_suggestions(self) -> str:
        return "No pipeline suggestions."

    def run_pipeline(
        self,
        prompt: str,
        roles: dict[str, str] | None = None,
        no_regenerate: bool = False,
    ) -> str:
        return "Pipeline execution is unavailable."

    def run_quick(self, prompt: str, model_id: str = "") -> str:
        return "Quick run is unavailable."

    # ── Confidence ──────────────────────────────────────────

    def confidence_rows(self) -> list[ConfidenceItem]:
        return []

    def confidence_detail(self, model_id: str = "", domain_id: str = "") -> str:
        return "No confidence data."

    def compute_confidence(
        self,
        model_id: str = "",
        domain_id: str = "",
        force: bool = False,
    ) -> str:
        return "Confidence computation is unavailable."

    def reset_confidence(self, model_id: str = "") -> str:
        return "Confidence reset is unavailable."

    # ── Domains, suites, categories ─────────────────────────

    def domains(self) -> list[DomainItem]:
        return []

    def domain_detail(self, domain_id: str) -> str:
        return "No domain data."

    def create_domain(self, domain_id: str, name: str, description: str = "") -> str:
        return "Domain creation is unavailable."

    def update_domain(
        self,
        domain_id: str,
        name: str = "",
        description: str = "",
        aliases: str = "",
    ) -> str:
        return "Domain update is unavailable."

    def delete_domain(self, domain_id: str) -> str:
        return "Domain deletion is unavailable."

    def export_domain(self, domain_id: str, path: str = "") -> str:
        return "Domain export is unavailable."

    def import_domain(self, path: str) -> str:
        return "Domain import is unavailable."

    def suites(self, domain_id: str = "") -> list[SuiteItem]:
        return []

    def suite_detail(self, domain_id: str, suite_id: str) -> str:
        return "No suite data."

    def create_suite(
        self,
        domain_id: str,
        suite_id: str,
        name: str,
        description: str = "",
        difficulty: str = "medium",
    ) -> str:
        return "Suite creation is unavailable."

    def update_suite(
        self,
        domain_id: str,
        suite_id: str,
        name: str = "",
        description: str = "",
        difficulty: str = "",
    ) -> str:
        return "Suite update is unavailable."

    def delete_suite(self, domain_id: str, suite_id: str) -> str:
        return "Suite deletion is unavailable."

    def add_question(
        self,
        domain_id: str,
        suite_id: str,
        question_id: str,
        prompt: str,
        expected: str,
        evaluation: str = "hybrid",
        keywords: str = "",
    ) -> str:
        return "Question creation is unavailable."

    def update_question(
        self,
        domain_id: str,
        suite_id: str,
        question_id: str,
        prompt: str = "",
        expected: str = "",
        evaluation: str = "",
        keywords: str = "",
    ) -> str:
        return "Question update is unavailable."

    def remove_question(self, domain_id: str, suite_id: str, question_id: str) -> str:
        return "Question removal is unavailable."

    def create_category(
        self,
        category_id: str,
        name: str,
        description: str = "",
        aliases: str = "",
    ) -> str:
        return self.create_domain(category_id, name, description)

    def clone_category(self, category_id: str, new_id: str) -> str:
        return "Category clone is unavailable."

    # ── Configuration ───────────────────────────────────────

    def config_overview(self) -> str:
        return "No configuration."

    def config_get(self, key: str) -> str:
        return "Configuration lookup is unavailable."

    def config_set(self, key: str, value: str) -> str:
        return "Configuration update is unavailable."

    def logging_summary(self) -> str:
        return "No logging configuration."

    def logging_set(self, key: str, value: str) -> str:
        return "Logging update is unavailable."

    def pipeline_summary(self) -> str:
        return "No pipeline configuration."

    def pipeline_set(self, key: str, value: str) -> str:
        return "Pipeline update is unavailable."

    # ── Skills and MCP ──────────────────────────────────────

    def skills(self, include_disabled: bool = True, source: str = "") -> list[SkillItem]:
        return []

    def agent_skills(self) -> list[SkillItem]:
        return []

    def skill_detail(self, name: str) -> str:
        return "No skill data."

    def skills_status(self) -> str:
        return "No skills status."

    def toggle_skill(self, name: str, enabled: bool) -> str:
        return "Skill update is unavailable."

    def test_skill(self, name: str, arguments: str = "{}") -> str:
        return "Skill testing is unavailable."

    def install_skill(self, path: str) -> str:
        return "Skill installation is unavailable."

    def mcp_servers(self) -> list[McpItem]:
        return []

    def mcp_tools(self, name: str) -> str:
        return "No MCP tools."

    def mcp_toggle(self, name: str, enabled: bool) -> str:
        return "MCP update is unavailable."

    def mcp_remove(self, name: str) -> str:
        return "MCP removal is unavailable."

    def mcp_add(
        self,
        name: str,
        command: str = "",
        url: str = "",
        transport: str = "",
        args: str = "",
        timeout: int = 30,
        requires_approval: bool = False,
        env: str = "{}",
        headers: str = "{}",
    ) -> str:
        return "MCP add is unavailable."

    # ── Diagnostics ─────────────────────────────────────────

    def demo_rows(self) -> list[DemoItem]:
        return []

    def seed_demo(self, reset: bool = False) -> str:
        return "Demo seed is unavailable."

    def capability_rows(self) -> list[CapabilityItem]:
        return []

    # ── Agent and command runner ────────────────────────────

    def agent_ask(self, prompt: str, options: dict[str, Any] | None = None) -> str:
        return "Agent is unavailable."

    def agent_reset(self) -> str:
        return "Agent reset."

    def run_command(self, command: str) -> str:
        return "Command runner is unavailable."


class DummyBackend(TuiBackend):
    """Deterministic backend used by tests and layout previews."""

    is_dummy = True

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def _record(self, name: str, *args: Any, **kwargs: Any) -> None:
        self.calls.append((name, args, kwargs))

    def summary(self) -> dict[str, Any]:
        return {
            "models": 3,
            "hardware": "available",
            "gpus": 1,
            "runtime": 2,
            "confidence": 2,
            "domains": 12,
            "skills": 9,
            "pipeline_ready": True,
        }

    def doctor(self) -> list[CheckItem]:
        return [
            CheckItem("Artifact directory", True, "/tmp/.polymind"),
            CheckItem("Hardware profile", True, "Demo GPU (1 GPU)"),
            CheckItem("Model registry", True, "3 model(s) registered"),
            CheckItem("Runtime config", False, "Not found"),
            CheckItem("Pipeline readiness", True, "Ready"),
        ]

    def list_models(self) -> list[ModelItem]:
        return [
            ModelItem(
                "1",
                "demo/llama-3",
                "llama-3-Q4_K_M.gguf",
                "4.1 GiB",
                "Q4_K_M",
                "available",
                "/models/llama-3.gguf",
            ),
            ModelItem(
                "2",
                "demo/phi-3",
                "phi-3-Q5_K_M.gguf",
                "2.2 GiB",
                "Q5_K_M",
                "available",
                "/models/phi-3.gguf",
            ),
            ModelItem(
                "3",
                "demo/qwen",
                "qwen-Q8_0.gguf",
                "7.6 GiB",
                "Q8_0",
                "missing",
                "/models/qwen.gguf",
            ),
        ]

    def search_models(
        self,
        query: str,
        limit: int = 20,
        quantization: str = "",
        max_size: str = "",
        author: str = "",
        min_size: str = "",
        sort: str = "downloads",
    ) -> list[SearchItem]:
        self._record("search_models", query, limit, quantization, max_size, author, min_size, sort)
        return [
            SearchItem(
                "demo/llama-3-GGUF", "llama-3-Q4_K_M.gguf", "4.1 GiB", "Q4_K_M", "recommended"
            ),
            SearchItem("demo/phi-3-GGUF", "phi-3-Q4_K_M.gguf", "2.0 GiB", "Q4_K_M", "excellent"),
            SearchItem("demo/qwen-GGUF", "qwen-Q5_K_M.gguf", "4.8 GiB", "Q5_K_M", "usable"),
        ]

    def download_model(self, repo_id: str, filename: str, output: str = "") -> str:
        self._record("download_model", repo_id, filename, output)
        return f"Downloaded {filename} from {repo_id}."

    def delete_model(self, identifier: str) -> str:
        self._record("delete_model", identifier)
        return f"Deleted model {identifier}."

    def scan_models(self, directory: str = "", scan_all: bool = False) -> str:
        self._record("scan_models", directory, scan_all)
        return "Scan complete: 2 added, 1 fixed, 0 duplicates."

    def migrate_models(self, source: str = "") -> str:
        self._record("migrate_models", source)
        return "Migration complete: 2/2 models migrated."

    def hardware_summary(self) -> str:
        return (
            "[bold]System[/bold]\n"
            "  OS: Linux · x86_64\n\n"
            "[bold]CPU[/bold]\n"
            "  Demo CPU · 8 physical / 16 logical cores\n\n"
            "[bold]Memory[/bold]\n"
            "  32.0 GiB\n\n"
            "[bold]GPUs[/bold]\n"
            "  [0] Demo GPU · 8.0 GiB VRAM · cuda\n\n"
            "[bold]llama.cpp[/bold]\n"
            "  available: yes · backends: cuda"
        )

    def scan_hardware(self) -> str:
        return "Hardware profile written to /tmp/.polymind/hardware.yaml"

    def validate_hardware(self) -> str:
        return "Hardware profile is valid.\nSelected GPUs: 0"

    def runtime_profiles(self) -> list[RuntimeItem]:
        return [
            RuntimeItem(
                "1", "llama-3-Q4_K_M.gguf", "ready", "cuda", "32", "4096", "8", "18.4 tok/s"
            ),
            RuntimeItem("2", "phi-3-Q5_K_M.gguf", "stale", "cuda", "24", "2048", "8", "11.9 tok/s"),
        ]

    def runtime_detail(self, model_id: str) -> str:
        self._record("runtime_detail", model_id)
        return f"Runtime profile for model {model_id}\nStatus: ready\nBackend: cuda\nGPU layers: 32"

    def validate_runtime(self, model_id: str) -> str:
        self._record("validate_runtime", model_id)
        return f"Model {model_id}: hardware ok, model ok, status READY."

    def optimize_runtime(
        self,
        model_id: str = "",
        all_models: bool = False,
        workload: str = "default",
        force: bool = False,
    ) -> str:
        self._record("optimize_runtime", model_id, all_models, workload, force)
        return "Optimization complete: wrote 1 runtime profile."

    def chat(self, model_id: str, prompt: str) -> str:
        self._record("chat", model_id, prompt)
        return f"[demo:{model_id}] Echo: {prompt}"

    def pipeline_status(self) -> str:
        return "Pipeline Status\n3 installed models\nConfidence: 2 models scored"

    def pipeline_suggestions(self) -> str:
        return (
            "DECOMPOSER MODEL\n  1. Model 1 llama-3-Q4_K_M.gguf score=82.0\n\n"
            "GENERATOR MODEL\n  1. Model 2 phi-3-Q5_K_M.gguf score=77.0"
        )

    def run_pipeline(
        self,
        prompt: str,
        roles: dict[str, str] | None = None,
        no_regenerate: bool = False,
    ) -> str:
        self._record("run_pipeline", prompt, roles or {}, no_regenerate)
        return f"Pipeline response for: {prompt}\n\nOverall score: 91%"

    def run_quick(self, prompt: str, model_id: str = "") -> str:
        self._record("run_quick", prompt, model_id)
        return f"Quick response ({model_id or 'auto'}): {prompt}"

    def confidence_rows(self) -> list[ConfidenceItem]:
        return [
            ConfidenceItem("1", "coding", "88.5%", 3, 30),
            ConfidenceItem("1", "mathematics", "92.0%", 3, 30),
            ConfidenceItem("2", "coding", "74.0%", 3, 30),
        ]

    def confidence_detail(self, model_id: str = "", domain_id: str = "") -> str:
        self._record("confidence_detail", model_id, domain_id)
        return f"Model {model_id or 'all'} · domain {domain_id or 'all'}\nOverall: 88.5%"

    def compute_confidence(
        self,
        model_id: str = "",
        domain_id: str = "",
        force: bool = False,
    ) -> str:
        self._record("compute_confidence", model_id, domain_id, force)
        return "Computed confidence scores for 1 model and 1 domain."

    def reset_confidence(self, model_id: str = "") -> str:
        self._record("reset_confidence", model_id)
        return f"Reset confidence scores for {model_id or 'all models'}."

    def domains(self) -> list[DomainItem]:
        return [
            DomainItem("math", "Mathematics", "Arithmetic and algebra", "built-in", 3, 30, "maths"),
            DomainItem("coding", "Coding", "Programming tasks", "built-in", 3, 30, "programming"),
            DomainItem("frontend", "Frontend", "UI engineering", "custom", 2, 8, "ui,react"),
        ]

    def domain_detail(self, domain_id: str) -> str:
        self._record("domain_detail", domain_id)
        return f"Domain: {domain_id}\nSuites: 3\nQuestions: 30"

    def create_domain(self, domain_id: str, name: str, description: str = "") -> str:
        self._record("create_domain", domain_id, name, description)
        return f"Created domain: {domain_id}"

    def update_domain(
        self,
        domain_id: str,
        name: str = "",
        description: str = "",
        aliases: str = "",
    ) -> str:
        self._record("update_domain", domain_id, name, description, aliases)
        return f"Updated domain: {domain_id}"

    def delete_domain(self, domain_id: str) -> str:
        self._record("delete_domain", domain_id)
        return f"Deleted domain: {domain_id}"

    def export_domain(self, domain_id: str, path: str = "") -> str:
        self._record("export_domain", domain_id, path)
        return f"Exported {domain_id} to {path or domain_id + '.yaml'}"

    def import_domain(self, path: str) -> str:
        self._record("import_domain", path)
        return f"Imported domain from {path}"

    def suites(self, domain_id: str = "") -> list[SuiteItem]:
        return [
            SuiteItem("math", "math_arithmetic", "Basic Arithmetic", "easy", 10),
            SuiteItem("math", "math_algebra", "Algebra", "medium", 10),
            SuiteItem("coding", "coding_python", "Python Basics", "easy", 10),
        ]

    def suite_detail(self, domain_id: str, suite_id: str) -> str:
        self._record("suite_detail", domain_id, suite_id)
        return f"Suite: {suite_id}\nDomain: {domain_id}\nQuestions: 10"

    def create_suite(
        self,
        domain_id: str,
        suite_id: str,
        name: str,
        description: str = "",
        difficulty: str = "medium",
    ) -> str:
        self._record("create_suite", domain_id, suite_id, name, description, difficulty)
        return f"Created suite: {suite_id}"

    def update_suite(
        self,
        domain_id: str,
        suite_id: str,
        name: str = "",
        description: str = "",
        difficulty: str = "",
    ) -> str:
        self._record("update_suite", domain_id, suite_id, name, description, difficulty)
        return f"Updated suite: {suite_id}"

    def delete_suite(self, domain_id: str, suite_id: str) -> str:
        self._record("delete_suite", domain_id, suite_id)
        return f"Deleted suite: {suite_id}"

    def add_question(
        self,
        domain_id: str,
        suite_id: str,
        question_id: str,
        prompt: str,
        expected: str,
        evaluation: str = "hybrid",
        keywords: str = "",
    ) -> str:
        self._record(
            "add_question", domain_id, suite_id, question_id, prompt, expected, evaluation, keywords
        )
        return f"Added question: {question_id}"

    def update_question(
        self,
        domain_id: str,
        suite_id: str,
        question_id: str,
        prompt: str = "",
        expected: str = "",
        evaluation: str = "",
        keywords: str = "",
    ) -> str:
        self._record(
            "update_question",
            domain_id,
            suite_id,
            question_id,
            prompt,
            expected,
            evaluation,
            keywords,
        )
        return f"Updated question: {question_id}"

    def remove_question(self, domain_id: str, suite_id: str, question_id: str) -> str:
        self._record("remove_question", domain_id, suite_id, question_id)
        return f"Removed question: {question_id}"

    def create_category(
        self,
        category_id: str,
        name: str,
        description: str = "",
        aliases: str = "",
    ) -> str:
        self._record("create_category", category_id, name, description, aliases)
        return f"Created category: {category_id}"

    def clone_category(self, category_id: str, new_id: str) -> str:
        self._record("clone_category", category_id, new_id)
        return f"Cloned {category_id} to {new_id}"

    def config_overview(self) -> str:
        return "Polymind Configuration\n\nArtifact dir: /tmp/.polymind\nModel dir: /tmp/.polymind/models"

    def config_get(self, key: str) -> str:
        self._record("config_get", key)
        return f"{key} = demo-value"

    def config_set(self, key: str, value: str) -> str:
        self._record("config_set", key, value)
        return f"Set {key} = {value}"

    def logging_summary(self) -> str:
        return "Pipeline Logging Configuration\n  Enabled: True\n  Max file size: 5.0 MB"

    def logging_set(self, key: str, value: str) -> str:
        self._record("logging_set", key, value)
        return f"logging.{key} = {value}"

    def pipeline_summary(self) -> str:
        return "Pipeline Configuration\n  max_concurrent: 1\n  timeout_seconds: 120"

    def pipeline_set(self, key: str, value: str) -> str:
        self._record("pipeline_set", key, value)
        return f"pipeline.{key} = {value}"

    def skills(self, include_disabled: bool = True, source: str = "") -> list[SkillItem]:
        items = [
            SkillItem("read_file", "enabled", "builtin", "Read a file", "fs_read", "No"),
            SkillItem("write_file", "enabled", "builtin", "Write a file", "fs_write", "Yes"),
            SkillItem("web_search", "disabled", "user", "Search the web", "network", "Yes"),
        ]
        if not include_disabled:
            items = [item for item in items if item.status == "enabled"]
        if source:
            items = [item for item in items if item.source == source]
        return items

    def agent_skills(self) -> list[SkillItem]:
        return [
            SkillItem(
                "brag", "enabled", "agent", "Turn a project into a launch video", "fs_read", "No"
            ),
            SkillItem("report", "enabled", "agent", "Report an issue", "network", "Yes"),
        ]

    def skill_detail(self, name: str) -> str:
        self._record("skill_detail", name)
        return f"Skill: {name}\nStatus: enabled\nSource: builtin\nPermissions: fs_read"

    def skills_status(self) -> str:
        return "Skills Status\nTotal: 3 · Enabled: 2 · Disabled: 1"

    def toggle_skill(self, name: str, enabled: bool) -> str:
        self._record("toggle_skill", name, enabled)
        state = "enabled" if enabled else "disabled"
        return f"{state.capitalize()} skill '{name}'"

    def test_skill(self, name: str, arguments: str = "{}") -> str:
        self._record("test_skill", name, arguments)
        return f"Skill '{name}' returned demo output."

    def install_skill(self, path: str) -> str:
        self._record("install_skill", path)
        return f"Skill installed from {path}"

    def mcp_servers(self) -> list[McpItem]:
        return [
            McpItem("filesystem", "stdio", "5", "enabled", "npx server-filesystem"),
            McpItem("remote", "http", "3", "disabled", "https://example.com/mcp"),
        ]

    def mcp_tools(self, name: str) -> str:
        self._record("mcp_tools", name)
        return f"MCP server {name}: read_file, write_file, list_directory"

    def mcp_toggle(self, name: str, enabled: bool) -> str:
        self._record("mcp_toggle", name, enabled)
        state = "enabled" if enabled else "disabled"
        return f"MCP server '{name}' {state}."

    def mcp_remove(self, name: str) -> str:
        self._record("mcp_remove", name)
        return f"Removed MCP server '{name}'"

    def mcp_add(
        self,
        name: str,
        command: str = "",
        url: str = "",
        transport: str = "",
        args: str = "",
        timeout: int = 30,
        requires_approval: bool = False,
        env: str = "{}",
        headers: str = "{}",
    ) -> str:
        self._record(
            "mcp_add",
            name,
            command,
            url,
            transport,
            args,
            timeout,
            requires_approval,
            env,
            headers,
        )
        return f"Added MCP server '{name}'"

    def demo_rows(self) -> list[DemoItem]:
        return [
            DemoItem("frontend", "ready", "3 suites, 12 questions, scored 88.0%"),
            DemoItem("backend", "not scored", "3 suites, 12 questions"),
        ]

    def seed_demo(self, reset: bool = False) -> str:
        self._record("seed_demo", reset)
        return "Seeded 5 demo domains."

    def capability_rows(self) -> list[CapabilityItem]:
        return [
            CapabilityItem("1", "coding", 88.5, "coding"),
            CapabilityItem("1", "mathematics", 92.0, "mathematics"),
            CapabilityItem("2", "coding", 74.0, "coding"),
        ]

    def agent_ask(self, prompt: str, options: dict[str, Any] | None = None) -> str:
        self._record("agent_ask", prompt, options or {})
        return f"Agent response: {prompt}"

    def agent_reset(self) -> str:
        self._record("agent_reset")
        return "Agent context cleared."

    def run_command(self, command: str) -> str:
        self._record("run_command", command)
        return f"$ polymind {command}\n(demo output)"


class CoreBackend(TuiBackend):
    """Production backend built on Polymind's core services."""

    def __init__(self) -> None:
        super().__init__()
        self._agent_runtime: Any = None
        self._agent_key: tuple[Any, ...] | None = None

    # ── Dashboard ───────────────────────────────────────────

    def summary(self) -> dict[str, Any]:
        from polymind.core.confidence.artifact import load_all_domains, load_confidence
        from polymind.core.hardware.loader import load_hardware_profile
        from polymind.core.model.registry import ModelRegistry
        from polymind.core.paths import artifact_dir, hardware_path, runtime_path

        models = ModelRegistry().load()
        try:
            hardware = load_hardware_profile()
            hardware_status = "available"
            gpu_count = len(hardware.gpus)
        except Exception:
            hardware_status = "not created"
            gpu_count = 0

        runtime_count = 0
        if runtime_path().exists():
            try:
                import yaml

                data = yaml.safe_load(runtime_path().read_text(encoding="utf-8")) or {}
                runtime_count = len(data.get("models", {}))
            except Exception:
                runtime_count = 0

        try:
            confidence = load_confidence()
            scored = sum(len(conf.domains) for conf in confidence.values())
        except Exception:
            scored = 0

        try:
            domains = len(load_all_domains())
        except Exception:
            domains = 0

        skills_dir = artifact_dir() / "skills"
        skills = 0
        if skills_dir.exists():
            skills = len(
                [
                    item
                    for item in skills_dir.iterdir()
                    if item.suffix in (".py", ".yaml", ".yml") or item.is_dir()
                ]
            )

        return {
            "models": len(models),
            "hardware": hardware_status,
            "gpus": gpu_count,
            "runtime": runtime_count,
            "confidence": scored,
            "domains": domains,
            "skills": skills,
            "pipeline_ready": bool(models) and hardware_path().exists(),
        }

    def doctor(self) -> list[CheckItem]:
        from polymind.core.confidence.artifact import load_confidence
        from polymind.core.hardware.loader import load_hardware_profile
        from polymind.core.model.registry import ModelRegistry
        from polymind.core.paths import (
            artifact_dir,
            custom_domains_dir,
            hardware_path,
            model_dir,
            registry_path,
            runtime_path,
        )

        checks: list[CheckItem] = []
        art_dir = artifact_dir()
        checks.append(
            CheckItem(
                "Artifact directory",
                art_dir.exists(),
                str(art_dir) if art_dir.exists() else f"Not found: {art_dir}",
            )
        )

        if hardware_path().exists():
            try:
                hardware = load_hardware_profile()
                if hardware.gpus:
                    detail = (
                        f"{len(hardware.gpus)} GPU(s): {', '.join(g.model for g in hardware.gpus)}"
                    )
                else:
                    detail = "No GPUs detected (CPU only)"
                checks.append(CheckItem("Hardware profile", True, detail))
            except Exception as exc:
                checks.append(CheckItem("Hardware profile", False, f"Error loading: {exc}"))
        else:
            checks.append(
                CheckItem("Hardware profile", False, "Not found. Run: polymind hardware scan")
            )

        if registry_path().exists():
            models = ModelRegistry().load()
            checks.append(CheckItem("Model registry", True, f"{len(models)} model(s) registered"))
        else:
            checks.append(CheckItem("Model registry", False, "Not found. Run: polymind model scan"))

        mdl_dir = model_dir()
        if mdl_dir.exists():
            files = list(mdl_dir.glob("*.gguf"))
            if files:
                size = sum(f.stat().st_size for f in files)
                checks.append(
                    CheckItem(
                        "Model files", True, f"{len(files)} GGUF file(s), {format_size(size)}"
                    )
                )
            else:
                checks.append(CheckItem("Model files", False, "No GGUF files found"))
        else:
            checks.append(CheckItem("Model files", False, f"Model directory not found: {mdl_dir}"))

        if runtime_path().exists():
            try:
                import yaml

                data = yaml.safe_load(runtime_path().read_text(encoding="utf-8")) or {}
                checks.append(
                    CheckItem(
                        "Runtime config", True, f"{len(data.get('models', {}))} model(s) configured"
                    )
                )
            except Exception as exc:
                checks.append(CheckItem("Runtime config", False, f"Error reading: {exc}"))
        else:
            checks.append(
                CheckItem("Runtime config", False, "Not found. Run: polymind runtime optimize")
            )

        confidence = load_confidence()
        if confidence:
            domains = {domain for conf in confidence.values() for domain in conf.domains}
            checks.append(
                CheckItem(
                    "Confidence scores",
                    True,
                    f"{len(confidence)} model(s), {len(domains)} domain(s)",
                )
            )
        else:
            checks.append(
                CheckItem(
                    "Confidence scores", False, "Not computed. Run: polymind confidence compute"
                )
            )

        custom_dir = custom_domains_dir()
        custom_files = list(custom_dir.glob("*.yaml")) if custom_dir.exists() else []
        checks.append(
            CheckItem(
                "Custom domains",
                True,
                f"{len(custom_files)} custom domain(s)" if custom_files else "None (built-in only)",
            )
        )

        models_ok = bool(list(mdl_dir.glob("*.gguf"))) if mdl_dir.exists() else False
        missing = []
        if not models_ok:
            missing.append("models")
        if not runtime_path().exists():
            missing.append("runtime config")
        if not hardware_path().exists():
            missing.append("hardware profile")
        checks.append(
            CheckItem(
                "Pipeline readiness",
                not missing,
                "Ready" if not missing else f"Missing: {', '.join(missing)}",
            )
        )
        return checks

    # ── Models ──────────────────────────────────────────────

    def list_models(self) -> list[ModelItem]:
        from polymind.core.model.registry import ModelRegistry

        rows = []
        for model in ModelRegistry().load():
            exists = Path(model.local_path).exists()
            rows.append(
                ModelItem(
                    id=str(model.id),
                    repo_id=model.repo_id,
                    filename=model.filename,
                    size=format_size(model.size_bytes),
                    quantization=model.quantization or "unknown",
                    status="available" if exists else "missing",
                    path=model.local_path,
                )
            )
        return rows

    def search_models(
        self,
        query: str,
        limit: int = 20,
        quantization: str = "",
        max_size: str = "",
        author: str = "",
        min_size: str = "",
        sort: str = "downloads",
    ) -> list[SearchItem]:
        from polymind.core.hardware.loader import load_hardware_profile
        from polymind.core.model.grouping import group_models
        from polymind.core.model.hf import HuggingFaceClient
        from polymind.core.model.ranking import rank_models
        from polymind.core.model.registry import ModelRegistry
        from polymind.core.model.search import ModelSearchOptions
        from polymind.core.model.utils import parse_size

        hardware = load_hardware_profile()
        options = ModelSearchOptions(
            query=query,
            limit=limit,
            author=author or None,
            quantization=quantization or None,
            max_size_bytes=parse_size(max_size) if max_size else None,
            min_size_bytes=parse_size(min_size) if min_size else None,
            sort=sort or "downloads",
        )
        ranked = rank_models(HuggingFaceClient().search_gguf(options), hardware)
        registry = ModelRegistry()
        for model in ranked:
            if registry.find_by_filename(model.filename):
                model.downloaded = True

        rows: list[SearchItem] = []
        for group in group_models(ranked):
            for model in group:
                if len(rows) >= limit:
                    return rows
                rows.append(
                    SearchItem(
                        repo_id=model.repo_id,
                        filename=model.filename,
                        size=format_size(model.size_bytes) if model.size_bytes else "unknown",
                        quantization=model.quantization or "unknown",
                        compatibility=model.vram_status,
                        downloaded=model.downloaded,
                    )
                )
        return rows

    def download_model(self, repo_id: str, filename: str, output: str = "") -> str:
        from polymind.core.model.hf import HuggingFaceClient, detect_quantization
        from polymind.core.model.registry import ModelRegistry
        from polymind.core.model.utils import file_size_bytes
        from polymind.core.paths import model_dir

        registry = ModelRegistry()
        existing = registry.find_by_repo_and_filename(repo_id, filename)
        if existing and Path(existing.local_path).exists():
            return f"Already downloaded: {existing.local_path} (ID {existing.id})"

        target = Path(output) if output else model_dir()
        target.mkdir(parents=True, exist_ok=True)
        path = HuggingFaceClient().download(
            repo_id=repo_id, filename=filename, local_dir=str(target)
        )
        local_path = Path(path)
        model = registry.add(
            repo_id=repo_id,
            filename=filename,
            local_path=local_path,
            size_bytes=file_size_bytes(local_path),
            quantization=detect_quantization(filename),
        )
        return f"Downloaded {filename} (model ID {model.id}) to {local_path}"

    def delete_model(self, identifier: str) -> str:
        from polymind.core.model.registry import ModelRegistry

        registry = ModelRegistry()
        models = registry.load()
        selected = next(
            (item for item in models if identifier in (str(item.id), item.filename, item.repo_id)),
            None,
        )
        if selected is None:
            raise ValueError(f"Model not found: {identifier}")

        path = Path(selected.local_path)
        if path.exists():
            path.unlink()
        registry.remove(selected.id)
        return f"Deleted model {selected.id}: {selected.filename}"

    def scan_models(self, directory: str = "", scan_all: bool = False) -> str:
        from polymind.core.model.registry import ModelRegistry
        from polymind.core.paths import model_dir

        registry = ModelRegistry()
        directories: list[Path] = []
        if scan_all:
            directories = [model_dir(), Path.home() / ".cache" / "huggingface" / "hub", Path.cwd()]
        else:
            directories = [Path(directory) if directory else model_dir()]

        reports = [registry.scan(path) for path in directories if path.exists()]
        if not reports:
            return "No directories to scan."
        return (
            f"Scanned {len(reports)} location(s): "
            f"{sum(len(r.added) for r in reports)} added, "
            f"{sum(len(r.fixed) for r in reports)} fixed, "
            f"{sum(r.duplicates_removed for r in reports)} duplicate(s) removed."
        )

    def migrate_models(self, source: str = "") -> str:
        from polymind.core.model.registry import ModelRegistry
        from polymind.core.paths import model_dir

        source_path: Path | None = Path(source) if source else None
        if source_path is None:
            candidates = [Path("polymind/models"), Path.home() / ".cache" / "polymind" / "models"]
            source_path = next(
                (path for path in candidates if path.exists() and list(path.glob("*.gguf"))),
                None,
            )
        if source_path is None or not source_path.exists():
            raise ValueError("No legacy models found to migrate.")

        target = model_dir()
        target.mkdir(parents=True, exist_ok=True)
        files = list(source_path.glob("*.gguf"))
        if not files:
            raise ValueError(f"No GGUF files found in {source_path}")

        migrated = 0
        for file in files:
            destination = target / file.name
            if destination.exists():
                continue
            shutil.move(str(file), str(destination))
            migrated += 1

        report = ModelRegistry().scan(target)
        return (
            f"Migration complete: {migrated}/{len(files)} model(s) moved; "
            f"{len(report.added)} registered."
        )

    # ── Hardware ────────────────────────────────────────────

    def hardware_summary(self) -> str:
        from polymind.core.hardware.loader import load_hardware_profile

        profile = load_hardware_profile()
        lines = [
            "[bold]System[/bold]",
            f"  OS: {profile.system.operating_system} · {profile.system.architecture}",
            f"  Kernel: {profile.system.kernel}",
            "",
            "[bold]CPU[/bold]",
            f"  {profile.cpu.model}",
            f"  {profile.cpu.physical_cores} physical / {profile.cpu.logical_cores} logical cores",
            "",
            "[bold]Memory[/bold]",
            f"  {format_size(profile.memory.total_bytes)}",
            "",
            "[bold]GPUs[/bold]",
        ]
        if not profile.gpus:
            lines.append("  No GPUs detected.")
        else:
            for gpu in profile.gpus:
                lines.append(
                    f"  [{gpu.id}] {gpu.vendor} {gpu.model} · "
                    f"{format_size(gpu.memory.total_bytes)} VRAM · "
                    f"{gpu.compute.backend or 'none'} · "
                    f"selected={'yes' if gpu.selection.enabled else 'no'}"
                )
        lines.extend(
            [
                "",
                "[bold]llama.cpp[/bold]",
                f"  available: {'yes' if profile.llama_cpp.available else 'no'}",
                f"  backends: {', '.join(profile.llama_cpp.backends) or 'none'}",
                f"  selected GPUs: {profile.llama_cpp.selected_gpus}",
            ]
        )
        return "\n".join(lines)

    def scan_hardware(self) -> str:
        from polymind.core.hardware.artifact import write_hardware_profile
        from polymind.core.hardware.scanner import scan_hardware

        path = write_hardware_profile(scan_hardware())
        return f"Hardware profile written to {path}"

    def validate_hardware(self) -> str:
        from polymind.core.hardware.loader import load_hardware_profile
        from polymind.core.hardware.validator import validate_hardware_file
        from polymind.core.paths import hardware_path

        result = validate_hardware_file(hardware_path())
        lines: list[str] = []
        if result.errors:
            lines.append("Hardware profile is invalid.")
            lines.extend(f"ERROR: {error}" for error in result.errors)
        if result.warnings:
            lines.extend(f"WARNING: {warning}" for warning in result.warnings)
        if result.valid:
            profile = load_hardware_profile(hardware_path())
            selected = profile.llama_cpp.selected_gpus
            lines.append("Hardware profile is valid.")
            lines.append("Selected GPUs: " + (", ".join(str(gpu) for gpu in selected) or "none"))
        return "\n".join(lines) if lines else "Hardware profile is valid."

    # ── Runtime ─────────────────────────────────────────────

    def runtime_profiles(self) -> list[RuntimeItem]:
        from polymind.core.model.registry import ModelRegistry
        from polymind.core.runtime.artifact import load_runtime_profile

        rows = []
        for model in ModelRegistry().load():
            profile = load_runtime_profile(str(model.id))
            if profile is None:
                rows.append(
                    RuntimeItem(
                        str(model.id),
                        model.filename,
                        "not optimized",
                        "-",
                        "-",
                        "-",
                        "-",
                        "-",
                    )
                )
                continue
            rows.append(
                RuntimeItem(
                    str(model.id),
                    model.filename,
                    profile.validation.status.value,
                    profile.placement.backend,
                    str(profile.gpu_layers),
                    str(profile.context_size),
                    str(profile.threads),
                    f"{profile.benchmark.generation_tokens_per_sec:.1f} tok/s",
                )
            )
        return rows

    def runtime_detail(self, model_id: str) -> str:
        from polymind.core.runtime.artifact import load_runtime_profile

        profile = load_runtime_profile(model_id)
        if profile is None:
            raise ValueError(f"No runtime profile for model {model_id}.")
        return "\n".join(
            [
                f"Runtime profile: model {model_id}",
                f"Status: {profile.validation.status.value}",
                f"Workload: {profile.workload}",
                f"Backend: {profile.placement.backend}",
                f"Devices: {profile.placement.devices or []}",
                f"GPU layers: {profile.gpu_layers}",
                f"Threads: {profile.threads} / batch {profile.threads_batch}",
                f"Context: {profile.context_size}",
                f"Batch: {profile.batch_size}",
                f"Generation: {profile.benchmark.generation_tokens_per_sec:.1f} tok/s",
                f"Prompt: {profile.benchmark.prompt_tokens_per_sec:.1f} tok/s",
                f"Stability: {profile.benchmark.stability:.0%}",
                f"Estimated memory: {profile.estimated_memory_mb:.0f} MB",
            ]
        )

    def validate_runtime(self, model_id: str) -> str:
        from polymind.core.hardware.loader import load_hardware_profile
        from polymind.core.runtime.artifact import (
            load_runtime_profile,
            validate_profile_for_current_hardware,
        )
        from polymind.core.runtime.types import HardwareFingerprint

        profile = load_runtime_profile(model_id)
        if profile is None:
            raise ValueError(f"No runtime profile for model {model_id}.")
        hardware = load_hardware_profile()
        fingerprint = HardwareFingerprint.from_hardware_profile(hardware).compute_hash()
        hardware_ok, reason = validate_profile_for_current_hardware(profile, fingerprint)
        lines = [
            f"Validation: model {model_id}",
            f"  Hardware: {'ok' if hardware_ok else 'changed'} ({reason})",
            f"  Status: {profile.validation.status.value}",
        ]
        if not hardware_ok or profile.validation.status.value in ("stale", "failed"):
            lines.append("  Recommendation: run runtime optimize again.")
        else:
            lines.append("  Profile is valid and ready for use.")
        return "\n".join(lines)

    def optimize_runtime(
        self,
        model_id: str = "",
        all_models: bool = False,
        workload: str = "default",
        force: bool = False,
    ) -> str:
        from polymind.core.hardware.loader import load_hardware_profile
        from polymind.core.model.registry import ModelRegistry
        from polymind.core.runtime.artifact import (
            load_runtime_profile,
            validate_profile_for_current_hardware,
            write_runtime_profile,
        )
        from polymind.core.runtime.optimizer import RuntimeOptimizer
        from polymind.core.runtime.types import (
            DEFAULT_WORKLOADS,
            HardwareFingerprint,
            ModelFingerprint,
            ValidationStatus,
        )

        hardware = load_hardware_profile()
        models = ModelRegistry().load()
        if not models:
            raise ValueError("No models installed.")
        if all_models:
            selected = models
        else:
            selected = [model for model in models if str(model.id) == model_id]
            if not selected:
                raise ValueError(f"Model not found: {model_id}")

        if workload == "all":
            workload_names = list(DEFAULT_WORKLOADS)
        elif workload in DEFAULT_WORKLOADS:
            workload_names = [workload]
        else:
            raise ValueError(f"Unknown workload: {workload}")

        hardware_fp = HardwareFingerprint.from_hardware_profile(hardware).compute_hash()
        written = 0
        for model in selected:
            path = Path(model.local_path)
            if not path.exists():
                continue
            model_fp = ModelFingerprint.from_model_file(
                path, model.size_bytes, model.quantization or ""
            )
            for name in workload_names:
                if not force:
                    existing = load_runtime_profile(str(model.id))
                    if existing is not None:
                        hardware_ok, _ = validate_profile_for_current_hardware(
                            existing, hardware_fp
                        )
                        if hardware_ok and existing.validation.status == ValidationStatus.READY:
                            continue
                profile = RuntimeOptimizer(
                    model_path=path,
                    model_id=str(model.id),
                    model_size_bytes=model.size_bytes,
                    hardware=hardware,
                    model_fingerprint=model_fp,
                    workload=DEFAULT_WORKLOADS[name],
                ).optimize()
                profile.hardware_fingerprint = hardware_fp
                profile.model_fingerprint = model_fp.compute_hash()
                profile.workload = name
                write_runtime_profile(profile)
                written += 1
        return f"Optimization complete: wrote {written} runtime profile(s)."

    def chat(self, model_id: str, prompt: str) -> str:
        from llama_cpp import Llama

        from polymind.core.model.registry import ModelRegistry
        from polymind.core.runtime.artifact import load_runtime_config
        from polymind.core.runtime.config import default_runtime_config

        models = ModelRegistry().load()
        selected = next((model for model in models if str(model.id) == model_id), None)
        if selected is None:
            raise ValueError(f"Model not found: {model_id}")
        path = Path(selected.local_path)
        if not path.exists():
            raise ValueError(f"Model file not found: {path}")

        config = load_runtime_config(model_id) or default_runtime_config(
            model_id, selected.size_bytes
        )
        llm = Llama(
            model_path=str(path),
            n_gpu_layers=config.gpu_layers,
            n_threads=config.threads,
            n_ctx=config.context_size,
            n_batch=config.batch_size,
            verbose=False,
        )
        try:
            output = llm.create_chat_completion(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=512,
            )
            return output["choices"][0]["message"]["content"] or ""
        finally:
            del llm

    # ── Pipelines ───────────────────────────────────────────

    def pipeline_status(self) -> str:
        from polymind.core.confidence.artifact import load_confidence
        from polymind.core.model.registry import ModelRegistry

        models = ModelRegistry().load()
        lines = ["Pipeline Status", ""]
        if not models:
            return "Pipeline Status\n\nNo models installed. Run: polymind model download"
        lines.append(f"Installed models: {len(models)}")
        for model in models:
            lines.append(
                f"  [{model.id}] {model.filename} · {format_size(model.size_bytes)} · "
                f"{model.quantization or 'unknown'}"
            )
        confidence = load_confidence()
        lines.append("")
        if confidence:
            lines.append("Confidence scores:")
            for model_id, conf in confidence.items():
                lines.append(
                    f"  Model {model_id}: overall={conf.overall_score:.1f}% best={conf.best_domain}"
                )
        else:
            lines.append("No confidence scores computed yet.")
        return "\n".join(lines)

    def pipeline_suggestions(self) -> str:
        from polymind.core.pipeline.selector import suggest_models

        suggestions = suggest_models()
        lines = ["Pipeline Model Suggestions", ""]
        for role, models in suggestions.items():
            if not models:
                continue
            lines.append(role.upper())
            for index, model in enumerate(models[:3], 1):
                lines.append(
                    f"  {index}. ID {model['model_id']} · {model['filename']} · "
                    f"score={float(model['score']):.1f} ({model['reason']})"
                )
            lines.append("")
        return "\n".join(lines) or "No installed models to suggest."

    def run_pipeline(
        self,
        prompt: str,
        roles: dict[str, str] | None = None,
        no_regenerate: bool = False,
    ) -> str:
        from polymind.core.config import load_config
        from polymind.core.pipeline.orchestrator import Pipeline
        from polymind.core.pipeline.types import PipelineConfig

        roles = roles or {}
        settings = load_config().get("pipeline", {})
        config = PipelineConfig(
            decomposer_model=roles.get("decomposer", ""),
            generator_model=roles.get("generator", ""),
            regenerator_model="" if no_regenerate else roles.get("regenerator", ""),
            judge_model=roles.get("judge", ""),
            auto_select_models=True,
            max_concurrent=settings.get("max_concurrent", 1),
            timeout_seconds=settings.get("timeout_seconds", 120),
            max_retries=settings.get("max_retries", 1),
            min_task_score=settings.get("min_task_score", 0.5),
        )
        pipeline = Pipeline(config)
        result = pipeline.run(prompt)
        lines = [result.response or "(no response)", ""]
        if pipeline.warnings:
            lines.extend(f"warning: {warning}" for warning in pipeline.warnings)
        lines.append("Task summary:")
        for task in result.tasks:
            lines.append(
                f"  {task.id} · {task.domain or '-'} · model {task.model_id or '-'} · "
                f"{task.status.value} · {task.score:.0%}"
            )
        lines.extend(
            [
                "",
                f"Models loaded: {result.model_loads}",
                f"Total time: {result.total_time_ms:.0f} ms",
                f"Overall score: {result.overall_score:.0%}",
            ]
        )
        return "\n".join(lines)

    def run_quick(self, prompt: str, model_id: str = "") -> str:
        from polymind.core.model.registry import ModelRegistry

        models = ModelRegistry().load()
        if not models:
            raise ValueError("No models installed.")
        if model_id:
            selected = next((model for model in models if str(model.id) == model_id), None)
        else:
            selected = max(models, key=lambda model: model.size_bytes)
        if selected is None:
            raise ValueError(f"Model not found: {model_id}")
        return self.chat(str(selected.id), prompt)

    # ── Confidence ──────────────────────────────────────────

    def confidence_rows(self) -> list[ConfidenceItem]:
        from polymind.core.confidence.artifact import load_confidence, load_domain_by_id

        rows: list[ConfidenceItem] = []
        for model_id, confidence in load_confidence().items():
            for domain_id, domain_score in confidence.domains.items():
                domain = load_domain_by_id(domain_id)
                suites = len(domain_score.suites)
                questions = (
                    sum(len(suite.questions) for suite in domain.suites)
                    if domain is not None
                    else 0
                )
                rows.append(
                    ConfidenceItem(
                        model_id,
                        domain_id,
                        f"{domain_score.overall:.1f}%",
                        suites,
                        questions,
                    )
                )
        return sorted(rows, key=lambda row: (row.model_id, row.domain))

    def confidence_detail(self, model_id: str = "", domain_id: str = "") -> str:
        from polymind.core.confidence.artifact import load_confidence

        scores = load_confidence()
        if not scores:
            return "No confidence scores computed yet."
        lines: list[str] = []
        for current_model, confidence in scores.items():
            if model_id and current_model != model_id:
                continue
            lines.append(
                f"Model {current_model}: overall {confidence.overall_score:.1f}%, "
                f"best domain {confidence.best_domain or '-'}"
            )
            for current_domain, domain_score in confidence.domains.items():
                if domain_id and current_domain != domain_id:
                    continue
                lines.append(f"  {current_domain}: {domain_score.overall:.1f}%")
                for suite_id, suite_score in domain_score.suites.items():
                    lines.append(
                        f"    {suite_id}: {suite_score.score:.1f}% "
                        f"({suite_score.passed}/{suite_score.total})"
                    )
        return "\n".join(lines) if lines else "No matching confidence data."

    def compute_confidence(
        self,
        model_id: str = "",
        domain_id: str = "",
        force: bool = False,
    ) -> str:
        from llama_cpp import Llama

        from polymind.core.confidence.artifact import (
            compute_domain_hash,
            load_all_domains,
            load_confidence,
            load_domain_by_id,
            load_domain_hashes,
            save_confidence,
        )
        from polymind.core.confidence.scorer import generate_test_prompt, score_suite
        from polymind.core.confidence.types import DomainScore, ModelConfidence
        from polymind.core.model.registry import ModelRegistry

        models = ModelRegistry().load()
        if not models:
            raise ValueError("No models installed.")
        if model_id:
            selected = [model for model in models if str(model.id) == model_id]
            if not selected:
                raise ValueError(f"Model not found: {model_id}")
        else:
            selected = models

        if domain_id:
            domain = load_domain_by_id(domain_id)
            if domain is None:
                raise ValueError(f"Domain not found: {domain_id}")
            domains = [domain]
        else:
            domains = load_all_domains()

        all_scores = load_confidence()
        stored_hashes = load_domain_hashes()
        to_compute = []
        for domain in domains:
            current_hash = compute_domain_hash(domain)
            already = any(domain.id in conf.domains for conf in all_scores.values())
            if not force and stored_hashes.get(domain.id) == current_hash and already:
                continue
            to_compute.append((domain, current_hash))
        if not to_compute:
            return "All domain scores are up to date. Use force to recompute."

        new_hashes = dict(stored_hashes)
        computed = 0
        for model in selected:
            path = Path(model.local_path)
            if not path.exists():
                continue
            llm = Llama(
                model_path=str(path),
                n_gpu_layers=0,
                n_threads=4,
                n_ctx=2048,
                verbose=False,
            )
            try:
                existing = all_scores.get(str(model.id))
                confidence = ModelConfidence(
                    model_id=str(model.id),
                    domains=dict(existing.domains) if existing else {},
                    best_domain=existing.best_domain if existing else "",
                    overall_score=existing.overall_score if existing else 0.0,
                )
                for domain, domain_hash in to_compute:
                    suite_scores = {}
                    for suite in domain.suites:
                        responses: dict[str, str] = {}
                        for question in suite.questions:
                            try:
                                output = llm(
                                    generate_test_prompt(question),
                                    max_tokens=256,
                                    temperature=0.0,
                                    stop=["\n\n", "```"],
                                )
                                responses[question.id] = output["choices"][0]["text"].strip()
                            except Exception:
                                responses[question.id] = ""
                        suite_scores[suite.id] = score_suite(responses, suite)
                    average = (
                        sum(score.score for score in suite_scores.values()) / len(suite_scores)
                        if suite_scores
                        else 0.0
                    )
                    confidence.domains[domain.id] = DomainScore(
                        domain_id=domain.id,
                        overall=round(average, 2),
                        suites=suite_scores,
                    )
                    new_hashes[domain.id] = domain_hash

                if confidence.domains:
                    overall = sum(score.overall for score in confidence.domains.values()) / len(
                        confidence.domains
                    )
                    best = max(confidence.domains.items(), key=lambda item: item[1].overall)
                    confidence.overall_score = round(overall, 2)
                    confidence.best_domain = best[0]
                all_scores[str(model.id)] = confidence
                computed += 1
            finally:
                del llm

        save_confidence(all_scores, domain_hashes=new_hashes)
        return f"Computed confidence for {computed} model(s) across {len(to_compute)} domain(s)."

    def reset_confidence(self, model_id: str = "") -> str:
        from polymind.core.confidence.artifact import load_confidence, save_confidence

        scores = load_confidence()
        if model_id:
            scores.pop(model_id, None)
        else:
            scores.clear()
        save_confidence(scores)
        return f"Reset confidence scores for {model_id or 'all models'}."

    # ── Domains, suites, categories ─────────────────────────

    def domains(self) -> list[DomainItem]:
        from polymind.core.confidence.artifact import load_all_domains

        rows = []
        for domain in load_all_domains():
            rows.append(
                DomainItem(
                    id=domain.id,
                    name=domain.name,
                    description=domain.description,
                    kind="custom" if domain.custom else "built-in",
                    suites=len(domain.suites),
                    questions=sum(len(suite.questions) for suite in domain.suites),
                    aliases=", ".join(domain.aliases),
                )
            )
        return rows

    def domain_detail(self, domain_id: str) -> str:
        from polymind.core.confidence.artifact import load_domain_by_id

        domain = load_domain_by_id(domain_id)
        if domain is None:
            raise ValueError(f"Domain not found: {domain_id}")
        lines = [
            f"Domain: {domain.name}",
            f"ID: {domain.id}",
            f"Type: {'Custom' if domain.custom else 'Built-in'}",
            f"Description: {domain.description}",
            f"Aliases: {', '.join(domain.aliases) or '(none)'}",
            "",
        ]
        for suite in domain.suites:
            lines.append(
                f"{suite.id} · {suite.name} · {suite.difficulty} · "
                f"{len(suite.questions)} question(s)"
            )
            for question in suite.questions:
                lines.append(f"  [{question.id}] [{question.evaluation}] {question.prompt}")
                lines.append(f"    expected: {question.expected[:100]}")
        return "\n".join(lines)

    def create_domain(self, domain_id: str, name: str, description: str = "") -> str:
        from polymind.core.confidence.artifact import load_domain_by_id, save_custom_domain
        from polymind.core.confidence.types import Domain

        if not domain_id.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Domain ID must contain only letters, numbers, hyphens, underscores.")
        if load_domain_by_id(domain_id) is not None:
            raise ValueError(f"Domain already exists: {domain_id}")
        path = save_custom_domain(
            Domain(id=domain_id, name=name or domain_id, description=description, custom=True)
        )
        return f"Created domain {domain_id} at {path}"

    def update_domain(
        self,
        domain_id: str,
        name: str = "",
        description: str = "",
        aliases: str = "",
    ) -> str:
        from polymind.core.confidence.artifact import load_domain_by_id, save_custom_domain

        domain = load_domain_by_id(domain_id)
        if domain is None:
            raise ValueError(f"Domain not found: {domain_id}")
        if not domain.custom:
            raise ValueError("Built-in domains are read-only. Clone it to customize it.")
        if name:
            domain.name = name
        if description:
            domain.description = description
        if aliases:
            domain.aliases = [item.strip() for item in aliases.split(",") if item.strip()]
        save_custom_domain(domain)
        return f"Updated domain {domain_id}"

    def delete_domain(self, domain_id: str) -> str:
        from polymind.core.confidence.artifact import delete_custom_domain, load_domain_by_id

        domain = load_domain_by_id(domain_id)
        if domain is None:
            raise ValueError(f"Domain not found: {domain_id}")
        if not domain.custom:
            raise ValueError("Built-in domains cannot be deleted.")
        delete_custom_domain(domain_id)
        return f"Deleted domain {domain_id}"

    def export_domain(self, domain_id: str, path: str = "") -> str:
        import yaml

        from polymind.core.confidence.artifact import load_domain_by_id

        domain = load_domain_by_id(domain_id)
        if domain is None:
            raise ValueError(f"Domain not found: {domain_id}")
        output = Path(path) if path else Path(f"{domain_id}.yaml")
        output.write_text(
            yaml.safe_dump(domain.to_dict(), sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )
        return f"Exported {domain_id} to {output}"

    def import_domain(self, path: str) -> str:
        import yaml

        from polymind.core.confidence.artifact import load_domain_by_id, save_custom_domain
        from polymind.core.confidence.types import Domain, TestQuestion, TestSuite

        source = Path(path)
        if not source.exists():
            raise ValueError(f"File not found: {path}")
        data = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
        suites = []
        for suite_data in data.get("suites", []):
            questions = [
                TestQuestion(
                    id=question.get("id", ""),
                    prompt=question.get("prompt", ""),
                    expected=question.get("expected", ""),
                    evaluation=question.get("evaluation", "hybrid"),
                    keywords=question.get("keywords", []),
                    code=question.get("code"),
                    weight=question.get("weight", 1.0),
                    explanation=question.get("explanation", ""),
                )
                for question in suite_data.get("questions", [])
            ]
            suites.append(
                TestSuite(
                    id=suite_data.get("id", ""),
                    name=suite_data.get("name", ""),
                    description=suite_data.get("description", ""),
                    difficulty=suite_data.get("difficulty", "medium"),
                    questions=questions,
                )
            )
        domain = Domain(
            id=data.get("id", source.stem),
            name=data.get("name", source.stem),
            description=data.get("description", ""),
            custom=True,
            suites=suites,
        )
        existed = load_domain_by_id(domain.id) is not None
        save_custom_domain(domain)
        return (
            f"{'Overwrote' if existed else 'Imported'} domain {domain.id} ({len(suites)} suites)."
        )

    def suites(self, domain_id: str = "") -> list[SuiteItem]:
        from polymind.core.confidence.artifact import load_all_domains, load_domain_by_id
        from polymind.core.confidence.types import Domain

        if domain_id:
            domain = load_domain_by_id(domain_id)
            domains = [domain] if domain is not None else []
        else:
            domains = load_all_domains()
        rows = []
        for domain in domains:
            assert isinstance(domain, Domain)
            for suite in domain.suites:
                rows.append(
                    SuiteItem(
                        domain.id,
                        suite.id,
                        suite.name,
                        suite.difficulty,
                        len(suite.questions),
                    )
                )
        return rows

    def suite_detail(self, domain_id: str, suite_id: str) -> str:
        from polymind.core.confidence.artifact import load_domain_by_id

        domain = load_domain_by_id(domain_id)
        if domain is None:
            raise ValueError(f"Domain not found: {domain_id}")
        suite = next((item for item in domain.suites if item.id == suite_id), None)
        if suite is None:
            raise ValueError(f"Suite not found: {suite_id}")
        lines = [
            f"Suite: {suite.name}",
            f"ID: {suite.id}",
            f"Domain: {domain.name}",
            f"Difficulty: {suite.difficulty}",
            f"Description: {suite.description}",
            "",
        ]
        for question in suite.questions:
            lines.append(f"[{question.id}] [{question.evaluation}] {question.prompt}")
            lines.append(f"  expected: {question.expected}")
            if question.keywords:
                lines.append(f"  keywords: {', '.join(question.keywords)}")
        return "\n".join(lines)

    def _custom_domain(self, domain_id: str):
        from polymind.core.confidence.artifact import load_domain_by_id

        domain = load_domain_by_id(domain_id)
        if domain is None:
            raise ValueError(f"Domain not found: {domain_id}")
        if not domain.custom:
            raise ValueError("Built-in domains are read-only. Clone it to customize it.")
        return domain

    def create_suite(
        self,
        domain_id: str,
        suite_id: str,
        name: str,
        description: str = "",
        difficulty: str = "medium",
    ) -> str:
        from polymind.core.confidence.artifact import save_custom_domain
        from polymind.core.confidence.types import TestSuite

        domain = self._custom_domain(domain_id)
        if difficulty not in ("easy", "medium", "hard", "expert"):
            raise ValueError("Difficulty must be easy, medium, hard, or expert.")
        if any(suite.id == suite_id for suite in domain.suites):
            raise ValueError(f"Suite ID already exists: {suite_id}")
        domain.suites.append(
            TestSuite(
                id=suite_id,
                name=name or suite_id,
                description=description,
                difficulty=difficulty,
            )
        )
        save_custom_domain(domain)
        return f"Created suite {suite_id} in {domain_id}"

    def update_suite(
        self,
        domain_id: str,
        suite_id: str,
        name: str = "",
        description: str = "",
        difficulty: str = "",
    ) -> str:
        from polymind.core.confidence.artifact import save_custom_domain

        domain = self._custom_domain(domain_id)
        suite = next((item for item in domain.suites if item.id == suite_id), None)
        if suite is None:
            raise ValueError(f"Suite not found: {suite_id}")
        if name:
            suite.name = name
        if description:
            suite.description = description
        if difficulty:
            if difficulty not in ("easy", "medium", "hard", "expert"):
                raise ValueError("Difficulty must be easy, medium, hard, or expert.")
            suite.difficulty = difficulty
        save_custom_domain(domain)
        return f"Updated suite {suite_id}"

    def delete_suite(self, domain_id: str, suite_id: str) -> str:
        from polymind.core.confidence.artifact import save_custom_domain

        domain = self._custom_domain(domain_id)
        if not any(suite.id == suite_id for suite in domain.suites):
            raise ValueError(f"Suite not found: {suite_id}")
        domain.suites = [suite for suite in domain.suites if suite.id != suite_id]
        save_custom_domain(domain)
        return f"Deleted suite {suite_id}"

    def add_question(
        self,
        domain_id: str,
        suite_id: str,
        question_id: str,
        prompt: str,
        expected: str,
        evaluation: str = "hybrid",
        keywords: str = "",
    ) -> str:
        from polymind.core.confidence.artifact import save_custom_domain
        from polymind.core.confidence.types import TestQuestion

        domain = self._custom_domain(domain_id)
        suite = next((item for item in domain.suites if item.id == suite_id), None)
        if suite is None:
            raise ValueError(f"Suite not found: {suite_id}")
        if any(question.id == question_id for question in suite.questions):
            raise ValueError(f"Question ID already exists: {question_id}")
        if evaluation not in (
            "exact_match",
            "keyword_match",
            "code_execution",
            "llm_judge",
            "hybrid",
        ):
            raise ValueError("Invalid evaluation method.")
        suite.questions.append(
            TestQuestion(
                id=question_id,
                prompt=prompt,
                expected=expected,
                evaluation=evaluation,
                keywords=[item.strip() for item in keywords.split(",") if item.strip()],
            )
        )
        save_custom_domain(domain)
        return f"Added question {question_id} to {suite_id}"

    def update_question(
        self,
        domain_id: str,
        suite_id: str,
        question_id: str,
        prompt: str = "",
        expected: str = "",
        evaluation: str = "",
        keywords: str = "",
    ) -> str:
        from polymind.core.confidence.artifact import save_custom_domain

        domain = self._custom_domain(domain_id)
        suite = next((item for item in domain.suites if item.id == suite_id), None)
        if suite is None:
            raise ValueError(f"Suite not found: {suite_id}")
        question = next((item for item in suite.questions if item.id == question_id), None)
        if question is None:
            raise ValueError(f"Question not found: {question_id}")
        if prompt:
            question.prompt = prompt
        if expected:
            question.expected = expected
        if evaluation:
            if evaluation not in (
                "exact_match",
                "keyword_match",
                "code_execution",
                "llm_judge",
                "hybrid",
            ):
                raise ValueError("Invalid evaluation method.")
            question.evaluation = evaluation
        if keywords:
            question.keywords = [item.strip() for item in keywords.split(",") if item.strip()]
        save_custom_domain(domain)
        return f"Updated question {question_id}"

    def remove_question(self, domain_id: str, suite_id: str, question_id: str) -> str:
        from polymind.core.confidence.artifact import save_custom_domain

        domain = self._custom_domain(domain_id)
        suite = next((item for item in domain.suites if item.id == suite_id), None)
        if suite is None:
            raise ValueError(f"Suite not found: {suite_id}")
        if not any(question.id == question_id for question in suite.questions):
            raise ValueError(f"Question not found: {question_id}")
        suite.questions = [question for question in suite.questions if question.id != question_id]
        save_custom_domain(domain)
        return f"Removed question {question_id}"

    def create_category(
        self,
        category_id: str,
        name: str,
        description: str = "",
        aliases: str = "",
    ) -> str:
        result = self.create_domain(category_id, name, description)
        if aliases:
            self.update_domain(category_id, aliases=aliases)
        return result

    def clone_category(self, category_id: str, new_id: str) -> str:
        from polymind.core.confidence.artifact import (
            load_domain_by_id,
            save_custom_domain,
        )
        from polymind.core.confidence.types import Domain

        source = load_domain_by_id(category_id)
        if source is None:
            raise ValueError(f"Category not found: {category_id}")
        if load_domain_by_id(new_id) is not None:
            raise ValueError(f"Category already exists: {new_id}")
        clone = Domain(
            id=new_id,
            name=f"{source.name} (copy)",
            description=source.description,
            custom=True,
            aliases=list(source.aliases),
            suites=source.suites,
        )
        save_custom_domain(clone)
        return f"Cloned {category_id} to {new_id}"

    # ── Configuration ───────────────────────────────────────

    def config_overview(self) -> str:
        from polymind.core.config import load_config
        from polymind.core.paths import (
            ARTIFACT_DIR_ENV,
            MODEL_DIR_ENV,
            artifact_dir,
            hardware_path,
            model_dir,
            registry_path,
            runtime_path,
        )

        lines = ["Polymind Configuration", "=" * 50, "", "Environment"]
        for variable in (ARTIFACT_DIR_ENV, MODEL_DIR_ENV, "HF_TOKEN"):
            lines.append(f"  {variable} = {os.environ.get(variable) or '(not set)'}")
        lines.append("")
        lines.append("Paths")
        for name, path in (
            ("Artifact directory", artifact_dir()),
            ("Model directory", model_dir()),
            ("Hardware profile", hardware_path()),
            ("Runtime config", runtime_path()),
            ("Model registry", registry_path()),
        ):
            lines.append(f"  {'OK' if path.exists() else '--'} {name}: {path}")
        lines.extend(["", "Configuration file", f"  {load_config()}"])
        return "\n".join(lines)

    def config_get(self, key: str) -> str:
        from polymind.core.runtime.artifact import load_runtime_config

        if key.startswith("POLYMIND_") or key == "HF_TOKEN":
            return os.environ.get(key) or "(not set)"
        if key.startswith("runtime."):
            parts = key.split(".")
            if len(parts) != 3:
                raise ValueError("Use runtime.<model_id>.<field>")
            config = load_runtime_config(parts[1])
            if config is None:
                raise ValueError(f"No runtime config for model {parts[1]}")
            value = getattr(config, parts[2], None)
            if value is None:
                raise ValueError(f"Unknown field: {parts[2]}")
            return str(value)
        raise ValueError("Unknown key. Use POLYMIND_*, HF_TOKEN, or runtime.<model_id>.<field>.")

    def config_set(self, key: str, value: str) -> str:
        from polymind.core.runtime.artifact import load_runtime_config, write_runtime_config
        from polymind.core.runtime.types import RuntimeConfig

        if key.startswith("POLYMIND_") or key == "HF_TOKEN":
            return f"Environment variables are managed by your shell. Add: export {key}={value}"
        if key.startswith("runtime."):
            parts = key.split(".")
            if len(parts) != 3:
                raise ValueError("Use runtime.<model_id>.<field>")
            field = parts[2]
            if field not in {"gpu_layers", "threads", "context_size", "batch_size"}:
                raise ValueError(f"Unknown runtime field: {field}")
            config = load_runtime_config(parts[1]) or RuntimeConfig(model_id=parts[1])
            setattr(config, field, int(value))
            write_runtime_config(config)
            return f"Set {key} = {value}"
        raise ValueError("Unknown key. Use POLYMIND_*, HF_TOKEN, or runtime.<model_id>.<field>.")

    def logging_summary(self) -> str:
        from polymind.core.config import load_config
        from polymind.core.paths import logs_dir

        logging = load_config().get("logging", {})
        return "\n".join(
            [
                "Pipeline Logging Configuration",
                f"  Enabled: {logging.get('enabled', True)}",
                f"  Log directory: {logs_dir()}",
                f"  Max file size: {logging.get('max_bytes', 5_242_880) / 1024 / 1024:.1f} MB",
                f"  Backup count: {logging.get('backup_count', 3)}",
                f"  Max age (days): {logging.get('max_age_days', 7)}",
                f"  Max total files: {logging.get('max_total_files', 10)}",
                f"  Max total size: {logging.get('max_total_size_mb', 50)} MB",
            ]
        )

    def logging_set(self, key: str, value: str) -> str:
        from polymind.core.config import update_logging_config

        valid = {
            "enabled": bool,
            "max_bytes": int,
            "backup_count": int,
            "max_age_days": int,
            "max_total_files": int,
            "max_total_size_mb": int,
        }
        if key not in valid:
            raise ValueError(f"Unknown key: {key}. Valid: {', '.join(sorted(valid))}")
        target = valid[key]
        parsed = value.lower() in ("true", "1", "yes", "on") if target is bool else target(value)
        update_logging_config(**{key: parsed})
        return f"logging.{key} = {parsed}"

    def pipeline_summary(self) -> str:
        from polymind.core.config import load_config

        pipeline = load_config().get("pipeline", {})
        return "\n".join(
            [
                "Pipeline Configuration",
                f"  max_concurrent: {pipeline.get('max_concurrent', 1)}",
                f"  timeout_seconds: {pipeline.get('timeout_seconds', 120)}",
                f"  max_retries: {pipeline.get('max_retries', 1)}",
                f"  min_task_score: {pipeline.get('min_task_score', 0.5)}",
            ]
        )

    def pipeline_set(self, key: str, value: str) -> str:
        from polymind.core.config import load_config, save_config

        valid = {
            "max_concurrent": int,
            "timeout_seconds": int,
            "max_retries": int,
            "min_task_score": float,
        }
        if key not in valid:
            raise ValueError(f"Unknown key: {key}. Valid: {', '.join(sorted(valid))}")
        parsed = valid[key](value)
        config = load_config()
        pipeline = config.get("pipeline", {})
        pipeline[key] = parsed
        config["pipeline"] = pipeline
        save_config(config)
        return f"pipeline.{key} = {parsed}"

    # ── Skills and MCP ──────────────────────────────────────

    def _skill_registry(self):
        from polymind.core.skills.registry import SkillRegistry

        registry = SkillRegistry()
        registry.discover()
        return registry

    def skills(self, include_disabled: bool = True, source: str = "") -> list[SkillItem]:
        registry = self._skill_registry()
        manifests = registry.list_skills() if include_disabled else registry.list_enabled()
        if source:
            manifests = [item for item in manifests if item.source.value == source]
        rows = []
        for manifest in manifests:
            rows.append(
                SkillItem(
                    name=manifest.name,
                    status=manifest.status.value,
                    source=manifest.source.value,
                    description=manifest.description,
                    permissions=", ".join(permission.value for permission in manifest.permissions),
                    approval="Yes" if manifest.requires_approval else "No",
                )
            )
        registry.close()
        return rows

    def agent_skills(self) -> list[SkillItem]:
        registry = self._skill_registry()
        rows = [
            SkillItem(
                name=skill.name,
                status="enabled",
                source=skill.source,
                description=skill.description,
                permissions="fs_read",
                approval="No",
            )
            for skill in registry.list_agent_skills()
        ]
        registry.close()
        return rows

    def skill_detail(self, name: str) -> str:
        registry = self._skill_registry()
        try:
            manifest = registry.get_manifest(name)
            if manifest is None:
                body = registry.load_agent_skill(name)
                if body is None:
                    raise ValueError(f"Skill not found: {name}")
                return body
            lines = [
                f"Skill: {manifest.name}",
                f"Status: {manifest.status.value}",
                f"Source: {manifest.source.value}",
                f"Version: {manifest.version}",
                f"Description: {manifest.description}",
                f"Timeout: {manifest.timeout_seconds}s",
                f"Requires approval: {'yes' if manifest.requires_approval else 'no'}",
                "",
                "Permissions:",
                *[f"  {permission.value}" for permission in manifest.permissions],
                "",
                "Parameters:",
                *[
                    f"  {param.name} ({param.type})"
                    f"{' required' if param.required else ''}: {param.description}"
                    for param in manifest.params
                ],
            ]
            return "\n".join(lines)
        finally:
            registry.close()

    def skills_status(self) -> str:
        registry = self._skill_registry()
        try:
            all_skills = registry.list_skills()
            enabled = registry.list_enabled()
            disabled = registry.list_disabled()
            lines = [
                "Skills Status",
                f"  Total: {len(all_skills)}",
                f"  Enabled: {len(enabled)}",
                f"  Disabled: {len(disabled)}",
                f"  SKILL.md packages: {len(registry.list_agent_skills())}",
            ]
            issues = registry.discovery_issues
            if issues:
                lines.append("  Discovery issues:")
                lines.extend(f"    {issue.source}: {issue.name}: {issue.error}" for issue in issues)
            return "\n".join(lines)
        finally:
            registry.close()

    def toggle_skill(self, name: str, enabled: bool) -> str:
        registry = self._skill_registry()
        try:
            changed = (
                registry.enable(name, persist=True)
                if enabled
                else registry.disable(name, persist=True)
            )
            if not changed:
                raise ValueError(f"Skill not found: {name}")
            return f"{'Enabled' if enabled else 'Disabled'} skill {name}"
        finally:
            registry.close()

    def test_skill(self, name: str, arguments: str = "{}") -> str:
        from polymind.core.skills.sandbox import SandboxConfig, SandboxEnforcer

        registry = self._skill_registry()
        try:
            skill = registry.get(name)
            if skill is None:
                raise ValueError(f"Skill not found: {name}")
            args = json.loads(arguments or "{}")
            context = SandboxEnforcer(SandboxConfig()).create_context(skill_name=name)
            result = skill.execute(context, **args)
            return result.output if result.success else f"Error: {result.error}"
        finally:
            registry.close()

    def install_skill(self, path: str) -> str:
        from polymind.core.paths import artifact_dir

        source = Path(path)
        if not source.exists():
            raise ValueError(f"Path not found: {path}")
        skills_dir = artifact_dir() / "skills"
        skills_dir.mkdir(parents=True, exist_ok=True)
        if source.is_file():
            destination = skills_dir / source.name
            destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            manifests = [item for item in source.iterdir() if item.suffix in (".yaml", ".yml")]
            if manifests and not (source / "__init__.py").exists():
                for child in source.iterdir():
                    target = skills_dir / child.name
                    if child.is_dir():
                        shutil.copytree(child, target, dirs_exist_ok=True)
                    else:
                        shutil.copy2(child, target)
                destination = skills_dir
            else:
                destination = skills_dir / source.name
                shutil.copytree(source, destination, dirs_exist_ok=True)
        return f"Skill installed to {destination}"

    def mcp_servers(self) -> list[McpItem]:
        from polymind.core.skills.registry import (
            SkillRegistry,
            _load_mcp_config,
        )
        from polymind.core.skills.types import SkillSource

        servers = _load_mcp_config()
        registry = SkillRegistry()
        registry.discover()
        rows = []
        try:
            for name, config in servers.items():
                tools = [
                    manifest
                    for manifest in registry.list_skills()
                    if manifest.source == SkillSource.MCP
                    and manifest.source_detail == f"mcp:{name}"
                ]
                transport = str(
                    config.get("transport") or ("http" if config.get("url") else "stdio")
                )
                target = str(config.get("url") or "")
                if not target:
                    target = (
                        f"{config.get('command', '')} {' '.join(config.get('args', []))}".strip()
                    )
                rows.append(
                    McpItem(
                        name=name,
                        transport=transport,
                        tools=str(len(tools)),
                        status="enabled" if config.get("enabled", True) else "disabled",
                        target=target,
                    )
                )
        finally:
            registry.close()
        return rows

    def mcp_tools(self, name: str) -> str:
        from polymind.core.skills.mcp_client import MCPError, MCPManager
        from polymind.core.skills.registry import _load_mcp_config

        servers = _load_mcp_config()
        if name not in servers:
            raise ValueError(f"MCP server not found: {name}")
        manager = MCPManager({name: servers[name]})
        try:
            tools = manager.list_tools(name)
        except MCPError as exc:
            raise ValueError(f"Failed to list tools: {exc}") from exc
        finally:
            manager.close_all()
        if not tools:
            return f"MCP server {name} returned no tools."
        return "\n".join(f"{tool.get('name', '')}: {tool.get('description', '')}" for tool in tools)

    def mcp_toggle(self, name: str, enabled: bool) -> str:
        from polymind.core.skills.registry import _load_mcp_config, _save_mcp_config

        servers = _load_mcp_config()
        if name not in servers:
            raise ValueError(f"MCP server not found: {name}")
        servers[name]["enabled"] = enabled
        _save_mcp_config(servers)
        return f"MCP server {name} {'enabled' if enabled else 'disabled'}."

    def mcp_remove(self, name: str) -> str:
        from polymind.core.skills.registry import _load_mcp_config, _save_mcp_config

        servers = _load_mcp_config()
        if name not in servers:
            raise ValueError(f"MCP server not found: {name}")
        del servers[name]
        _save_mcp_config(servers)
        return f"Removed MCP server {name}."

    def mcp_add(
        self,
        name: str,
        command: str = "",
        url: str = "",
        transport: str = "",
        args: str = "",
        timeout: int = 30,
        requires_approval: bool = False,
        env: str = "{}",
        headers: str = "{}",
    ) -> str:
        from polymind.core.skills.registry import _load_mcp_config, _save_mcp_config

        if not command and not url:
            raise ValueError("Provide either a command or a URL.")
        normalized = transport.lower()
        if normalized not in ("", "stdio", "http", "sse", "streamable-http"):
            raise ValueError("Transport must be stdio, http, or sse.")
        if url and normalized == "stdio":
            raise ValueError("A URL cannot use stdio transport.")
        try:
            env_dict = json.loads(env or "{}")
            headers_dict = json.loads(headers or "{}")
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in environment or headers: {exc}") from exc
        if not isinstance(env_dict, dict) or not isinstance(headers_dict, dict):
            raise ValueError("Environment and headers must be JSON objects.")
        config: dict[str, Any] = {
            "enabled": True,
            "timeout": timeout,
            "requires_approval": requires_approval,
        }
        if env_dict:
            config["env"] = env_dict
        if headers_dict:
            config["headers"] = headers_dict
        if url:
            config["url"] = url
            config["transport"] = "sse" if normalized == "sse" else "http"
        else:
            config["command"] = command
            config["args"] = shlex.split(args) if args else []
            config["transport"] = "stdio"
        servers = _load_mcp_config()
        servers[name] = config
        _save_mcp_config(servers)
        return f"Added MCP server {name}."

    # ── Diagnostics ─────────────────────────────────────────

    def demo_rows(self) -> list[DemoItem]:
        from polymind.core.confidence.artifact import load_all_domains, load_confidence

        demo_ids = {"frontend", "backend", "system-design", "architecture", "cybersecurity"}
        domains = {domain.id: domain for domain in load_all_domains() if domain.custom}
        confidence = load_confidence()
        rows = []
        for domain_id in sorted(demo_ids):
            domain = domains.get(domain_id)
            if domain is None:
                rows.append(DemoItem(domain_id, "not created", "Run demo seed"))
                continue
            questions = sum(len(suite.questions) for suite in domain.suites)
            score = None
            for conf in confidence.values():
                if domain_id in conf.domains:
                    score = conf.domains[domain_id].overall
                    break
            if score is None:
                rows.append(
                    DemoItem(
                        domain_id,
                        "not scored",
                        f"{len(domain.suites)} suites, {questions} questions",
                    )
                )
            else:
                rows.append(
                    DemoItem(
                        domain_id,
                        "ready",
                        f"{len(domain.suites)} suites, {questions} questions, scored {score:.1f}%",
                    )
                )
        return rows

    def seed_demo(self, reset: bool = False) -> str:
        from polymind.client.cli.commands.demo import ALL_DEMO_DOMAINS
        from polymind.core.confidence.artifact import custom_domains_path, save_custom_domain

        if reset:
            directory = custom_domains_path()
            if directory.exists():
                for path in directory.glob("*.yaml"):
                    path.unlink()
        created = 0
        for factory in ALL_DEMO_DOMAINS:
            save_custom_domain(factory())
            created += 1
        return f"Seeded {created} demo domains."

    def capability_rows(self) -> list[CapabilityItem]:
        from polymind.core.confidence.artifact import load_confidence

        rows = []
        for model_id, confidence in load_confidence().items():
            for domain_id, score in confidence.domains.items():
                rows.append(
                    CapabilityItem(
                        model_id=model_id,
                        domain=domain_id,
                        score=score.overall,
                        best_domain=confidence.best_domain,
                    )
                )
        return sorted(rows, key=lambda row: (row.model_id, row.domain))

    # ── Agent and command runner ────────────────────────────

    def _close_agent(self) -> None:
        if self._agent_runtime is not None:
            try:
                self._agent_runtime.close()
            except Exception:
                pass
            self._agent_runtime = None
            self._agent_key = None

    def _agent_approval_callback(self, working_dir: str):
        """Approve safe workspace writes; ask the UI for everything else."""

        def decide(name: str, permission: str, args: dict[str, Any]) -> bool | str:
            if permission == "fs_write" and _write_paths_inside(working_dir, args):
                return True
            handler = self.approval_handler
            if handler is None:
                return False
            try:
                return handler(name, permission, args)
            except Exception:
                return False

        return decide

    def agent_ask(self, prompt: str, options: dict[str, Any] | None = None) -> str:
        from polymind.client.cli.agent_runtime import AgentOptions, AgentRuntime

        options = options or {}
        working_dir = str(Path(options.get("working_dir") or Path.cwd()).expanduser().resolve())
        network_value = options.get("network", "inherit")
        if network_value in ("", "inherit", None):
            network: bool | None = None
        else:
            network = str(network_value).lower() in ("1", "true", "yes", "on", "enabled")
        key = (
            options.get("model_id", ""),
            options.get("tool_mode", ""),
            bool(options.get("read_only", False)),
            bool(options.get("memory", True)),
            options.get("session", ""),
            bool(options.get("continue_session", False)),
            options.get("working_dir", ""),
            int(options.get("max_steps", 0) or 0),
            network,
            bool(options.get("no_mcp", False)),
            bool(options.get("verbose", False)),
            id(self.approval_handler),
        )
        if self._agent_runtime is None or self._agent_key != key:
            self._close_agent()
            self._agent_runtime = AgentRuntime(
                AgentOptions(
                    model_id=options.get("model_id", ""),
                    working_dir=options.get("working_dir", ""),
                    tool_mode=options.get("tool_mode", ""),
                    max_steps=int(options.get("max_steps", 0) or 0),
                    read_only=bool(options.get("read_only", False)),
                    network=network,
                    no_mcp=bool(options.get("no_mcp", False)),
                    approve=False,
                    memory=bool(options.get("memory", True)),
                    verbose=bool(options.get("verbose", False)),
                    session_id=options.get("session", ""),
                    continue_session=bool(options.get("continue_session", False)),
                    persist_session=bool(options.get("session", ""))
                    or bool(options.get("continue_session", False)),
                    approval_callback=self._agent_approval_callback(working_dir),
                )
            )
            self._agent_runtime.load()
            self._agent_key = key
        result = self._agent_runtime.ask(prompt)
        lines = [result.response or "(no response)"]
        if result.tools_used:
            lines.append("")
            lines.append(f"Tools used: {', '.join(result.tools_used)}")
        lines.append("")
        lines.append(
            f"{result.duration_s:.1f}s · {result.total_steps} step(s) · "
            f"session {self._agent_runtime.session_id or '(not persisted)'}"
        )
        return "\n".join(lines)

    def agent_reset(self) -> str:
        if self._agent_runtime is not None:
            self._agent_runtime.clear()
        return "Agent context cleared."

    def run_command(self, command: str) -> str:
        if command.strip().startswith("tui"):
            return "Refusing to launch a nested TUI."
        from typer.testing import CliRunner

        from polymind.client.cli.app import app

        runner = CliRunner()
        result = runner.invoke(app, shlex.split(command), catch_exceptions=False)
        output = result.output.strip()
        if result.exception is not None:
            output += f"\nError: {result.exception}"
        return output or f"Command finished with exit code {result.exit_code}."
