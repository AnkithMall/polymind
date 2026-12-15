"""Tests for the Polymind Textual TUI and backend boundary."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest
from textual.widgets import (
    DataTable,
    Input,
    OptionList,
    Select,
    Switch,
    Tab,
    TabbedContent,
)

from polymind.client.tui.app import PolymindApp
from polymind.client.tui.backend import CoreBackend, DummyBackend
from polymind.client.tui.widgets.modals import (
    ApprovalModal,
    ConfirmModal,
    DetailModal,
    FormModal,
    MessageModal,
)


def run(coro):
    """Run an async test body without requiring pytest-asyncio."""
    return asyncio.run(coro)


async def wait_until(predicate: Callable[[], bool], timeout: float = 5.0) -> None:
    """Wait for a worker-side effect to become visible."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("Timed out waiting for TUI action")


async def activate_tab(app: PolymindApp, pilot, page_id: str, tab_id: str) -> None:
    """Click a tab header so the real activation event flow runs."""
    tabs = app.query_one(f"#page-{page_id} TabbedContent", TabbedContent)
    for tab in tabs.query(Tab):
        if tab.id == f"--content-tab-{tab_id}":
            await pilot.click(tab)
            await pilot.pause()
            return
    raise AssertionError(f"Tab not found: {tab_id}")


# ── Application structure and navigation ────────────────────


def test_app_boots_with_all_pages():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            assert app.current_page == "dashboard"
            assert len(app.query(".screen-page")) == 12
            assert app.query_one("#sidebar")
            assert app.query_one("#status-bar")

    run(body())


def test_number_keys_and_letter_shortcuts_navigate():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        expected = {
            "1": "dashboard",
            "2": "models",
            "3": "hardware",
            "4": "runtime",
            "5": "pipelines",
            "6": "confidence",
            "7": "library",
            "8": "config",
            "9": "skills",
            "0": "agent",
            "d": "diagnostics",
            "c": "console",
        }
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause()
            for key, page_id in expected.items():
                await pilot.press(key)
                await pilot.pause()
                assert app.current_page == page_id
                page = app.query_one(f"#page-{page_id}")
                assert page.has_class("screen-page-active")

    run(body())


def test_sidebar_selection_switches_page():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            sidebar = app.query_one("#nav-list", OptionList)
            sidebar.focus()
            index = next(
                index
                for index in range(sidebar.option_count)
                if sidebar.get_option_at_index(index).id == "library"
            )
            sidebar.highlighted = index
            sidebar.action_select()
            await pilot.pause()
            assert app.current_page == "library"

    run(body())


def test_help_modal_opens_and_closes():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            await pilot.press("question_mark")
            await pilot.pause()
            assert isinstance(app.screen, MessageModal)
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, MessageModal)

    run(body())


def test_dashboard_summary_cards_and_quick_actions():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause()
            assert "3" in str(app.query_one("#dash-models").content)
            assert "available" in str(app.query_one("#dash-hardware").content)
            await pilot.click("#quick-models")
            await pilot.pause()
            assert app.current_page == "models"
            app.show_page("dashboard")
            await pilot.pause()
            await pilot.click("#quick-diagnostics")
            await pilot.pause()
            assert app.current_page == "diagnostics"

    run(body())


def test_every_screen_populates_tables_with_dummy_data():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        expected = {
            "models": {"models-table": 3},
            "runtime": {"runtime-table": 2},
            "confidence": {"confidence-table": 3, "confidence-domains": 3},
            "library": {"library-domains": 3, "library-suites": 3, "library-categories": 3},
            "skills": {"skills-table": 3, "agent-skills-table": 2, "mcp-table": 2},
            "diagnostics": {"doctor-table": 5, "demo-table": 2, "capability-table": 3},
        }
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause()
            for page_id, tables in expected.items():
                app.show_page(page_id)
                await pilot.pause()
                for table_id, count in tables.items():
                    table = app.query_one(f"#{table_id}", DataTable)
                    assert table.row_count == count, (page_id, table_id)

    run(body())


