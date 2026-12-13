"""Memory management for agent sessions.

This module provides four cooperating pieces:

- :class:`TokenEstimator` — a fast, dependency-free token estimate with
  per-message caching so the agent does not re-tokenize its whole context on
  every step.
- :class:`ContextCompactor` — a cheap-first compaction pipeline. It first
  stubs old tool observations, then summarizes only the turns that fall
  outside the recent window. The summary is rolling: the next compaction
  reuses it instead of re-summarizing the entire conversation.
- :class:`MemoryStore` — durable, project-local notes (preferences, decisions,
  facts) with lexical recall and no embedding dependency.
- :class:`SessionStore` — atomic, resumable conversation snapshots.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from polymind.core.paths import artifact_dir

# ── Public constants ────────────────────────────────────────

SUMMARY_MARKER = "[Conversation summary — earlier turns compacted]"
SUMMARY_END = "[End of summary]"

OBSERVATION_PREFIXES = (
    "[Tool result:",
    "[Tool error:",
    "[Tool observation",
    "[Observation:",
    "Observation:",
    "The same tool call has been repeated",
    "Your previous response did not contain a valid tool call",
    "You have reached the tool-call limit",
)

COMPACTION_SYSTEM_PROMPT = """You compact conversation history for an autonomous \
agent. Write a dense, factual summary that lets the agent continue without the \
original messages.

Preserve, in this order:
1. The user's goal, constraints, and explicit preferences.
2. Decisions made and why.
3. Files and paths read, created, or modified, with outcomes.
4. Commands or tools run and their important results or errors.
5. Open tasks and the next concrete step.

Use short bullet points under these headings:
## Goal
## Decisions
## Files
## Results
## Open tasks

Never invent details. Never mention the summarization process. Output only the \
summary."""

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "but",
    "by",
    "for",
    "from",
    "has",
    "have",
    "i",
    "in",
    "is",
    "it",
    "its",
    "me",
    "my",
    "of",
    "on",
    "or",
    "our",
    "so",
    "that",
    "the",
    "their",
    "them",
    "then",
    "there",
    "these",
    "they",
    "this",
    "to",
    "was",
    "we",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "will",
    "with",
    "you",
    "your",
}

_TOKEN_RE = re.compile(r"[a-z0-9_][a-z0-9_.:/\\-]*")
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


# ── Token estimation ───────────────────────────────────────


class TokenEstimator:
    """Fast token estimate with a per-message fingerprint cache.

    Exact tokenizers cost more than they save for a local agent that compacts
    every few turns. This estimator is conservative (it overestimates rather
    than overflows) and uses ``str.isascii``-style classification without any
    external dependency.
    """

    __slots__ = ("_cache", "_hits", "_misses")

    def __init__(self) -> None:
        self._cache: dict[int, tuple[tuple[int, int, int, int], int]] = {}
        self._hits = 0
        self._misses = 0

    @property
    def stats(self) -> dict[str, int]:
        return {"hits": self._hits, "misses": self._misses, "cached": len(self._cache)}

    def count_text(self, text: str) -> int:
        """Estimate tokens for a string."""
        if not text:
            return 0
        if text.isascii():
            # English prose is ~4 chars/token; code is closer to 3.5.
            return max(1, int(len(text) / 3.5) + 1)

        non_ascii = sum(1 for char in text if ord(char) > 127)
        ascii_chars = len(text) - non_ascii
        # CJK is roughly one token per 1.2 characters; accented Latin is
        # closer to ASCII. 1.2 is a safe middle ground.
        return max(1, int(ascii_chars / 3.5 + non_ascii * 1.2) + 1)

    def count_message(self, message: dict[str, Any]) -> int:
        """Estimate tokens for one chat message, including tool calls."""
        key = id(message)
        content = _raw_content(message.get("content"))
        tool_calls = message.get("tool_calls")
        tool_text = ""
        if tool_calls:
            try:
                tool_text = json.dumps(tool_calls, ensure_ascii=False, default=str)
            except (TypeError, ValueError):
                tool_text = str(tool_calls)

        fingerprint = (
            len(content),
            len(tool_text),
            hash(content[:64]),
            hash(content[-64:]) if len(content) > 64 else hash(content),
        )
        cached = self._cache.get(key)
        if cached is not None and cached[0] == fingerprint:
            self._hits += 1
            return cached[1]

        self._misses += 1
        tokens = 4 + self.count_text(content) + self.count_text(tool_text)
        if len(self._cache) > 8192:
            self._cache.clear()
        self._cache[key] = (fingerprint, tokens)
        return tokens

    def count_messages(self, messages: list[dict[str, Any]]) -> int:
        return sum(self.count_message(message) for message in messages)

    def count_turns(self, turns: list[list[dict[str, Any]]]) -> int:
        return sum(self.count_messages(turn) for turn in turns)


def estimate_tokens(text: str) -> int:
    """Convenience wrapper for one-off estimates."""
    return TokenEstimator().count_text(text)


# ── Message helpers ────────────────────────────────────────


def _raw_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                parts.append(str(part.get("text", "")))
            else:
                parts.append(str(part))
        return "".join(parts)
    return str(content)


def message_text(message: dict[str, Any]) -> str:
    """Return a message's text content regardless of provider shape."""
    return _raw_content(message.get("content"))


