"""LLM provider adapters used by the agent loop.

The key job of :class:`LlamaProvider` is resilience. Many llama.cpp chat
templates do not support OpenAI tool calling. Instead of failing the whole
run, the provider detects that and transparently falls back to the text
tool-call protocol (the agent prompt already contains the format).
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    """Minimal protocol implemented by any chat-completion backend."""

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> dict: ...


class LlamaProvider:
    """Adapter for llama-cpp-python ``Llama`` objects."""

    def __init__(self, llm, *, native_tools: bool | None = None):
        self.llm = llm
        # None = unknown, True = supported, False = permanently disabled.
        self.native_tools_supported = native_tools

    def context_window(self) -> int:
        """Return the model context size when the backend exposes it."""
        try:
            return int(self.llm.n_ctx())
        except Exception:
            return 0

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> dict:
        kwargs: dict[str, Any] = {
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        use_native = bool(tools) and self.native_tools_supported is not False
        if use_native:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            return self._call(kwargs)
        except Exception as exc:
            if not use_native:
                raise

            # Some older llama-cpp-python builds accept tools but not
            # tool_choice. Retry with tools only before disabling native mode.
            if _mentions_tool_choice(exc):
                retry = dict(kwargs)
                retry.pop("tool_choice", None)
                try:
                    output = self._call(retry)
                    self.native_tools_supported = True
                    return output
                except Exception as retry_exc:
                    exc = retry_exc

            if _looks_like_unsupported_tools(exc):
                self.native_tools_supported = False
                fallback = dict(kwargs)
                fallback.pop("tools", None)
                fallback.pop("tool_choice", None)
                return self._call(fallback)

            # A successful tool-enabled call proves support; if the failure
            # is unrelated (OOM, invalid messages, etc.) do not mask it.
            raise

    def _call(self, kwargs: dict[str, Any]) -> dict:
        output = self.llm.create_chat_completion(**kwargs)
        if not isinstance(output, dict):
            # Streaming is not used by the agent. Surface a clear error rather
            # than a confusing attribute error later.
            raise TypeError(
                "Provider returned a streaming response; streaming is not supported here"
            )
        return output


def _looks_like_unsupported_tools(exc: Exception) -> bool:
    text = str(exc).lower()
    markers = (
        "does not support tool",
        "does not support function",
        "tool calling is not supported",
        "tools are not supported",
        "tool_choice",
        "tool call",
        "function calling",
        "chat_format",
        "chat format",
        "no jinja template",
        "jinja template",
        "unsupported content type",
    )
    return any(marker in text for marker in markers)


def _mentions_tool_choice(exc: Exception) -> bool:
    return "tool_choice" in str(exc).lower()