# ── Models ──────────────────────────────────────────────────


def test_model_search_and_download_form():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(160, 55)) as pilot:
            await pilot.pause()
            app.show_page("models")
            await pilot.pause()
            await activate_tab(app, pilot, "models", "models-tab-search")
            await pilot.pause()
            app.query_one("#models-query", Input).value = "qwen"
            app.query_one("#models-limit", Input).value = "10"
            app.query_one("#models-quant", Input).value = "Q4_K_M"
            app.query_one("#models-max-size", Input).value = "5GiB"
            app.query_one("#models-author", Input).value = "meta"
            app.query_one("#models-min-size", Input).value = "1GiB"
            await pilot.click("#models-search")
            await wait_until(lambda: any(call[0] == "search_models" for call in backend.calls))
            table = app.query_one("#models-search-table", DataTable)
            assert table.row_count == 3
            assert backend.calls[-1] == (
                "search_models",
                ("qwen", 10, "Q4_K_M", "5GiB", "meta", "1GiB", "downloads"),
                {},
            )

            table.move_cursor(row=0)
            await pilot.pause()
            await pilot.click("#models-download")
            await pilot.pause()
            assert isinstance(app.screen, FormModal)
            assert app.screen.query_one("#field-repo_id", Input).value == "demo/llama-3-GGUF"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "download_model" for call in backend.calls))
            assert backend.calls[-1][1] == (
                "demo/llama-3-GGUF",
                "llama-3-Q4_K_M.gguf",
                "",
            )

    run(body())


def test_model_delete_confirmation_and_maintenance():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(160, 55)) as pilot:
            await pilot.pause()
            app.show_page("models")
            await pilot.pause()
            table = app.query_one("#models-table", DataTable)
            table.move_cursor(row=0)
            await pilot.click("#models-delete")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmModal)
            await pilot.click("#modal-confirm")
            await wait_until(lambda: any(call[0] == "delete_model" for call in backend.calls))
            assert backend.calls[-1][1] == ("1",)

            await pilot.click("#models-scan-dir")
            await pilot.pause()
            assert isinstance(app.screen, FormModal)
            app.screen.query_one("#field-directory", Input).value = "/tmp/models"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "scan_models" for call in backend.calls))
            assert backend.calls[-1][1] == ("/tmp/models", False)

            await activate_tab(app, pilot, "models", "models-tab-maintenance")
            await pilot.pause()
            await pilot.click("#models-scan-all")
            await wait_until(lambda: any(call[0] == "scan_models" for call in backend.calls))
            assert backend.calls[-1][1] == ("", True)

            await pilot.click("#models-migrate")
            await pilot.pause()
            assert isinstance(app.screen, FormModal)
            app.screen.query_one("#field-source", Input).value = "/old/models"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "migrate_models" for call in backend.calls))
            assert backend.calls[-1][1] == ("/old/models",)

    run(body())


# ── Hardware, runtime, pipelines ────────────────────────────


def test_hardware_scan_and_validation_actions():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause()
            app.show_page("hardware")
            await pilot.pause()
            summary = app.query_one("#hardware-summary")
            assert "Demo GPU" in str(summary.content)
            await activate_tab(app, pilot, "hardware", "hardware-tab-validation")
            await pilot.pause()
            await pilot.click("#hardware-scan")
            await pilot.pause(0.2)
            await pilot.click("#hardware-validate")
            await pilot.pause(0.2)

    run(body())


