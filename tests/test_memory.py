"""Tests for memory management, context compaction, and session persistence."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from polymind.client.cli.agent_runtime import AgentOptions, AgentRuntime, _handle_slash
from polymind.core.skills.agent import AgentConfig, AgentLoop
from polymind.core.skills.memory import (
    COMPACTION_SYSTEM_PROMPT,
    ContextCompactor,
    MemoryConfig,
    MemoryStore,
    SessionState,
    SessionStore,
    TokenEstimator,
    extract_history,
    extract_memories,
    extract_summary,
    is_observation_message,
    is_summary_message,
    is_turn_start,
    make_summary_message,
    split_preamble_turns,
)
from polymind.core.skills.registry import SkillRegistry
from polymind.core.skills.sandbox import SandboxConfig
from polymind.core.skills.types import AgentResult


class FakeProvider:
    """Scripted chat provider that also answers summarization calls."""

    def __init__(self, responses, context_window: int = 0, summary: str = "SUMMARY"):
        self.responses = list(responses)
        self.calls: list[dict] = []
        self.summaries: list[dict] = []
        self._context_window = context_window
        self._summary = summary

    def complete(self, messages, tools=None, temperature=0.2, max_tokens=2048):
        if tools is None and temperature == 0.0:
            self.summaries.append({"messages": messages, "max_tokens": max_tokens})
            return {"choices": [{"message": {"content": self._summary}}]}
        self.calls.append(
            {
                "messages": [dict(message) for message in messages],
                "tools": tools,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        )
        if not self.responses:
            return {"choices": [{"message": {"content": "done"}}]}
        return self.responses.pop(0)

    def context_window(self) -> int:
        return self._context_window


def _registry() -> SkillRegistry:
    registry = SkillRegistry(include_mcp=False)
    registry.discover()
    return registry


def _sandbox(tmp_path: Path) -> SandboxConfig:
    return SandboxConfig(allowed_dirs=[str(tmp_path)], network_allowed=False)


def _turn(index: int, text: str = "x") -> list[dict]:
    return [
        {"role": "user", "content": f"request {index}"},
        {"role": "assistant", "content": f"marker-{index} " + text * 600},
        {"role": "tool", "tool_call_id": f"c{index}", "content": "observation " + text * 400},
    ]


# ── Tokens and message shapes ─────────────────────────────


class TestTokenEstimator:
    def test_empty_and_ascii(self):
        estimator = TokenEstimator()
        assert estimator.count_text("") == 0
        assert 5 <= estimator.count_text("hello world, this is a test") <= 12

    def test_cjk_costs_more_per_character(self):
        estimator = TokenEstimator()
        ascii_tokens = estimator.count_text("a" * 60)
        cjk_tokens = estimator.count_text("你" * 60)
        assert cjk_tokens > ascii_tokens

    def test_message_cache_and_invalidation(self):
        estimator = TokenEstimator()
        message = {"role": "user", "content": "hello"}
        first = estimator.count_message(message)
        second = estimator.count_message(message)
        assert first == second
        assert estimator.stats["hits"] == 1

        message["content"] = "hello " + "x" * 200
        assert estimator.count_message(message) > first
        assert estimator.stats["misses"] == 2

    def test_tool_calls_are_counted(self):
        estimator = TokenEstimator()
        plain = {"role": "assistant", "content": "call"}
        rich = {
            "role": "assistant",
            "content": "call",
            "tool_calls": [
                {"id": "1", "function": {"name": "read_file", "arguments": '{"path":"a"}'}}
            ],
        }
        assert estimator.count_message(rich) > estimator.count_message(plain)


class TestMessageShapes:
    def test_classification(self):
        assert is_summary_message(make_summary_message("summary"))
        assert not is_summary_message({"role": "user", "content": "hello"})
        assert is_observation_message({"role": "tool", "content": "x"})
        assert is_observation_message({"role": "user", "content": "[Tool result: x]"})
        assert is_observation_message(
            {"role": "user", "content": "Your previous response did not contain a valid tool call"}
        )
        assert is_turn_start({"role": "user", "content": "hello"})
        assert not is_turn_start({"role": "user", "content": "[Tool error: x]"})
        assert not is_turn_start({"role": "assistant", "content": "hi"})

    def test_split_keeps_tool_pairs_together(self):
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "first"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "1", "function": {"name": "x", "arguments": "{}"}}],
            },
            {"role": "tool", "tool_call_id": "1", "content": "result"},
            {"role": "assistant", "content": "done"},
            {"role": "user", "content": "second"},
        ]
        preamble, turns = split_preamble_turns(messages)
        assert preamble == [messages[0]]
        assert len(turns) == 2
        assert len(turns[0]) == 4
        assert turns[0][2]["role"] == "tool"

    def test_extract_summary_and_history(self):
        messages = [
            {"role": "system", "content": "sys"},
            make_summary_message("earlier facts"),
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "old answer"},
            {"role": "user", "content": "new"},
            {"role": "assistant", "content": '<tool_call>{"name": "x"}</tool_call>'},
            {"role": "user", "content": "[Tool result: ok]"},
            {"role": "assistant", "content": "new answer"},
            {"role": "user", "content": "in progress"},
        ]
        assert extract_summary(messages) == "earlier facts"
        history = extract_history(messages)
        assert history == [
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "old answer"},
            {"role": "user", "content": "new"},
            {"role": "assistant", "content": "new answer"},
        ]


# ── Compaction ────────────────────────────────────────────


class TestContextCompactor:
    def test_noop_below_threshold(self):
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ]
        compactor = ContextCompactor(MemoryConfig())
        outcome = compactor.compact(messages, budget_tokens=100_000)
        assert not outcome.compacted
        assert outcome.method == "none"
        assert len(messages) == 3

    def test_stubs_old_observations_without_llm(self):
        messages = [{"role": "system", "content": "sys"}]
        for index in range(5):
            messages.extend(_turn(index))
        compactor = ContextCompactor(MemoryConfig(preserve_turns=2, observation_keep_chars=100))
        outcome = compactor.compact(messages, budget_tokens=100_000)
        assert outcome.compacted
        assert outcome.method == "pruned"
        assert outcome.observations_stubbed >= 3
        old_tool = [m for m in messages if m.get("role") == "tool" and "elided" in m["content"]]
        assert old_tool
        # The newest turn keeps its full observation.
        assert any(
            m.get("content") == "observation " + "x" * 400
            for m in messages
            if m.get("role") == "tool"
        )

    def test_stubbing_below_threshold_skips_summarizer(self):
        messages = [{"role": "system", "content": "sys"}]
        for index in range(5):
            messages.extend(_turn(index))
        called: list[str] = []

        def summarizer(transcript: str, max_tokens: int) -> str:
            called.append(transcript)
            return "summary"

        compactor = ContextCompactor(MemoryConfig(preserve_turns=2, observation_keep_chars=100))
        outcome = compactor.compact(
            messages,
            budget_tokens=100_000,
            summarizer=summarizer,
        )
        assert outcome.method == "pruned"
        assert outcome.observations_stubbed >= 3
        assert called == []

    def test_summarizes_old_turns_and_keeps_recent(self):
        messages = [{"role": "system", "content": "sys"}]
        for index in range(6):
            messages.extend(_turn(index))
        messages.append({"role": "user", "content": "current task"})

        summaries: list[str] = []

        def summarizer(transcript: str, max_tokens: int) -> str:
            summaries.append(transcript)
            return "## Goal\nBuild the feature.\n## Open tasks\n- test it"

        compactor = ContextCompactor(MemoryConfig(preserve_turns=2, summary_max_tokens=80))
        outcome = compactor.compact(
            messages,
            budget_tokens=1200,
            summarizer=summarizer,
        )
        assert outcome.compacted
        assert outcome.method == "summarized"
        assert summaries
        assert "marker-0" in summaries[0]
        assert "current task" in str(messages[-1]["content"])

        summary = extract_summary(messages)
        assert "Build the feature" in summary
        assert messages[0] == {"role": "system", "content": "sys"}
        assert is_summary_message(messages[1])
        joined = "\n".join(str(m.get("content", "")) for m in messages)
        assert "marker-0" not in joined
        assert "current task" in joined

    def test_rolling_summary_reuses_previous_summary(self):
        messages = [
            {"role": "system", "content": "sys"},
            make_summary_message("old summary text"),
        ]
        for index in range(5):
            messages.extend(_turn(index))
        captured: list[str] = []

        def summarizer(transcript: str, max_tokens: int) -> str:
            captured.append(transcript)
            return "new rolling summary"

        compactor = ContextCompactor(MemoryConfig(preserve_turns=1, summary_max_tokens=50))
        outcome = compactor.compact(messages, budget_tokens=1200, summarizer=summarizer)
        assert outcome.method == "summarized"
        assert "old summary text" in captured[0]
        assert extract_summary(messages) == "new rolling summary"

    def test_summarizer_failure_falls_back_to_dropping(self):
        messages = [{"role": "system", "content": "sys"}]
        for index in range(5):
            messages.extend(_turn(index))
        messages.append({"role": "user", "content": "latest task"})

        def broken(transcript: str, max_tokens: int) -> str:
            raise RuntimeError("model unavailable")

        compactor = ContextCompactor(MemoryConfig(preserve_turns=1))
        outcome = compactor.compact(messages, budget_tokens=1200, summarizer=broken)
        assert outcome.compacted
        assert outcome.method == "dropped"
        assert outcome.error
        assert extract_summary(messages) == ""
        assert str(messages[-1]["content"]) == "latest task"

    def test_failure_keeps_previous_rolling_summary(self):
        messages = [
            {"role": "system", "content": "sys"},
            make_summary_message("older context"),
        ]
        for index in range(5):
            messages.extend(_turn(index))

        compactor = ContextCompactor(MemoryConfig(preserve_turns=1))

        def broken(transcript: str, max_tokens: int) -> str:
            raise RuntimeError("nope")

        outcome = compactor.compact(
            messages,
            budget_tokens=1200,
            summarizer=broken,
        )
        assert outcome.method == "dropped"
        assert extract_summary(messages) == "older context"

    def test_stubs_observations_within_a_single_turn(self):
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "one long task"},
        ]
        for index in range(4):
            messages.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"c{index}",
                            "function": {"name": "shell", "arguments": "{}"},
                        }
                    ],
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": f"c{index}",
                    "content": f"observation {index} " + "x" * 600,
                }
            )

        newest = messages[-1]["content"]
        compactor = ContextCompactor(MemoryConfig(preserve_turns=3, observation_keep_chars=100))
        outcome = compactor.compact(messages, budget_tokens=0)
        assert outcome.observations_stubbed == 3
        assert messages[-1]["content"] == newest
        stubbed = [
            message
            for message in messages[:-1]
            if message.get("role") == "tool" and "elided" in message["content"]
        ]
        assert len(stubbed) == 3

        snapshot = [dict(message) for message in messages]
        second = compactor.compact(messages, budget_tokens=0)
        assert second.observations_stubbed == 0
        assert messages == snapshot

    def test_never_separates_recent_tool_pair(self):
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "old answer"},
            {"role": "user", "content": "run it"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"id": "c1", "function": {"name": "shell", "arguments": "{}"}}],
            },
            {"role": "tool", "tool_call_id": "c1", "content": "ok"},
            {"role": "assistant", "content": "finished"},
        ]
        compactor = ContextCompactor(MemoryConfig(preserve_turns=1, summary_max_tokens=50))
        compactor.compact(
            messages,
            budget_tokens=400,
            summarizer=lambda transcript, max_tokens: "summary",
        )
        tool_index = next(i for i, m in enumerate(messages) if m.get("role") == "tool")
        assert messages[tool_index - 1].get("tool_calls")

    def test_force_compacts_below_threshold(self):
        messages = [{"role": "system", "content": "sys"}]
        for index in range(4):
            messages.extend(_turn(index, text="short "))
        compactor = ContextCompactor(MemoryConfig(preserve_turns=1))
        outcome = compactor.compact(
            messages,
            budget_tokens=1_000_000,
            summarizer=lambda transcript, max_tokens: "forced summary",
            force=True,
        )
        assert outcome.compacted
        assert outcome.method == "summarized"
        assert extract_summary(messages) == "forced summary"

    def test_budget_zero_only_prunes_old_observations(self):
        messages = []
        for index in range(5):
            messages.extend(_turn(index))
        compactor = ContextCompactor(MemoryConfig(preserve_turns=2, observation_keep_chars=100))
        outcome = compactor.compact(messages, budget_tokens=0)
        assert outcome.method == "pruned"
        assert outcome.observations_stubbed >= 1


# ── Long-term memory ──────────────────────────────────────


class TestMemoryStore:
    def test_add_dedupe_and_persist(self, tmp_path):
        path = tmp_path / "memory.json"
        store = MemoryStore(path)
        record, created = store.add("The project uses Python 3.12")
        assert created
        same, created_again = store.add("the project uses python 3.12")
        assert not created_again
        assert same.id == record.id
        assert len(store) == 1

        reloaded = MemoryStore(path)
        assert len(reloaded) == 1
        assert reloaded.list()[0].text == "The project uses Python 3.12"

    def test_search_is_relevant(self, tmp_path):
        store = MemoryStore(tmp_path / "memory.json")
        store.add("Tests use pytest and run with uv", kind="fact")
        store.add("User prefers dark mode terminals", kind="preference")
        store.add("The deployment target is Kubernetes", kind="fact")

        results = store.search("pytest")
        assert results[0].text.startswith("Tests use pytest")

        prompt = store.to_prompt("terminal preference")
        assert "dark mode" in prompt
        assert "Kubernetes" not in prompt

    def test_prompt_pins_preferences_even_without_overlap(self, tmp_path):
        store = MemoryStore(tmp_path / "memory.json")
        store.add("User prefers dark mode terminals", kind="preference")
        store.add("The deployment target is Kubernetes", kind="fact")
        prompt = store.to_prompt("completely unrelated request")
        assert "dark mode" in prompt
        assert "Kubernetes" not in prompt

    def test_forget_by_id_text_and_unique_substring(self, tmp_path):
        store = MemoryStore(tmp_path / "memory.json")
        first, _ = store.add("alpha fact")
        second, _ = store.add("beta fact")
        third, _ = store.add("gamma fact")

        assert store.forget(first.id[:6]) == 1
        assert store.forget("beta fact") == 1
        assert store.forget("gamma") == 1
        assert len(store) == 0
        assert second.id != third.id

    def test_cap_keeps_newest(self, tmp_path):
        store = MemoryStore(tmp_path / "memory.json", max_entries=10)
        for index in range(15):
            store.add(f"fact number {index}")
        assert len(store) == 10
        assert store.list()[0].text == "fact number 14"

    def test_extract_explicit_memories(self):
        text = (
            "Remember that the API key is in .env.\n"
            "I prefer concise answers.\n"
            "Always run ruff before committing.\n"
            "Never force-push main.\n"
            "My timezone is IST.\n"
            "```\nRemember this code example\n```"
        )
        memories = extract_memories(text)
        by_kind = {}
        for value, kind in memories:
            by_kind.setdefault(kind, []).append(value)

        assert any("API key" in value for value in by_kind["fact"])
        assert any("concise answers" in value for value in by_kind["preference"])
        assert any("Always run ruff" in value for value in by_kind["preference"])
        assert any("Never force-push" in value for value in by_kind["preference"])
        assert any("User's timezone is IST" in value for value in by_kind["fact"])
        assert not any("code example" in value for value, _ in memories)

    def test_capture_deduplicates(self, tmp_path):
        store = MemoryStore(tmp_path / "memory.json")
        first = store.capture("Remember that tests use uv.")
        second = store.capture("Remember that tests use uv.")
        assert len(first) == 1
        assert second == []
        assert len(store) == 1


# ── Sessions ──────────────────────────────────────────────


class TestSessionStore:
    def test_roundtrip_and_latest(self, tmp_path):
        store = SessionStore(tmp_path / "sessions")
        state = SessionState(
            id="2026-01-01_10-00-00_ab",
            model_id="1",
            summary="summary",
            history=[
                {"role": "user", "content": "hello"},
                {"role": "assistant", "content": "hi"},
            ],
        )
        path = store.save(state)
        assert path.exists()

        loaded = store.load(state.id)
        assert loaded is not None
        assert loaded.summary == "summary"
        assert loaded.turns == 1
        assert store.latest().id == state.id
        assert store.latest(model_id="2") is None

    def test_invalid_ids_cannot_escape(self, tmp_path):
        store = SessionStore(tmp_path / "sessions")
        with pytest.raises(ValueError):
            store.path_for("../../etc/passwd")
        assert store.load("../../etc/passwd") is None
        assert not store.delete("../../etc/passwd")

    def test_prune(self, tmp_path):
        store = SessionStore(tmp_path / "sessions")
        for index in range(4):
            store.save(
                SessionState(
                    id=f"session-{index}",
                    history=[{"role": "user", "content": str(index)}],
                )
            )
        assert store.prune(2) == 2
        assert len(store.list()) == 2

    def test_delete_removes_snapshot(self, tmp_path):
        store = SessionStore(tmp_path / "sessions")
        store.save(SessionState(id="delete-me"))
        assert store.load("delete-me") is not None
        assert store.delete("delete-me")
        assert store.load("delete-me") is None
        assert not store.delete("delete-me")

    def test_corrupt_file_is_ignored(self, tmp_path):
        directory = tmp_path / "sessions"
        directory.mkdir()
        (directory / "bad.json").write_text("{not json")
        store = SessionStore(directory)
        assert store.list() == []
        assert store.latest() is None

    def test_malformed_timestamps_are_tolerated(self, tmp_path):
        directory = tmp_path / "sessions"
        directory.mkdir()
        (directory / "good.json").write_text(
            json.dumps(
                {
                    "id": "good",
                    "created_at": "yesterday",
                    "updated_at": None,
                    "history": [
                        {"role": "user", "content": "hello"},
                        {"role": "system", "content": "ignored"},
                        "not a message",
                    ],
                }
            )
        )
        store = SessionStore(directory)
        state = store.load("good")
        assert state is not None
        assert state.created_at > 0
        assert state.history == [{"role": "user", "content": "hello"}]
        assert store.latest() is not None


# ── Agent loop integration ────────────────────────────────


class TestAgentCompactionIntegration:
    def _big_history(self, turns: int = 5) -> list[dict[str, str]]:
        filler = "x" * 2500
        history = []
        for index in range(turns):
            history.append({"role": "user", "content": f"old question {index}"})
            history.append({"role": "assistant", "content": f"marker-{index} " + filler})
        return history

    def test_summarizes_when_context_is_full(self, tmp_path):
        provider = FakeProvider(
            [{"choices": [{"message": {"content": "final answer"}}]}],
            context_window=2400,
            summary="## Goal\nkeep going",
        )
        agent = AgentLoop(
            provider,
            _registry(),
            _sandbox(tmp_path),
            AgentConfig(max_steps=2, summary_max_tokens=60),
        )
        result = agent.run(
            "current task",
            {"working_dir": str(tmp_path), "history": self._big_history()},
        )

        assert result.success
        assert provider.summaries, "summarizer should have been called"
        system_prompt = provider.summaries[0]["messages"][0]["content"]
        assert system_prompt == COMPACTION_SYSTEM_PROMPT
        assert "keep going" in extract_summary(result.messages)
        sent = "\n".join(
            str(message.get("content", "")) for message in provider.calls[0]["messages"]
        )
        assert "marker-0" not in sent

    def test_memory_prompt_and_input_summary_are_injected(self, tmp_path):
        provider = FakeProvider(
            [{"choices": [{"message": {"content": "ok"}}]}],
            context_window=100_000,
        )
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path))
        agent.run(
            "hello",
            {
                "working_dir": str(tmp_path),
                "memory_prompt": "- [preference] User prefers tabs",
                "summary": "earlier context",
            },
        )
        sent = provider.calls[0]["messages"]
        assert "Long-term memory" in sent[0]["content"]
        assert "User prefers tabs" in sent[0]["content"]
        assert is_summary_message(sent[1])
        assert "earlier context" in sent[1]["content"]

    def test_compaction_event_is_emitted(self, tmp_path):
        events = []
        provider = FakeProvider(
            [{"choices": [{"message": {"content": "ok"}}]}],
            context_window=2000,
            summary="summary",
        )
        agent = AgentLoop(
            provider,
            _registry(),
            _sandbox(tmp_path),
            AgentConfig(max_steps=2, event_callback=events.append),
        )
        agent.run(
            "task",
            {"working_dir": str(tmp_path), "history": self._big_history(6)},
        )
        assert any(event.type == "compaction" for event in events)


# ── Runtime persistence and recall ───────────────────────


class TestRuntimeMemory:
    def test_after_turn_persists_session_and_captures_memory(self, tmp_path, monkeypatch):
        monkeypatch.setenv("POLYMIND_ARTIFACT_DIR", str(tmp_path))
        runtime = AgentRuntime(AgentOptions(persist_session=True, model_id="1"))
        runtime.model = SimpleNamespace(id=1)
        runtime._memory_config = {
            "auto_capture": True,
            "max_memories": 100,
            "recall_limit": 5,
            "recall_chars": 500,
            "max_sessions": 10,
            "sessions": True,
        }
        runtime._setup_memory()
        runtime.session_store = SessionStore(tmp_path / "sessions")
        runtime._persist = True
        runtime.session_id = "test-session"

        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "Remember that tests use pytest"},
            {"role": "assistant", "content": "Noted."},
        ]
        runtime._after_turn(
            "Remember that tests use pytest",
            AgentResult(response="Noted.", messages=messages),
        )

        saved = runtime.session_store.load("test-session")
        assert saved is not None
        assert saved.history[-2]["content"] == "Remember that tests use pytest"
        assert saved.history[-1]["content"] == "Noted."
        assert runtime.memory_store is not None
        assert len(runtime.memory_store) == 1

    def test_ask_injects_recall_and_captures_preferences(self, tmp_path, monkeypatch):
        monkeypatch.setenv("POLYMIND_ARTIFACT_DIR", str(tmp_path))
        prompt = "How do I run the pytest suite? I prefer using uv."
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": "Use uv run pytest."},
        ]

        class RecordingAgent:
            def __init__(self, result):
                self.result = result
                self.context = None

            def run(self, prompt, context):
                self.context = context
                return self.result

        runtime = AgentRuntime(AgentOptions(quiet=True))
        runtime._memory_config = {
            "auto_capture": True,
            "max_memories": 100,
            "recall_limit": 5,
            "recall_chars": 500,
            "max_sessions": 10,
            "sessions": True,
        }
        runtime._setup_memory()
        assert runtime.memory_store is not None
        runtime.memory_store.add("Tests use pytest", kind="fact")
        recorder = RecordingAgent(AgentResult(response="Use uv run pytest.", messages=messages))
        runtime.agent = recorder
        runtime._loaded = True

        result = runtime.ask(prompt)
        assert result.response == "Use uv run pytest."
        assert recorder.context is not None
        assert "Tests use pytest" in recorder.context["memory_prompt"]
        assert runtime.history == [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": "Use uv run pytest."},
        ]
        captured = "\n".join(record.text for record in runtime.memory_store.list())
        assert "prefers using uv" in captured

    def test_slash_compact_forces_summary(self, tmp_path):
        provider = FakeProvider([], context_window=4096, summary="rolled summary")
        runtime = AgentRuntime(AgentOptions(quiet=True))
        runtime.registry = _registry()
        runtime.provider = provider
        runtime.agent = AgentLoop(
            provider,
            runtime.registry,
            _sandbox(tmp_path),
            AgentConfig(compaction_summarize=True),
        )
        runtime._loaded = True
        runtime.summary = "old summary"
        runtime._last_messages = [
            {"role": "system", "content": "sys"},
            make_summary_message("old summary"),
            {"role": "user", "content": "old request"},
            {"role": "assistant", "content": "old answer"},
            {"role": "user", "content": "new request"},
            {"role": "assistant", "content": "new answer"},
        ]

        assert _handle_slash(runtime, "/compact")
        assert runtime.summary == "rolled summary"
        assert runtime.history[-2:] == [
            {"role": "user", "content": "new request"},
            {"role": "assistant", "content": "new answer"},
        ]

    def test_no_persist_wins_over_explicit_session(self, tmp_path, monkeypatch):
        monkeypatch.setenv("POLYMIND_ARTIFACT_DIR", str(tmp_path))
        runtime = AgentRuntime(
            AgentOptions(
                session_id="ephemeral",
                persist_session=False,
                quiet=True,
            )
        )
        runtime.model = SimpleNamespace(id=1)
        runtime._memory_config = {"sessions": True}
        runtime.session_store = SessionStore(tmp_path / "sessions")
        runtime._configure_persistence()

        assert runtime._persist is False
        runtime._save_session()
        assert not (tmp_path / "sessions" / "ephemeral.json").exists()

    def test_restore_session_roundtrip(self, tmp_path, monkeypatch):
        monkeypatch.setenv("POLYMIND_ARTIFACT_DIR", str(tmp_path))
        store = SessionStore(tmp_path / "sessions")
        store.save(
            SessionState(
                id="resume-me",
                model_id="1",
                summary="old summary",
                history=[
                    {"role": "user", "content": "before"},
                    {"role": "assistant", "content": "answer"},
                ],
            )
        )
        runtime = AgentRuntime(AgentOptions(session_id="resume-me"))
        runtime.model = SimpleNamespace(id=1)
        runtime.session_store = store
        runtime._restore_session()
        assert runtime.summary == "old summary"
        assert runtime.history[-1]["content"] == "answer"

    def test_slash_memory_commands(self, tmp_path, monkeypatch):
        monkeypatch.setenv("POLYMIND_ARTIFACT_DIR", str(tmp_path))
        runtime = AgentRuntime(AgentOptions())
        runtime.registry = _registry()
        runtime.memory_store = MemoryStore(tmp_path / "memory.json")

        assert _handle_slash(runtime, "/remember tests use pytest")
        assert len(runtime.memory_store) == 1

        record = runtime.memory_store.list()[0]
        assert _handle_slash(runtime, f"/forget {record.id}")
        assert len(runtime.memory_store) == 0

        _handle_slash(runtime, "/remember deployment uses docker")
        assert _handle_slash(runtime, "/memory docker")
        assert _handle_slash(runtime, "/session")

    def test_compact_replaces_history_with_rolling_summary(self, tmp_path):
        provider = FakeProvider([], context_window=4096, summary="rolled summary")
        runtime = AgentRuntime(AgentOptions(quiet=True))
        runtime.registry = _registry()
        runtime.provider = provider
        runtime.agent = AgentLoop(
            provider,
            runtime.registry,
            _sandbox(tmp_path),
            AgentConfig(compaction_summarize=True),
        )
        runtime._loaded = True
        runtime.summary = "old summary"
        runtime.history = [
            {"role": "user", "content": "old request"},
            {"role": "assistant", "content": "old answer"},
            {"role": "user", "content": "new request"},
            {"role": "assistant", "content": "new answer"},
        ]
        runtime._last_messages = [
            {"role": "system", "content": "sys"},
            make_summary_message("old summary"),
            *runtime.history,
        ]

        outcome = runtime.compact()
        assert outcome is not None
        assert outcome.compacted
        assert outcome.method == "summarized"
        assert runtime.summary == "rolled summary"
        assert runtime.history == [
            {"role": "user", "content": "new request"},
            {"role": "assistant", "content": "new answer"},
        ]
        assert provider.summaries

    def test_no_memory_disables_compaction(self, tmp_path):
        runtime = AgentRuntime(AgentOptions(memory=False, quiet=True))
        runtime.model = SimpleNamespace(id=1)
        runtime.provider = FakeProvider([], context_window=4096)
        runtime.registry = _registry()
        runtime.sandbox_config = _sandbox(tmp_path)
        runtime._memory_config = {
            "compaction": True,
            "summarize": True,
            "sessions": False,
        }
        runtime._setup_memory()
        runtime._build_agent()
        assert runtime.agent is not None
        assert runtime.agent.config.compaction_enabled is False
        assert runtime.memory_store is None

    def test_malformed_fields_are_ignored(self, tmp_path):
        path = tmp_path / "memory.json"
        path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "memories": [
                        {"text": "valid note", "created_at": "bad", "hits": "many"},
                        {"text": ""},
                        "not a record",
                    ],
                }
            )
        )
        store = MemoryStore(path)
        assert len(store) == 1
        record = store.list()[0]
        assert record.text == "valid note"
        assert record.created_at > 0
        assert record.hits == 0

    def test_json_memory_file_shape(self, tmp_path):
        store = MemoryStore(tmp_path / "memory.json")
        store.add("hello world")
        payload = json.loads((tmp_path / "memory.json").read_text())
        assert payload["version"] == 1
        assert payload["memories"][0]["text"] == "hello world"
        assert not list(tmp_path.glob("*.tmp"))