def is_summary_message(message: dict[str, Any]) -> bool:
    return message.get("role") in ("user", "system") and message_text(message).lstrip().startswith(
        SUMMARY_MARKER
    )


def is_observation_message(message: dict[str, Any]) -> bool:
    """Tool results and internal agent nudges."""
    if message.get("role") == "tool":
        return True
    if message.get("role") != "user":
        return False
    return message_text(message).lstrip().startswith(OBSERVATION_PREFIXES)


def is_turn_start(message: dict[str, Any]) -> bool:
    return (
        message.get("role") == "user"
        and not is_observation_message(message)
        and not is_summary_message(message)
    )


def make_summary_message(summary: str) -> dict[str, str]:
    body = summary.strip()
    return {"role": "user", "content": f"{SUMMARY_MARKER}\n{body}\n{SUMMARY_END}"}


def _strip_summary(text: str) -> str:
    value = text.strip()
    if value.startswith(SUMMARY_MARKER):
        value = value[len(SUMMARY_MARKER) :].strip()
    if value.endswith(SUMMARY_END):
        value = value[: -len(SUMMARY_END)].strip()
    return value


def extract_summary(messages: list[dict[str, Any]]) -> str:
    """Return the newest rolling summary, or an empty string."""
    for message in reversed(messages):
        if is_summary_message(message):
            return _strip_summary(message_text(message))
    return ""


def split_preamble_turns(
    messages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[list[dict[str, Any]]]]:
    """Split into preamble (system + summaries) and user-started turns.

    Turns keep the entire assistant/tool sequence, so compaction never
    separates a native ``tool_calls`` message from its ``tool`` results.
    """
    preamble: list[dict[str, Any]] = []
    turns: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] | None = None

    for message in messages:
        if message.get("role") == "system" or is_summary_message(message):
            if current is not None:
                turns.append(current)
                current = None
            preamble.append(message)
        elif is_turn_start(message):
            if current is not None:
                turns.append(current)
            current = [message]
        elif current is None:
            current = [message]
        else:
            current.append(message)

    if current is not None:
        turns.append(current)
    return preamble, turns


def _contains_tool_call(text: str) -> bool:
    lowered = text.lower()
    return any(
        marker in lowered
        for marker in (
            "<tool_call",
            "<|tool_call|>",
            "<|python_tag|>",
            "[tool_calls]",
            "<function=",
            "\naction:",
            "action:",
        )
    )


def _visible_assistant_text(text: str) -> str:
    markers = (
        "<tool_call",
        "<|tool_call|>",
        "<|python_tag|>",
        "[TOOL_CALLS]",
        "<function=",
        "\nAction:",
        "Action:",
    )
    cut = len(text)
    for marker in markers:
        index = text.find(marker)
        if index >= 0:
            cut = min(cut, index)
    return text[:cut].strip()