def test_runtime_profile_detail_validation_optimization_and_chat():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(170, 55)) as pilot:
            await pilot.pause()
            app.show_page("runtime")
            await pilot.pause()
            table = app.query_one("#runtime-table", DataTable)
            assert table.row_count == 2
            table.move_cursor(row=0)
            await pilot.click("#runtime-show")
            await pilot.pause()
            assert isinstance(app.screen, DetailModal)
            await pilot.press("escape")
            await pilot.pause()

            await pilot.click("#runtime-validate")
            await wait_until(lambda: any(call[0] == "validate_runtime" for call in backend.calls))
            assert backend.calls[-1][1] == ("1",)

            await activate_tab(app, pilot, "runtime", "runtime-tab-optimize")
            await pilot.pause()
            app.query_one("#runtime-model", Select).value = "1"
            await pilot.click("#runtime-optimize")
            await wait_until(lambda: any(call[0] == "optimize_runtime" for call in backend.calls))
            assert backend.calls[-1][1] == ("1", False, "default", False)

            await activate_tab(app, pilot, "runtime", "runtime-tab-chat")
            await pilot.pause()
            app.query_one("#runtime-chat-model", Select).value = "2"
            app.query_one("#runtime-prompt", Input).value = "hello"
            await pilot.click("#runtime-send")
            await wait_until(lambda: any(call[0] == "chat" for call in backend.calls))
            assert backend.calls[-1][1] == ("2", "hello")

    run(body())


def test_pipeline_roles_quick_run_and_status():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(170, 55)) as pilot:
            await pilot.pause()
            app.show_page("pipelines")
            await pilot.pause()
            assert "3 installed models" in str(app.query_one("#pipeline-status").content)
            app.query_one("#pipeline-prompt", Input).value = "build a feature"
            await pilot.click("#pipeline-quick")
            await wait_until(lambda: any(call[0] == "run_quick" for call in backend.calls))
            assert backend.calls[-1][1] == ("build a feature", "")

            await pilot.click("#pipeline-roles")
            await pilot.pause()
            assert isinstance(app.screen, FormModal)
            app.screen.query_one("#field-decomposer", Input).value = "1"
            app.screen.query_one("#field-judge", Input).value = "2"
            await pilot.click("#modal-submit")
            await pilot.pause()
            summary = app.query_one("#pipeline-role-summary")
            assert "decomposer=1" in str(summary.content)
            await pilot.click("#pipeline-run")
            await wait_until(lambda: any(call[0] == "run_pipeline" for call in backend.calls))
            assert backend.calls[-1][1][0] == "build a feature"
            assert backend.calls[-1][1][1] == {"decomposer": "1", "judge": "2"}

    run(body())


# ── Confidence and library ──────────────────────────────────


def test_confidence_detail_reset_and_compute():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(170, 55)) as pilot:
            await pilot.pause()
            app.show_page("confidence")
            await pilot.pause()
            table = app.query_one("#confidence-table", DataTable)
            table.move_cursor(row=0)
            await pilot.click("#confidence-detail")
            await pilot.pause()
            assert isinstance(app.screen, DetailModal)
            await pilot.press("escape")
            await pilot.pause()

            await pilot.click("#confidence-reset")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmModal)
            await pilot.click("#modal-confirm")
            await wait_until(lambda: any(call[0] == "reset_confidence" for call in backend.calls))
            assert backend.calls[-1][1] == ("1",)

            await activate_tab(app, pilot, "confidence", "confidence-tab-compute")
            await pilot.pause()
            app.query_one("#confidence-model", Select).value = "2"
            app.query_one("#confidence-domain", Select).value = "coding"
            await pilot.click("#confidence-compute")
            await wait_until(lambda: any(call[0] == "compute_confidence" for call in backend.calls))
            assert backend.calls[-1][1] == ("2", "coding", False)

    run(body())


