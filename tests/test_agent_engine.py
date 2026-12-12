"""Tests for the production agent engine: parsing, native calls, fallback."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from polymind.core.skills.agent import AgentConfig, AgentLoop, LlamaProvider
from polymind.core.skills.parser import ToolCallParser, parse_tool_calls
from polymind.core.skills.registry import SkillRegistry
from polymind.core.skills.sandbox import SandboxConfig
from polymind.core.skills.types import ToolMode


class FakeProvider:
    """Deterministic chat provider for loop tests."""

    def __init__(self, responses, context_window: int = 0):
        self.responses = list(responses)
        self.calls: list[dict] = []
        self._context_window = context_window

    def complete(self, messages, tools=None, temperature=0.2, max_tokens=2048):
        self.calls.append(
            {
                "messages": deepcopy(messages),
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
    return SandboxConfig(
        allowed_dirs=[str(tmp_path)],
        network_allowed=False,
        default_timeout=10,
    )


# ── Parser ───────────────────────────────────────────────


class TestToolCallParser:
    def test_json_tag(self):
        call = ToolCallParser(["read_file"]).parse(
            'Reading.\n<tool_call>{"name": "read_file", "arguments": {"path": "a.py"}}</tool_call>'
        )
        assert call is not None
        assert call.name == "read_file"
        assert call.arguments == {"path": "a.py"}

    def test_xml_function_format(self):
        text = (
            "<tool_call><function=list_dir>"
            "<parameter=path>src</parameter>"
            "<parameter=pattern>*.py</parameter>"
            "</function></tool_call>"
        )
        call = ToolCallParser(["list_dir"]).parse(text)
        assert call is not None
        assert call.name == "list_dir"
        assert call.arguments["path"] == "src"
        assert call.arguments["pattern"] == "*.py"

    def test_react_format(self):
        text = 'Action: read_file\nAction Input: {"path": "README.md"}\nObservation:'
        call = ToolCallParser(["read_file"]).parse(text)
        assert call is not None
        assert call.arguments["path"] == "README.md"

    def test_python_call_format(self):
        call = ToolCallParser(["read_file"]).parse('read_file(path="a.py", limit=10)')
        assert call is not None
        assert call.arguments == {"path": "a.py", "limit": 10}

    def test_fenced_json(self):
        call = ToolCallParser(["shell"]).parse(
            '```json\n{"tool": "shell", "args": {"command": "ls"}}\n```'
        )
        assert call is not None
        assert call.name == "shell"

    def test_single_quotes_and_trailing_comma(self):
        call = ToolCallParser(["shell"]).parse(
            "<tool_call>{'name': 'shell', 'arguments': {'command': 'pwd',},}</tool_call>"
        )
        assert call is not None
        assert call.arguments["command"] == "pwd"

    def test_bare_json_with_known_tool(self):
        calls = parse_tool_calls(
            'Use this: {"name": "shell", "arguments": {"command": "date"}}',
            ["shell"],
        )
        assert calls and calls[0].name == "shell"

    def test_no_call(self):
        assert ToolCallParser(["shell"]).parse("Just a normal answer.") is None

    def test_malformed_json(self):
        assert ToolCallParser(["shell"]).parse("<tool_call>{name: bad}</tool_call>") is None


# ── Agent loop ───────────────────────────────────────────


class TestNativeAgent:
    def test_native_tool_call_flow(self, tmp_path):
        (tmp_path / "hello.txt").write_text("hello world")
        provider = FakeProvider(
            [
                {
                    "choices": [
                        {
                            "message": {
                                "content": "I will inspect the directory.",
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "list_dir",
                                            "arguments": '{"path": "."}',
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
                {"choices": [{"message": {"content": "The file is hello.txt."}}]},
            ]
        )
        agent = AgentLoop(
            provider,
            _registry(),
            _sandbox(tmp_path),
            AgentConfig(max_steps=4),
        )
        result = agent.run("List the files", {"working_dir": str(tmp_path)})

        assert result.success
        assert "hello.txt" in result.response
        assert "list_dir" in result.tools_used
        # The second model call must receive an OpenAI-style tool message.
        second_messages = provider.calls[1]["messages"]
        tool_messages = [m for m in second_messages if m.get("role") == "tool"]
        assert tool_messages and tool_messages[0]["tool_call_id"] == "call_1"
        assert "hello.txt" in tool_messages[0]["content"]

    def test_native_multiple_calls(self, tmp_path):
        (tmp_path / "a.txt").write_text("A")
        (tmp_path / "b.txt").write_text("B")
        provider = FakeProvider(
            [
                {
                    "choices": [
                        {
                            "message": {
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "c1",
                                        "type": "function",
                                        "function": {
                                            "name": "read_file",
                                            "arguments": '{"path": "a.txt"}',
                                        },
                                    },
                                    {
                                        "id": "c2",
                                        "type": "function",
                                        "function": {
                                            "name": "read_file",
                                            "arguments": '{"path": "b.txt"}',
                                        },
                                    },
                                ],
                            }
                        }
                    ]
                },
                {"choices": [{"message": {"content": "Read both."}}]},
            ]
        )
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path), AgentConfig(max_steps=3))
        result = agent.run("Read a and b", {"working_dir": str(tmp_path)})

        assert result.success
        assert result.tools_used == ["read_file"]
        tool_messages = [m for m in provider.calls[1]["messages"] if m.get("role") == "tool"]
        assert len(tool_messages) == 2
        assert result.steps[0].tool_calls and len(result.steps[0].tool_calls) == 2

    def test_native_tool_arguments_error_retried(self, tmp_path):
        provider = FakeProvider(
            [
                {
                    "choices": [
                        {
                            "message": {
                                "tool_calls": [
                                    {
                                        "id": "c1",
                                        "function": {
                                            "name": "read_file",
                                            "arguments": "{not json}",
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                },
                {"choices": [{"message": {"content": "I could not read it."}}]},
            ]
        )
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path), AgentConfig(max_steps=3))
        result = agent.run("Read", {"working_dir": str(tmp_path)})
        assert result.success
        # Empty args -> missing required path observation, not a crash.
        assert result.steps[0].tool_result is not None
        assert not result.steps[0].tool_result.success


class TestPromptAgent:
    def test_prompt_tool_call_flow(self, tmp_path):
        (tmp_path / "note.txt").write_text("remember this")
        provider = FakeProvider(
            [
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    "I will read it.\n<tool_call>"
                                    '{"name": "read_file", "arguments": {"path": "note.txt"}}'
                                    "</tool_call>"
                                )
                            }
                        }
                    ]
                },
                {"choices": [{"message": {"content": "It says: remember this"}}]},
            ]
        )
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path), AgentConfig(max_steps=4))
        result = agent.run("Read note.txt", {"working_dir": str(tmp_path)})

        assert result.success
        assert "remember this" in result.response
        assert result.tools_used == ["read_file"]
        # Prompt mode feeds observations back as user messages.
        observations = [
            message
            for message in provider.calls[1]["messages"]
            if message.get("role") == "user"
            and str(message.get("content", "")).startswith("[Tool result:")
        ]
        assert observations and "remember this" in observations[0]["content"]

    def test_prompt_mode_does_not_send_native_tools(self, tmp_path):
        provider = FakeProvider([{"choices": [{"message": {"content": "hi"}}]}])
        agent = AgentLoop(
            provider,
            _registry(),
            _sandbox(tmp_path),
            AgentConfig(tool_mode=ToolMode.PROMPT.value),
        )
        agent.run("hello", {"working_dir": str(tmp_path)})
        assert provider.calls[0]["tools"] is None

    def test_auto_mode_sends_native_tools(self, tmp_path):
        provider = FakeProvider([{"choices": [{"message": {"content": "hi"}}]}])
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path))
        agent.run("hello", {"working_dir": str(tmp_path)})
        assert provider.calls[0]["tools"]

    def test_unknown_tool_suggests_known_name(self, tmp_path):
        provider = FakeProvider(
            [
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    '<tool_call>{"name": "read_fil", '
                                    '"arguments": {"path": "x"}}</tool_call>'
                                )
                            }
                        }
                    ]
                },
                {"choices": [{"message": {"content": "fixed"}}]},
            ]
        )
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path), AgentConfig(max_steps=3))
        result = agent.run("x", {"working_dir": str(tmp_path)})
        assert result.success
        assert "read_file" in (
            result.steps[0].tool_result.error if result.steps[0].tool_result else ""
        )

    def test_observation_truncation(self, tmp_path):
        (tmp_path / "big.txt").write_text("x" * 5000)
        provider = FakeProvider(
            [
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    '<tool_call>{"name": "read_file", '
                                    '"arguments": {"path": "big.txt"}}</tool_call>'
                                )
                            }
                        }
                    ]
                },
                {"choices": [{"message": {"content": "done"}}]},
            ]
        )
        agent = AgentLoop(
            provider,
            _registry(),
            _sandbox(tmp_path),
            AgentConfig(max_steps=3, max_observation_chars=600),
        )
        result = agent.run("read", {"working_dir": str(tmp_path)})
        assert result.success
        observation = [
            message
            for message in provider.calls[1]["messages"]
            if message.get("role") == "user"
            and str(message.get("content", "")).startswith("[Tool result:")
        ][0]["content"]
        assert len(observation) < 1200
        assert "truncated" in observation


class TestAgentLimitsAndHistory:
    def test_max_steps_stops_and_reports_failure(self, tmp_path):
        tool_response = {
            "choices": [
                {
                    "message": {
                        "content": (
                            '<tool_call>{"name": "list_dir", '
                            '"arguments": {"path": "."}}</tool_call>'
                        )
                    }
                }
            ]
        }
        provider = FakeProvider([tool_response] * 10)
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path), AgentConfig(max_steps=2))
        result = agent.run("loop", {"working_dir": str(tmp_path)})
        assert not result.success
        assert result.total_steps == 2
        assert result.error == "Max steps reached"

    def test_history_is_included(self, tmp_path):
        provider = FakeProvider([{"choices": [{"message": {"content": "second answer"}}]}])
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path))
        agent.run(
            "second question",
            {
                "working_dir": str(tmp_path),
                "history": [
                    {"role": "user", "content": "first question"},
                    {"role": "assistant", "content": "first answer"},
                ],
            },
        )
        contents = [message.get("content") for message in provider.calls[0]["messages"]]
        assert "first question" in contents
        assert "second question" in contents

    def test_context_window_drops_old_history(self, tmp_path):
        filler = "x" * 3000
        provider = FakeProvider(
            [{"choices": [{"message": {"content": "ok"}}]}],
            context_window=2600,
        )
        agent = AgentLoop(provider, _registry(), _sandbox(tmp_path))
        history = [
            {"role": "user", "content": "first message"},
            {"role": "assistant", "content": "middle-marker one " + filler},
            {"role": "user", "content": "middle-marker two " + filler},
            {"role": "assistant", "content": "middle-marker three " + filler},
            {"role": "user", "content": "recent message " + filler},
        ]
        result = agent.run(
            "new task",
            {"working_dir": str(tmp_path), "history": history},
        )
        assert result.success
        sent = [str(message.get("content", "")) for message in provider.calls[0]["messages"]]
        joined = "\n".join(sent)
        assert "new task" in joined
        assert "middle-marker" not in joined
        # system prompt, first history, recent history, and the new task survive.
        assert len(sent) == 4

    def test_tool_mode_off(self, tmp_path):
        provider = FakeProvider([{"choices": [{"message": {"content": "plain"}}]}])
        agent = AgentLoop(
            provider,
            _registry(),
            _sandbox(tmp_path),
            AgentConfig(tool_mode=ToolMode.OFF.value),
        )
        result = agent.run("hi", {"working_dir": str(tmp_path)})
        assert result.success
        assert provider.calls[0]["tools"] is None

    def test_events_are_emitted(self, tmp_path):
        events = []
        provider = FakeProvider(
            [
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    '<tool_call>{"name": "list_dir", '
                                    '"arguments": {"path": "."}}</tool_call>'
                                )
                            }
                        }
                    ]
                },
                {"choices": [{"message": {"content": "done"}}]},
            ]
        )
        agent = AgentLoop(
            provider,
            _registry(),
            _sandbox(tmp_path),
            AgentConfig(max_steps=3, event_callback=events.append),
        )
        agent.run("list", {"working_dir": str(tmp_path)})
        types = {event.type for event in events}
        assert {"thinking", "tool_call", "tool_result", "final"} <= types


class TestLlamaProviderFallback:
    def test_tool_choice_retry_then_prompt_fallback(self):
        calls: list[dict] = []

        class FakeLlama:
            def create_chat_completion(self, **kwargs):
                calls.append(kwargs)
                if "tool_choice" in kwargs:
                    raise ValueError("tool_choice is not supported by this chat format")
                if "tools" in kwargs:
                    raise ValueError("chat format does not support tools")
                return {"choices": [{"message": {"content": "fallback answer"}}]}

        provider = LlamaProvider(FakeLlama())
        result = provider.complete(
            [{"role": "user", "content": "hi"}],
            tools=[{"type": "function", "function": {"name": "x"}}],
        )

        assert result["choices"][0]["message"]["content"] == "fallback answer"
        assert provider.native_tools_supported is False
        assert "tools" not in calls[-1]
        assert len(calls) == 3

        # Subsequent calls go straight to the text protocol.
        provider.complete([{"role": "user", "content": "again"}], tools=[{"type": "function"}])
        assert "tools" not in calls[-1]

    def test_unrelated_errors_are_not_masked(self):
        class FakeLlama:
            def create_chat_completion(self, **kwargs):
                raise RuntimeError("out of memory")

        provider = LlamaProvider(FakeLlama())
        try:
            provider.complete([], tools=[{"type": "function"}])
        except RuntimeError as exc:
            assert "out of memory" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("RuntimeError should propagate")