def extract_history(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Extract completed user/assistant pairs for the next turn.

    Tool chatter is intentionally dropped; a completed pair already captures
    the outcome. An in-progress turn (user message with no final assistant
    answer) is not persisted.
    """
    history: list[dict[str, str]] = []
    pending_user = ""

    for message in messages:
        if message.get("role") == "system" or is_summary_message(message):
            continue
        if is_turn_start(message):
            pending_user = message_text(message).strip()
            continue
        if is_observation_message(message):
            continue
        if message.get("role") != "assistant":
            continue
        if message.get("tool_calls"):
            continue

        text = message_text(message)
        if _contains_tool_call(text):
            text = _visible_assistant_text(text)
        text = text.strip()
        if not pending_user or not text:
            continue
        history.append({"role": "user", "content": pending_user})
        history.append({"role": "assistant", "content": text})
        pending_user = ""

    return history


# ── Compaction ─────────────────────────────────────────────


@dataclass
class MemoryConfig:
    """Tuning knobs for compaction and recall."""

    compact_threshold: float = 0.80
    compact_target: float = 0.45
    preserve_turns: int = 3
    observation_keep_chars: int = 400
    summary_max_tokens: int = 400
    summary_input_tokens: int = 4096
    max_summary_chars: int = 4000
    min_compact_tokens: int = 512

    def __post_init__(self) -> None:
        self.compact_threshold = min(0.98, max(0.50, float(self.compact_threshold)))
        self.compact_target = min(
            self.compact_threshold - 0.05, max(0.10, float(self.compact_target))
        )
        self.preserve_turns = max(1, int(self.preserve_turns))
        self.observation_keep_chars = max(80, int(self.observation_keep_chars))
        self.summary_max_tokens = max(64, int(self.summary_max_tokens))
        self.summary_input_tokens = max(512, int(self.summary_input_tokens))
        self.max_summary_chars = max(400, int(self.max_summary_chars))
        self.min_compact_tokens = max(64, int(self.min_compact_tokens))

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> MemoryConfig:
        data = data or {}
        return cls(
            compact_threshold=float(data.get("compact_threshold", 0.80)),
            compact_target=float(data.get("compact_target", 0.45)),
            preserve_turns=int(data.get("preserve_turns", 3)),
            observation_keep_chars=int(data.get("observation_keep_chars", 400)),
            summary_max_tokens=int(data.get("summary_max_tokens", 400)),
            summary_input_tokens=int(data.get("summary_input_tokens", 4096)),
            max_summary_chars=int(data.get("max_summary_chars", 4000)),
            min_compact_tokens=int(data.get("min_compact_tokens", 512)),
        )


@dataclass
class CompactionOutcome:
    """Result of one compaction pass."""

    compacted: bool = False
    method: str = "none"
    before_tokens: int = 0
    after_tokens: int = 0
    messages_removed: int = 0
    observations_stubbed: int = 0
    summary_chars: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "compacted": self.compacted,
            "method": self.method,
            "before_tokens": self.before_tokens,
            "after_tokens": self.after_tokens,
            "messages_removed": self.messages_removed,
            "observations_stubbed": self.observations_stubbed,
            "summary_chars": self.summary_chars,
            "error": self.error,
        }


Summarizer = Callable[[str, int], str]


class ContextCompactor:
    """Cheap-first context compaction with rolling summaries."""

    def __init__(
        self,
        config: MemoryConfig | None = None,
        estimator: TokenEstimator | None = None,
    ) -> None:
        self.config = config or MemoryConfig()
        self.estimator = estimator or TokenEstimator()

    # -- public -------------------------------------------------

    def compact(
        self,
        messages: list[dict[str, Any]],
        *,
        budget_tokens: int,
        summarizer: Summarizer | None = None,
        force: bool = False,
    ) -> CompactionOutcome:
        """Compact ``messages`` in place and return statistics."""
        before = self.estimator.count_messages(messages)
        outcome = CompactionOutcome(before_tokens=before, after_tokens=before)

        # Always enforce the hard observation cap, even without a known
        # context window. This keeps long histories from growing forever.
        stubbed = self._stub_old_observations(messages)
        outcome.observations_stubbed = stubbed

        if budget_tokens <= 0:
            if stubbed:
                outcome.compacted = True
                outcome.method = "pruned"
                outcome.after_tokens = self.estimator.count_messages(messages)
            return outcome

        high = int(budget_tokens * self.config.compact_threshold)
        target = max(1, int(budget_tokens * self.config.compact_target))
        now = self.estimator.count_messages(messages)
        # Phase 1: reclaim space from old tool output without an LLM call.
        if not force and now <= max(high, self.config.min_compact_tokens):
            outcome.after_tokens = now
            if stubbed:
                outcome.compacted = True
                outcome.method = "pruned"
            return outcome

        # Phase 2: summarize turns outside the recent window. If the model
        # rejects summarization, fall back to dropping the oldest turns.
        preamble, turns = split_preamble_turns(messages)
        if len(turns) < 2:
            outcome.after_tokens = self.estimator.count_messages(messages)
            outcome.compacted = stubbed > 0
            outcome.method = "pruned" if stubbed else "none"
            return outcome

        system_messages = [m for m in preamble if m.get("role") == "system"]
        previous_summary = extract_summary(preamble)
        keep_count = self._choose_keep_count(
            turns,
            system_messages,
            previous_summary,
            target,
            summarizer is not None,
        )
        old_turns = turns[:-keep_count]
        recent_turns = turns[-keep_count:]

        summary = ""
        error = ""
        if summarizer is not None and old_turns:
            transcript = self._build_transcript(old_turns, previous_summary)
            transcript = self._truncate_transcript(transcript)
            summary_tokens = min(self.config.summary_max_tokens, max(64, budget_tokens // 2))
            try:
                summary = summarizer(transcript, summary_tokens)
            except Exception as exc:  # noqa: BLE001 - compaction must not break the run
                error = str(exc)
            summary = self._clean_summary(summary)

        if summary:
            new_messages = list(system_messages)
            new_messages.append(make_summary_message(summary))
            new_messages.extend(_flatten(recent_turns))
            # A model may ignore the token cap; drop oldest recent turns if the
            # result still cannot fit. Each drop is reflected in the outcome.
            while len(recent_turns) > 1 and self.estimator.count_messages(new_messages) > high:
                recent_turns = recent_turns[1:]
                new_messages = list(system_messages)
                new_messages.append(make_summary_message(summary))
                new_messages.extend(_flatten(recent_turns))
            outcome.method = "summarized"
        else:
            new_messages = list(system_messages)
            if previous_summary:
                # Summarization failed, but the previous rolling summary is
                # still valid for the turns we are about to drop.
                new_messages.append(make_summary_message(previous_summary))
            new_messages.extend(_flatten(recent_turns))
            while len(recent_turns) > 1 and self.estimator.count_messages(new_messages) > target:
                recent_turns = recent_turns[1:]
                new_messages = list(system_messages)
                if previous_summary:
                    new_messages.append(make_summary_message(previous_summary))
                new_messages.extend(_flatten(recent_turns))
            outcome.method = "dropped" if old_turns else "pruned"

        removed = len(messages) - len(new_messages)
        messages[:] = new_messages
        outcome.compacted = True
        outcome.after_tokens = self.estimator.count_messages(messages)
        outcome.messages_removed = max(0, removed)
        outcome.summary_chars = len(summary)
        outcome.error = error
        return outcome

    # -- phases -------------------------------------------------

    def _stub_old_observations(self, messages: list[dict[str, Any]]) -> int:
        """Replace old, oversized tool observations with compact stubs."""
        starts = [index for index, message in enumerate(messages) if is_turn_start(message)]
        keep = self.config.preserve_turns
        if len(starts) > keep:
            cutoff = starts[-keep]
        else:
            # A single long task still produces many observations. Keep the
            # newest result intact and stub everything older.
            last_observation = next(
                (
                    index
                    for index in range(len(messages) - 1, -1, -1)
                    if is_observation_message(messages[index])
                ),
                -1,
            )
            cutoff = last_observation if last_observation >= 0 else len(messages)
        seen: set[str] = set()
        stubbed = 0
        limit = self.config.observation_keep_chars

        for index, message in enumerate(messages):
            if index >= cutoff or not is_observation_message(message):
                continue
            text = message_text(message)
            if len(text) <= limit or _is_stubbed_observation(text):
                continue
            digest = hashlib.blake2b(text.encode("utf-8"), digest_size=8).hexdigest()
            if digest in seen:
                message["content"] = f"[duplicate tool output elided: {len(text)} chars]"
                stubbed += 1
                continue
            seen.add(digest)
            head = _observation_head(text, limit)
            message["content"] = f"{head}\n… [elided {max(0, len(text) - len(head))} chars]"
            stubbed += 1
        return stubbed

    def _choose_keep_count(
        self,
        turns: list[list[dict[str, Any]]],
        system_messages: list[dict[str, Any]],
        previous_summary: str,
        target: int,
        can_summarize: bool,
    ) -> int:
        """Pick how many recent turns stay verbatim.

        ``preserve_turns`` is the preferred minimum. If those turns alone do
        not fit the target budget, fewer are kept so the summary can carry the
        rest. The newest turn is always preserved.
        """
        keep = min(self.config.preserve_turns, len(turns) - 1)
        keep = max(1, keep)

        base = self.estimator.count_messages(system_messages)
        base += self.estimator.count_text(previous_summary)
        if can_summarize:
            base += self.config.summary_max_tokens

        while keep > 1:
            recent = self.estimator.count_turns(turns[-keep:])
            if base + recent <= target:
                break
            keep -= 1
        return keep

    def _build_transcript(
        self,
        old_turns: list[list[dict[str, Any]]],
        previous_summary: str,
    ) -> str:
        limit = max(80, self.config.observation_keep_chars)
        lines: list[str] = []
        if previous_summary:
            lines.append("Summary of even earlier turns:")
            lines.append(previous_summary)
            lines.append("")

        for turn in old_turns:
            for message in turn:
                role = str(message.get("role", ""))
                text = message_text(message)
                if is_observation_message(message):
                    text = _observation_head(text, min(limit, 600))
                    lines.append(f"Tool result: {text}")
                    continue
                if role == "assistant":
                    visible = _visible_assistant_text(text)
                    if visible:
                        lines.append(f"Assistant: {visible}")
                    for call in message.get("tool_calls") or []:
                        function = call.get("function") or {}
                        name = function.get("name") or call.get("name") or "tool"
                        arguments = function.get("arguments", call.get("arguments", {}))
                        lines.append(f"Assistant called {name}({_short_json(arguments)})")
                    continue
                if role == "user":
                    lines.append(f"User: {text}")
                elif role == "system":
                    continue
                else:
                    lines.append(f"{role.title()}: {text}")
            lines.append("")

        return "\n".join(lines).strip()

    def _truncate_transcript(self, transcript: str) -> str:
        limit = self.config.summary_input_tokens
        if self.estimator.count_text(transcript) <= limit:
            return transcript
        # Keep the goal at the beginning and the most recent progress at the
        # end; the middle is usually repetitive tool output.
        head_chars = int(limit * 3.5 * 0.60)
        tail_chars = int(limit * 3.5 * 0.30)
        marker = "\n… [middle of transcript truncated] …\n"
        return transcript[:head_chars].rstrip() + marker + transcript[-tail_chars:].lstrip()

    def _clean_summary(self, summary: str) -> str:
        text = (summary or "").strip()
        if not text:
            return ""
        if text.startswith(SUMMARY_MARKER):
            text = _strip_summary(text)
        if len(text) > self.config.max_summary_chars:
            text = text[: self.config.max_summary_chars].rstrip() + "\n… [summary truncated]"
        return text


def _flatten(turns: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [message for turn in turns for message in turn]


def _observation_head(text: str, limit: int) -> str:
    """Keep the first line plus a short prefix, bounded by ``limit``."""
    stripped = text.strip()
    if not stripped:
        return ""
    first_line = stripped.splitlines()[0].strip()
    if len(first_line) <= limit:
        return first_line
    return first_line[:limit].rstrip()


def _is_stubbed_observation(text: str) -> bool:
    """True when this observation was already elided by a previous pass."""
    return text.startswith("[duplicate tool output elided:") or "\n… [elided " in text


def _short_json(value: Any, limit: int = 240) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(value)
    if len(text) > limit:
        text = text[:limit] + "…"
    return text


# ── Durable memory ─────────────────────────────────────────

MEMORY_KINDS = ("fact", "preference", "decision", "task")


@dataclass
class MemoryRecord:
    """One durable note."""

    id: str
    text: str
    kind: str = "fact"
    source: str = "user"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    hits: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "kind": self.kind,
            "source": self.source,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "hits": self.hits,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MemoryRecord | None:
        text = str(data.get("text", "")).strip()
        if not text:
            return None
        kind = str(data.get("kind", "fact"))
        if kind not in MEMORY_KINDS:
            kind = "fact"
        return cls(
            id=str(data.get("id") or _memory_id(text)),
            text=text,
            kind=kind,
            source=str(data.get("source", "user")),
            created_at=_coerce_float(data.get("created_at"), time.time()),
            updated_at=_coerce_float(data.get("updated_at"), time.time()),
            hits=_coerce_int(data.get("hits"), 0),
        )


class MemoryStore:
    """Durable project-local notes with lexical recall."""

    def __init__(
        self,
        path: Path | None = None,
        *,
        max_entries: int = 500,
        recall_limit: int = 8,
        recall_chars: int = 1200,
    ) -> None:
        self.path = path or (artifact_dir() / "memory.json")
        self.max_entries = max(10, int(max_entries))
        self.recall_limit = max(1, int(recall_limit))
        self.recall_chars = max(120, int(recall_chars))
        self._records: list[MemoryRecord] = []
        self._load()
        self._trim()

    # -- persistence -------------------------------------------

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        raw = data.get("memories", []) if isinstance(data, dict) else data
        if not isinstance(raw, list):
            return
        records: list[MemoryRecord] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                record = MemoryRecord.from_dict(item)
            except (TypeError, ValueError):
                continue
            if record is not None:
                records.append(record)
        self._records = records

    def _save(self) -> None:
        payload = {
            "version": 1,
            "updated_at": time.time(),
            "memories": [record.to_dict() for record in self._records],
        }
        _atomic_write_json(self.path, payload)

    # -- public API --------------------------------------------

    def add(
        self,
        text: str,
        *,
        kind: str = "fact",
        source: str = "user",
        persist: bool = True,
    ) -> tuple[MemoryRecord, bool]:
        """Add or refresh a note. Returns ``(record, created)``."""
        cleaned = _clean_memory_text(text)
        if not cleaned:
            raise ValueError("Memory text is empty")
        normalized = cleaned.casefold()
        now = time.time()

        for record in self._records:
            if record.text.casefold() == normalized:
                record.updated_at = now
                record.kind = kind if kind in MEMORY_KINDS else record.kind
                if persist:
                    self._save()
                return record, False

        record = MemoryRecord(
            id=_memory_id(cleaned),
            text=cleaned,
            kind=kind if kind in MEMORY_KINDS else "fact",
            source=source,
            created_at=now,
            updated_at=now,
        )
        self._records.append(record)
        self._trim()
        if persist:
            self._save()
        return record, True

    def remember(self, text: str, *, kind: str = "fact") -> tuple[MemoryRecord, bool]:
        return self.add(text, kind=kind)

    def capture(self, text: str, *, persist: bool = True) -> list[MemoryRecord]:
        """Extract explicit memories from a user message."""
        added: list[MemoryRecord] = []
        for memory_text, kind in extract_memories(text):
            record, created = self.add(
                memory_text,
                kind=kind,
                source="auto",
                persist=False,
            )
            if created:
                added.append(record)
        if added and persist:
            self._save()
        return added

    def forget(self, identifier: str) -> int:
        """Remove by id prefix, exact text, or unique substring."""
        query = identifier.strip()
        if not query:
            return 0
        normalized = query.casefold()
        before = len(self._records)

        kept = [
            record
            for record in self._records
            if not (record.id.startswith(query) or record.text.casefold() == normalized)
        ]
        if len(kept) == before:
            matches = [r for r in self._records if normalized in r.text.casefold()]
            if len(matches) == 1:
                kept = [record for record in self._records if record is not matches[0]]

        self._records = kept
        removed = before - len(kept)
        if removed:
            self._save()
        return removed

    def list(self, *, limit: int | None = None) -> list[MemoryRecord]:
        records = sorted(self._records, key=lambda record: record.updated_at, reverse=True)
        return records[:limit] if limit is not None else records

    def search(self, query: str, *, limit: int | None = None) -> list[MemoryRecord]:
        """Rank notes by lexical overlap, recency, and kind importance."""
        limit = limit or self.recall_limit
        if not self._records:
            return []
        terms = _tokenize(query)
        if not terms:
            return self.list(limit=limit)

        documents = {record.id: _tokenize(record.text) for record in self._records}
        document_frequency: dict[str, int] = {}
        for tokens in documents.values():
            for term in terms:
                if _term_matches(term, tokens):
                    document_frequency[term] = document_frequency.get(term, 0) + 1

        total = len(self._records)
        now = time.time()
        scored: list[tuple[float, MemoryRecord]] = []
        for record in self._records:
            tokens = documents[record.id]
            overlap = {term for term in terms if _term_matches(term, tokens)}
            if not overlap:
                continue
            score = 0.0
            for term in overlap:
                df = document_frequency.get(term, 1)
                score += math.log((total + 1) / (df + 1)) + 1
            if record.kind in ("preference", "decision"):
                score += 0.35
            age_days = max(0.0, (now - record.updated_at) / 86400)
            score += 0.20 / (1.0 + age_days / 30.0)
            scored.append((score, record))

        scored.sort(key=lambda item: (-item[0], -item[1].updated_at))
        return [record for _, record in scored[:limit]]

    def to_prompt(self, query: str, *, limit: int | None = None) -> str:
        """Format the most relevant notes for the system prompt.

        Preferences and decisions are pinned because they usually apply
        regardless of the current request; everything else must match the
        query lexically.
        """
        limit = limit or self.recall_limit
        records = self.search(query, limit=limit)
        pinned = [record for record in self.list() if record.kind in ("preference", "decision")][:2]
        seen = {record.id for record in records}
        selected = records + [record for record in pinned if record.id not in seen]
        if not selected:
            return ""
        lines: list[str] = []
        used = 0
        for record in selected[: limit + 2]:
            line = f"- [{record.kind}] {record.text}"
            if used + len(line) + 1 > self.recall_chars:
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines)

    def clear(self) -> int:
        count = len(self._records)
        self._records = []
        if count:
            self._save()
        return count

    def __len__(self) -> int:
        return len(self._records)

    # -- internals ---------------------------------------------

    def _trim(self) -> None:
        if len(self._records) <= self.max_entries:
            return
        self._records.sort(key=lambda record: record.updated_at, reverse=True)
        self._records = self._records[: self.max_entries]


def _memory_id(text: str) -> str:
    return hashlib.blake2b(text.casefold().encode("utf-8"), digest_size=5).hexdigest()


def _coerce_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _coerce_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clean_memory_text(text: str) -> str:
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    value = value.strip("\"'`-* ")
    if len(value) < 3:
        return ""
    if len(value) > 500:
        value = value[:497].rstrip() + "…"
    return value


def _tokenize(text: str) -> set[str]:
    return {
        token
        for token in _TOKEN_RE.findall(str(text or "").lower())
        if len(token) > 1 and token not in _STOPWORDS
    }


def _term_matches(term: str, tokens: set[str]) -> bool:
    """Exact match plus a conservative prefix match for word forms.

    Recall is lexical (no embeddings), so ``tests``/``test`` and
    ``docker``/``dockerfile`` should still match. The four-character minimum
    keeps short words such as ``api`` from dragging in unrelated notes.
    """
    if term in tokens:
        return True
    if len(term) < 4:
        return False
    return any(
        token != term and len(token) >= 4 and (token.startswith(term) or term.startswith(token))
        for token in tokens
    )


_REMEMBER_RE = re.compile(
    r"(?im)^\s*(?:please\s+)?(?:remember|note)\s*(?:that|:)?\s+(.{3,300}?)\s*$"
)
_PREFERENCE_RE = re.compile(r"(?i)\b(?:i|we)\s+(?:prefer|like)\s+(.{3,240}?)(?:[.!?\n]|$)")
_ALWAYS_RE = re.compile(r"(?i)\b(?:always|from now on,?)\s+(.{3,240}?)(?:[.!?\n]|$)")
_NEVER_RE = re.compile(r"(?i)\bnever\s+(.{3,240}?)(?:[.!?\n]|$)")
_NAME_RE = re.compile(
    r"(?i)\bmy\s+(name|email|timezone|editor|shell|os)\s+is\s+(.{2,120}?)(?:[.!?\n]|$)"
)


def extract_memories(text: str) -> list[tuple[str, str]]:
    """Conservatively extract durable notes from a user message.

    Only explicit statements are captured (``remember``, ``I prefer``,
    ``always``, ``never``, ``my <attribute> is``). Code fences are ignored so
    documentation examples do not become memories.
    """
    source = re.sub(r"```.*?```", " ", str(text or ""), flags=re.DOTALL)
    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(value: str, kind: str) -> None:
        cleaned = _clean_memory_text(value)
        if not cleaned or cleaned.casefold() in seen:
            return
        if cleaned.endswith("?"):
            return
        seen.add(cleaned.casefold())
        found.append((cleaned, kind))

    for match in _REMEMBER_RE.finditer(source):
        add(match.group(1), "fact")

    for match in _PREFERENCE_RE.finditer(source):
        value = match.group(1).strip()
        add(f"User prefers {value}", "preference")

    for match in _ALWAYS_RE.finditer(source):
        add(f"Always {match.group(1).strip()}", "preference")

    for match in _NEVER_RE.finditer(source):
        add(f"Never {match.group(1).strip()}", "preference")

    for match in _NAME_RE.finditer(source):
        attribute = match.group(1).lower()
        add(f"User's {attribute} is {match.group(2).strip()}", "fact")

    return found


# ── Session snapshots ──────────────────────────────────────


@dataclass
class SessionState:
    """A resumable conversation snapshot."""

    id: str
    model_id: str = ""
    working_dir: str = ""
    summary: str = ""
    history: list[dict[str, str]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    @property
    def turns(self) -> int:
        return sum(1 for message in self.history if message.get("role") == "user")

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "id": self.id,
            "model_id": self.model_id,
            "working_dir": self.working_dir,
            "summary": self.summary,
            "history": self.history,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "turns": self.turns,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionState | None:
        session_id = str(data.get("id", ""))
        if not _SESSION_ID_RE.fullmatch(session_id):
            return None
        history: list[dict[str, str]] = []
        for message in data.get("history") or []:
            if not isinstance(message, dict):
                continue
            role = message.get("role")
            content = message.get("content")
            if role in ("user", "assistant") and isinstance(content, str):
                history.append({"role": role, "content": content})
        return cls(
            id=session_id,
            model_id=str(data.get("model_id", "")),
            working_dir=str(data.get("working_dir", "")),
            summary=str(data.get("summary", "")),
            history=history,
            created_at=_coerce_float(data.get("created_at"), time.time()),
            updated_at=_coerce_float(data.get("updated_at"), time.time()),
        )


class SessionStore:
    """Atomic JSON snapshots under ``<artifacts>/sessions``."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or (artifact_dir() / "sessions")

    @staticmethod
    def generate_id(model_id: str = "") -> str:
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        suffix = hashlib.blake2b(f"{model_id}:{time.time_ns()}".encode(), digest_size=4).hexdigest()
        return f"{stamp}_{suffix}"

    def path_for(self, session_id: str) -> Path:
        if not _SESSION_ID_RE.fullmatch(session_id):
            raise ValueError(f"Invalid session id: {session_id!r}")
        return self.directory / f"{session_id}.json"

    def save(self, state: SessionState) -> Path:
        state.updated_at = time.time()
        path = self.path_for(state.id)
        _atomic_write_json(path, state.to_dict())
        return path

    def load(self, session_id: str) -> SessionState | None:
        try:
            path = self.path_for(session_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return SessionState.from_dict(data) if isinstance(data, dict) else None

    def latest(self, *, model_id: str = "") -> SessionState | None:
        sessions = self.list()
        if model_id:
            return next(
                (state for state in sessions if state.model_id == model_id),
                None,
            )
        return sessions[0] if sessions else None

    def list(self) -> list[SessionState]:
        if not self.directory.exists():
            return []
        states: list[SessionState] = []
        for path in self.directory.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict):
                continue
            state = SessionState.from_dict({**data, "id": data.get("id") or path.stem})
            if state is not None:
                states.append(state)
        states.sort(key=lambda state: state.updated_at, reverse=True)
        return states

    def delete(self, session_id: str) -> bool:
        try:
            path = self.path_for(session_id)
        except ValueError:
            return False
        if path.exists():
            path.unlink()
            return True
        return False

    def prune(self, max_sessions: int = 20) -> int:
        states = self.list()
        removed = 0
        for state in states[max(1, int(max_sessions)) :]:
            removed += int(self.delete(state.id))
        return removed


# ── Filesystem helpers ─────────────────────────────────────


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    os.replace(temporary, path)


__all__ = [
    "COMPACTION_SYSTEM_PROMPT",
    "CompactionOutcome",
    "ContextCompactor",
    "MemoryConfig",
    "MemoryRecord",
    "MemoryStore",
    "OBSERVATION_PREFIXES",
    "SessionState",
    "SessionStore",
    "SUMMARY_END",
    "SUMMARY_MARKER",
    "TokenEstimator",
    "estimate_tokens",
    "extract_history",
    "extract_memories",
    "extract_summary",
    "is_observation_message",
    "is_summary_message",
    "is_turn_start",
    "make_summary_message",
    "message_text",
    "split_preamble_turns",
]