def test_library_domain_and_suite_forms():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.pause()
            app.show_page("library")
            await pilot.pause()
            await pilot.click("#library-domain-create")
            await pilot.pause()
            assert isinstance(app.screen, FormModal)
            app.screen.query_one("#field-id", Input).value = "custom"
            app.screen.query_one("#field-name", Input).value = "Custom"
            app.screen.query_one("#field-description", Input).value = "A domain"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "create_domain" for call in backend.calls))
            assert backend.calls[-1][1] == ("custom", "Custom", "A domain")

            await pilot.click("#library-domain-import")
            await pilot.pause()
            app.screen.query_one("#field-path", Input).value = "/tmp/domain.yaml"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "import_domain" for call in backend.calls))
            assert backend.calls[-1][1] == ("/tmp/domain.yaml",)

            await activate_tab(app, pilot, "library", "library-tab-suites")
            await pilot.pause()
            await pilot.click("#library-suite-create")
            await pilot.pause()
            app.screen.query_one("#field-domain_id", Input).value = "custom"
            app.screen.query_one("#field-suite_id", Input).value = "core"
            app.screen.query_one("#field-name", Input).value = "Core"
            app.screen.query_one("#field-difficulty", Select).value = "hard"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "create_suite" for call in backend.calls))
            assert backend.calls[-1][1][:3] == ("custom", "core", "Core")
            assert backend.calls[-1][1][4] == "hard"

            await pilot.click("#library-question-add")
            await pilot.pause()
            app.screen.query_one("#field-domain_id", Input).value = "custom"
            app.screen.query_one("#field-suite_id", Input).value = "core"
            app.screen.query_one("#field-question_id", Input).value = "q1"
            app.screen.query_one("#field-prompt", Input).value = "Prompt"
            app.screen.query_one("#field-expected", Input).value = "Answer"
            app.screen.query_one("#field-evaluation", Select).value = "exact_match"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "add_question" for call in backend.calls))
            assert backend.calls[-1][1][:3] == ("custom", "core", "q1")
            assert backend.calls[-1][1][5] == "exact_match"

    run(body())


def test_library_category_clone_and_domain_delete():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.pause()
            app.show_page("library")
            await pilot.pause()
            await activate_tab(app, pilot, "library", "library-tab-categories")
            await pilot.pause()
            table = app.query_one("#library-categories", DataTable)
            table.move_cursor(row=0)
            await pilot.click("#library-category-clone")
            await pilot.pause()
            app.screen.query_one("#field-new_id", Input).value = "math2"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "clone_category" for call in backend.calls))
            assert backend.calls[-1][1] == ("math", "math2")

            await activate_tab(app, pilot, "library", "library-tab-domains")
            await pilot.pause()
            app.query_one("#library-domains", DataTable).move_cursor(row=2)
            await pilot.click("#library-domain-delete")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmModal)
            await pilot.click("#modal-confirm")
            await wait_until(lambda: any(call[0] == "delete_domain" for call in backend.calls))
            assert backend.calls[-1][1] == ("frontend",)

    run(body())


# ── Config, skills, diagnostics, agent, console ─────────────


def test_config_get_and_set_actions():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(170, 55)) as pilot:
            await pilot.pause()
            app.show_page("config")
            await pilot.pause()
            assert "Polymind Configuration" in str(app.query_one("#config-overview").content)
            await activate_tab(app, pilot, "config", "config-tab-get-set")
            await pilot.pause()
            app.query_one("#config-key", Input).value = "runtime.1.gpu_layers"
            await pilot.click("#config-get")
            await pilot.pause()
            assert "runtime.1.gpu_layers" in str(app.query_one("#config-get-output").content)
            app.query_one("#config-set-key", Input).value = "runtime.1.gpu_layers"
            app.query_one("#config-set-value", Input).value = "20"
            await pilot.click("#config-set")
            await wait_until(lambda: any(call[0] == "config_set" for call in backend.calls))
            assert backend.calls[-1][1] == ("runtime.1.gpu_layers", "20")

    run(body())


def test_config_logging_and_pipeline_setting_forms():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(170, 55)) as pilot:
            await pilot.pause()
            app.show_page("config")
            await pilot.pause()
            await activate_tab(app, pilot, "config", "config-tab-logging")
            await pilot.pause()
            await pilot.click("#config-logging-set")
            await pilot.pause()
            app.screen.query_one("#field-key", Select).value = "backup_count"
            app.screen.query_one("#field-value", Input).value = "7"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "logging_set" for call in backend.calls))
            assert backend.calls[-1][1] == ("backup_count", "7")

            await activate_tab(app, pilot, "config", "config-tab-pipeline")
            await pilot.pause()
            await pilot.click("#config-pipeline-set")
            await pilot.pause()
            app.screen.query_one("#field-key", Select).value = "max_retries"
            app.screen.query_one("#field-value", Input).value = "3"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "pipeline_set" for call in backend.calls))
            assert backend.calls[-1][1] == ("max_retries", "3")

    run(body())


def test_skills_inspect_toggle_test_and_install():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.pause()
            app.show_page("skills")
            await pilot.pause()
            table = app.query_one("#skills-table", DataTable)
            table.move_cursor(row=0)
            await pilot.click("#skills-show")
            await pilot.pause()
            assert isinstance(app.screen, DetailModal)
            await pilot.press("escape")
            await pilot.pause()
            await pilot.click("#skills-enable")
            await wait_until(lambda: any(call[0] == "toggle_skill" for call in backend.calls))
            assert backend.calls[-1][1] == ("read_file", True)

            table.move_cursor(row=2)
            await pilot.click("#skills-test")
            await pilot.pause()
            assert app.screen.query_one("#field-name", Input).value == "web_search"
            app.screen.query_one("#field-arguments", Input).value = '{"q": "x"}'
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "test_skill" for call in backend.calls))
            assert backend.calls[-1][1] == ("web_search", '{"q": "x"}')

            await pilot.click("#skills-install")
            await pilot.pause()
            app.screen.query_one("#field-path", Input).value = "/tmp/skill.py"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "install_skill" for call in backend.calls))
            assert backend.calls[-1][1] == ("/tmp/skill.py",)

    run(body())


def test_skills_agent_packages_and_mcp_actions():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.pause()
            app.show_page("skills")
            await pilot.pause()
            await activate_tab(app, pilot, "skills", "skills-tab-agent")
            await pilot.pause()
            agent_table = app.query_one("#agent-skills-table", DataTable)
            agent_table.move_cursor(row=0)
            await pilot.click("#agent-skills-show")
            await pilot.pause()
            assert isinstance(app.screen, DetailModal)
            await pilot.press("escape")
            await pilot.pause()

            await activate_tab(app, pilot, "skills", "skills-tab-mcp")
            await pilot.pause()
            mcp_table = app.query_one("#mcp-table", DataTable)
            mcp_table.move_cursor(row=0)
            await pilot.click("#mcp-tools")
            await wait_until(lambda: any(call[0] == "mcp_tools" for call in backend.calls))
            assert isinstance(app.screen, DetailModal)
            await pilot.press("escape")
            await pilot.pause()
            await pilot.click("#mcp-disable")
            await wait_until(lambda: any(call[0] == "mcp_toggle" for call in backend.calls))
            assert backend.calls[-1][1] == ("filesystem", False)

            await pilot.click("#mcp-remove")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmModal)
            await pilot.click("#modal-confirm")
            await wait_until(lambda: any(call[0] == "mcp_remove" for call in backend.calls))
            assert backend.calls[-1][1] == ("filesystem",)

            await pilot.click("#mcp-add")
            await pilot.pause()
            app.screen.query_one("#field-name", Input).value = "new"
            app.screen.query_one("#field-command", Input).value = "npx"
            app.screen.query_one("#field-args", Input).value = "-y server"
            app.screen.query_one("#field-env", Input).value = '{"TOKEN": "x"}'
            app.screen.query_one("#field-headers", Input).value = '{"A": "b"}'
            app.screen.query_one("#field-timeout", Input).value = "45"
            await pilot.click("#modal-submit")
            await wait_until(lambda: any(call[0] == "mcp_add" for call in backend.calls))
            assert backend.calls[-1][1][:4] == ("new", "npx", "", "stdio")
            assert backend.calls[-1][1][5] == 45
            assert backend.calls[-1][1][7] == '{"TOKEN": "x"}'
            assert backend.calls[-1][1][8] == '{"A": "b"}'

    run(body())


def test_diagnostics_doctor_seed_and_capability_detail():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.pause()
            app.show_page("diagnostics")
            await pilot.pause()
            await pilot.click("#doctor-run")
            await pilot.pause()
            assert "4/5 checks passed" in str(app.query_one("#doctor-summary").content)

            await activate_tab(app, pilot, "diagnostics", "diagnostics-tab-demo")
            await pilot.pause()
            await pilot.click("#demo-seed")
            await wait_until(lambda: any(call[0] == "seed_demo" for call in backend.calls))
            assert backend.calls[-1][1] == (False,)
            await pilot.click("#demo-reset")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmModal)
            await pilot.click("#modal-confirm")
            await wait_until(
                lambda: sum(1 for call in backend.calls if call[0] == "seed_demo") == 2
            )
            assert backend.calls[-1][1] == (True,)

            await activate_tab(app, pilot, "diagnostics", "diagnostics-tab-capability")
            await pilot.pause()
            app.query_one("#capability-table", DataTable).move_cursor(row=0)
            await pilot.click("#capability-show")
            await pilot.pause()
            assert isinstance(app.screen, DetailModal)

    run(body())


def test_agent_chat_options_and_clear():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.pause()
            app.show_page("agent")
            await pilot.pause()
            await pilot.click("#agent-options")
            await pilot.pause()
            assert isinstance(app.screen, FormModal)
            app.screen.query_one("#field-model_id", Select).value = "1"
            app.screen.query_one("#field-tool_mode", Select).value = "native"
            app.screen.query_one("#field-max_steps", Input).value = "12"
            app.screen.query_one("#field-read_only", Switch).value = True
            app.screen.query_one("#field-network", Select).value = "off"
            app.screen.query_one("#field-no_mcp", Switch).value = True
            app.screen.query_one("#field-session", Input).value = "demo"
            app.screen.query_one("#field-continue_session", Switch).value = True
            app.screen.query_one("#field-verbose", Switch).value = True
            await pilot.click("#modal-submit")
            await pilot.pause()
            summary = str(app.query_one("#agent-options-summary").content)
            assert "native" in summary
            assert "Max steps: 12" in summary
            assert "Network: off" in summary
            assert "MCP: off" in summary
            app.query_one("#agent-prompt", Input).value = "hello agent"
            await pilot.click("#agent-send")
            await wait_until(lambda: any(call[0] == "agent_ask" for call in backend.calls))
            options = backend.calls[-1][1][1]
            assert backend.calls[-1][1][0] == "hello agent"
            assert options["model_id"] == "1"
            assert options["tool_mode"] == "native"
            assert options["max_steps"] == 12
            assert options["read_only"] is True
            assert options["network"] == "off"
            assert options["no_mcp"] is True
            assert options["session"] == "demo"
            assert options["continue_session"] is True
            assert options["verbose"] is True

            await pilot.click("#agent-clear")
            await pilot.pause()
            assert any(call[0] == "agent_reset" for call in backend.calls)

    run(body())


def test_agent_tool_calls_prompt_for_approval():
    async def body() -> None:
        class ApprovalBackend(DummyBackend):
            def __init__(self) -> None:
                super().__init__()
                self.decisions: list[object] = []

            def agent_ask(self, prompt, options=None):
                self._record("agent_ask", prompt, options or {})
                assert self.approval_handler is not None
                decision = self.approval_handler(
                    "write_file", "fs_write", {"path": "/tmp/outside.txt"}
                )
                self.decisions.append(decision)
                return f"decision={decision}"

        backend = ApprovalBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.pause()
            app.show_page("agent")
            await pilot.pause()
            app.query_one("#agent-prompt", Input).value = "write a file"
            await pilot.click("#agent-send")
            await wait_until(lambda: isinstance(app.screen, ApprovalModal))
            assert "write_file" in str(app.screen.query_one(".modal-message").content)
            await pilot.click("#modal-always")
            await wait_until(lambda: bool(backend.decisions))
            assert backend.decisions == ["always"]

    run(body())


def test_console_runs_commands_and_strips_prefix():
    async def body() -> None:
        backend = DummyBackend()
        app = PolymindApp(backend=backend)
        async with app.run_test(size=(170, 55)) as pilot:
            await pilot.pause()
            app.show_page("console")
            await pilot.pause()
            app.query_one("#console-command", Input).value = "polymind doctor"
            await pilot.click("#console-run")
            await wait_until(lambda: any(call[0] == "run_command" for call in backend.calls))
            assert backend.calls[-1][1] == ("doctor",)

    run(body())


# ── Reusable modals ─────────────────────────────────────────


def test_form_modal_returns_text_select_switch_and_blank():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            results: list[dict[str, object] | None] = []
            app.push_screen(
                FormModal(
                    "Example",
                    [
                        {"key": "name", "label": "Name", "value": "abc"},
                        {
                            "key": "pick",
                            "label": "Pick",
                            "type": "select",
                            "options": [("One", "1"), ("Two", "2")],
                            "value": "2",
                        },
                        {"key": "flag", "label": "Flag", "type": "switch", "value": True},
                    ],
                ),
                results.append,
            )
            await pilot.pause()
            await pilot.click("#modal-submit")
            await pilot.pause()
            assert results == [{"name": "abc", "pick": "2", "flag": True}]

            app.push_screen(
                FormModal(
                    "Blank",
                    [
                        {
                            "key": "pick",
                            "label": "Pick",
                            "type": "select",
                            "options": [("One", "1")],
                            "value": "",
                            "allow_blank": True,
                        }
                    ],
                ),
                results.append,
            )
            await pilot.pause()
            await pilot.click("#modal-submit")
            await pilot.pause()
            assert results[-1] == {"pick": ""}

    run(body())


def test_confirm_message_detail_and_approval_modals():
    async def body() -> None:
        app = PolymindApp(backend=DummyBackend())
        async with app.run_test(size=(140, 45)) as pilot:
            await pilot.pause()
            results: list[object] = []
            app.push_screen(ConfirmModal("Delete?", "Sure?"), results.append)
            await pilot.pause()
            await pilot.click("#modal-cancel")
            await pilot.pause()
            assert results == [False]

            app.push_screen(DetailModal("Detail", "Body"), results.append)
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            assert results[-1] is None

            app.push_screen(MessageModal("Message", "Body"))
            await pilot.pause()
            await pilot.click("#modal-close")
            await pilot.pause()

            app.push_screen(
                ApprovalModal("write_file", "fs_write", {"path": "/tmp/x"}),
                results.append,
            )
            await pilot.pause()
            await pilot.click("#modal-allow")
            await pilot.pause()
            assert results[-1] == "once"

            app.push_screen(
                ApprovalModal("shell", "shell", {"command": "git status"}),
                results.append,
            )
            await pilot.pause()
            await pilot.press("a")
            await pilot.pause()
            assert results[-1] == "always"

    run(body())


# ── Core backend integration ────────────────────────────────


def test_core_backend_reads_temporary_environment(tmp_polymind: Path):
    backend = CoreBackend()
    summary = backend.summary()
    assert summary["models"] == 0
    assert summary["hardware"] == "available"
    assert len(backend.doctor()) >= 6
    assert backend.list_models() == []
    assert "Test GPU" in backend.hardware_summary()
    assert "valid" in backend.validate_hardware().lower()
    assert backend.runtime_profiles() == []
    assert "No models installed" in backend.pipeline_status()
    assert backend.confidence_rows() == []
    assert len(backend.domains()) >= 2
    assert "Polymind Configuration" in backend.config_overview()
    assert "Total:" in backend.skills_status()


def test_core_backend_model_registry_actions(tmp_polymind: Path, mock_gguf: Path):
    from polymind.core.model.registry import ModelRegistry

    registry = ModelRegistry()
    model = registry.add(
        repo_id="demo/model",
        filename=mock_gguf.name,
        local_path=mock_gguf,
        size_bytes=mock_gguf.stat().st_size,
        quantization="Q4_K_M",
    )
    backend = CoreBackend()
    models = backend.list_models()
    assert len(models) == 1
    assert models[0].status == "available"
    assert models[0].id == str(model.id)
    assert backend.runtime_profiles()[0].status == "not optimized"
    assert str(model.id) in backend.pipeline_status()

    # Delete removes the file and registry entry.
    result = backend.delete_model(str(model.id))
    assert "Deleted" in result
    assert not mock_gguf.exists()
    assert backend.list_models() == []


def test_core_backend_domain_crud(tmp_polymind: Path):
    backend = CoreBackend()
    assert "Created domain" in backend.create_domain("temp", "Temporary", "x")
    assert any(domain.id == "temp" for domain in backend.domains())
    assert "Updated" in backend.update_domain("temp", aliases="a,b")
    assert "Created suite" in backend.create_suite("temp", "core", "Core")
    assert "Added question" in backend.add_question("temp", "core", "q1", "Prompt", "Answer")
    assert "q1" in backend.suite_detail("temp", "core")
    assert "Removed question" in backend.remove_question("temp", "core", "q1")
    assert "Deleted suite" in backend.delete_suite("temp", "core")
    assert "Cloned" in backend.clone_category("temp", "temp2")
    assert "Deleted domain" in backend.delete_domain("temp2")
    assert "Deleted domain" in backend.delete_domain("temp")


def test_core_backend_config_actions(tmp_polymind: Path):
    backend = CoreBackend()
    assert "max_concurrent" in backend.pipeline_summary()
    assert "logging.backup_count" in backend.logging_set("backup_count", "4")
    assert "pipeline.max_retries" in backend.pipeline_set("max_retries", "2")
    assert "4" in backend.logging_summary()
    assert "2" in backend.pipeline_summary()


def test_core_backend_mcp_add_env_and_headers(tmp_polymind: Path):
    from polymind.core.skills.registry import _load_mcp_config

    backend = CoreBackend()
    result = backend.mcp_add(
        "remote",
        url="https://example.com/mcp",
        transport="http",
        env='{"TOKEN": "x"}',
        headers='{"Authorization": "Bearer y"}',
        timeout=12,
        requires_approval=True,
    )
    assert "Added MCP server remote" in result
    config = _load_mcp_config()["remote"]
    assert config["env"] == {"TOKEN": "x"}
    assert config["headers"] == {"Authorization": "Bearer y"}
    assert config["transport"] == "http"
    assert config["timeout"] == 12
    assert config["requires_approval"] is True

    with pytest.raises(ValueError):
        backend.mcp_add("bad", command="npx", env="not-json")
    with pytest.raises(ValueError):
        backend.mcp_add("bad", command="npx", headers="[]")


def test_core_backend_rejects_invalid_operations(tmp_polymind: Path):
    backend = CoreBackend()
    with pytest.raises(ValueError):
        backend.delete_model("missing")
    with pytest.raises(ValueError):
        backend.update_domain("mathematics", name="nope")
    with pytest.raises(ValueError):
        backend.create_suite("temp", "core", "Core")
    with pytest.raises(ValueError):
        backend.config_get("unknown")
    with pytest.raises(ValueError):
        backend.logging_set("unknown", "1")
    with pytest.raises(ValueError):
        backend.pipeline_set("unknown", "1")


def test_dummy_backend_covers_every_page():
    backend = DummyBackend()
    assert backend.summary()["models"] == 3
    assert len(backend.doctor()) == 5
    assert len(backend.list_models()) == 3
    assert len(backend.search_models("demo")) == 3
    assert len(backend.runtime_profiles()) == 2
    assert len(backend.confidence_rows()) == 3
    assert len(backend.domains()) == 3
    assert len(backend.suites()) == 3
    assert len(backend.skills()) == 3
    assert len(backend.mcp_servers()) == 2
    assert len(backend.demo_rows()) == 2
    assert len(backend.capability_rows()) == 3
    assert "Pipeline" in backend.pipeline_status()
    assert "Demo GPU" in backend.hardware_summary()
    assert "Skill" in backend.skill_detail("read_file")
    assert "Quick response (1)" in backend.run_quick("x", "1")
