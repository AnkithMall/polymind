# polymind

Hardware-aware local LLM toolkit that auto-optimizes runtime configs, ranks models by domain-specific benchmarks, runs multi-model pipelines, and turns any local GGUF model into a tool-using agent -- built for hardware-constrained machines.

[![CI](https://github.com/AnkithMall/polymind/actions/workflows/release.yml/badge.svg)](https://github.com/AnkithMall/polymind/actions)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Release](https://img.shields.io/badge/version-0.4.0-orange.svg)](https://github.com/AnkithMall/polymind/releases)

---

## Introduction

[![PolyMind Introduction Video](https://img.youtube.com/vi/3769xiUc9_4/maxresdefault.jpg)](https://www.youtube.com/watch?v=3769xiUc9_4?si=BTcGE7rn8WzK1_qs)

> ▶️ **[Watch the introduction on YouTube](https://www.youtube.com/watch?v=3769xiUc9_4?si=BTcGE7rn8WzK1_qs)**

---

## The problem

Running LLMs locally is hard. You need to:

- Figure out what your hardware can actually handle (VRAM, RAM, GPU backends)
- Pick the right quantization from hundreds of GGUF variants on Hugging Face
- Manually tune GPU layers, thread count, context size, and batch size
- Know which model is best for coding vs. math vs. writing vs. reasoning
- Orchestrate multiple models for complex tasks

**polymind solves all of this automatically.** It scans your hardware, finds compatible models, benchmarks optimal settings, scores models across 8 domains, and orchestrates multi-model pipelines -- all from one CLI.

---

## How it works

```
Hardware Scan --> Model Search --> Auto-Rank --> Download
       |                                           |
       v                                           v
 Hardware Profile                           Model Registry
       |                                           |
       v                                           v
 Adaptive Benchmark --> Optimal Config --> Interactive Chat
       |                                           |
       v                                           v
 Domain Scores --> Multi-Model Pipeline --> Final Response
```

1. **Scan hardware** -- detects CPU, RAM, GPUs (NVIDIA/Intel), and llama.cpp with CUDA/Metal/Vulkan
2. **Search & rank** -- queries Hugging Face for GGUF models, scores each against your actual VRAM/RAM
3. **Benchmark & optimize** -- runs adaptive 4-phase benchmarks (GPU layer binary search, thread tuning, context/batch sweep) to find the fastest config per model
4. **Domain scoring** -- evaluates models across 8 domains with 160+ test questions and 5 evaluation methods
5. **Pipeline orchestration** -- decomposes complex prompts, assigns the best model per sub-task, schedules execution, synthesizes responses
6. **Agent runtime** -- gives every model real tools (files, shell, Python, web, MCP) even when its chat template has no function-calling support
7. **Memory & compaction** -- resumable sessions, project-local notes, and rolling summaries keep long agent runs usable without overflowing the context window

---

## Prerequisites

| Requirement | Required | Notes |
|-------------|----------|-------|
| Python 3.12+ | Yes | `python3 --version` to check |
| [uv](https://docs.astral.sh/uv/) | Yes | Package manager: `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| llama-cpp-python | Yes | Installed automatically with dependencies |
| NVIDIA GPU + CUDA | Optional | For GPU offloading |
| Hugging Face token | Optional | `export HF_TOKEN=hf_xxx` for gated models |

---

## Installation

### From PyPI (global install)

```bash
# Install globally with uv
uv tool install polymind-ai

# Or install globally with pipx
pipx install polymind-ai

# Or install globally with pip
pip install polymind-ai --break-system-packages
```

### Update

```bash
# Update with uv
uv tool upgrade polymind-ai

# Or update with pipx
pipx upgrade polymind-ai

# Or update with pip
pip install --upgrade polymind-ai --break-system-packages
```

### Uninstall

```bash
# Uninstall with uv
uv tool uninstall polymind-ai

# Or uninstall with pipx
pipx uninstall polymind-ai

# Or uninstall with pip
pip uninstall polymind-ai
```

### From source (development)

```bash
git clone git@github.com:AnkithMall/polymind.git
cd polymind

# Install (uses uv)
uv sync

# Or install with dev tools
uv sync --all-extras
```

### Quick verify

```bash
polymind --help
polymind hardware scan
```

For a feature-by-feature checklist with exact commands and agent prompts, see
[MANUAL_TESTING.md](MANUAL_TESTING.md).

---

## Usage

### CLI

```bash
# Scan your hardware first
polymind hardware scan

# Search for models
polymind model search "code generation"

# Download a model
polymind model download bartowski/Llama-3.2-3B-Instruct-GGUF \
  Llama-3.2-3B-Instruct-Q4_K_M.gguf

# List installed models
polymind model list

# Optimize runtime settings (auto-benchmarks)
polymind runtime optimize -m <model_id>

# Run interactive chat
polymind runtime run -m <model_id>

# Run the same model as an agent with tools
polymind agent -m <model_id> "Summarize the repo and list the TODOs"

# Interactive agent session (ChatGPT/Claude-Code style)
polymind agent

# Manage tools, SKILL.md packages, and MCP servers
polymind skills list
polymind skills agents
polymind skills mcp add filesystem --command npx \
  --args '["-y", "@modelcontextprotocol/server-filesystem", "."]'

# Launch the Python/Textual TUI (included in the base install)
polymind tui

# Install and launch the Rust/ratatui TUI
curl -fsSL https://raw.githubusercontent.com/AnkithMall/polymind/main/tui-rs/install.sh | sh
polymind-tui
```

### Make targets

```bash
make tui              # Launch the Python/Textual TUI
make tui-rs           # Run the Rust TUI from source
make tui-rs-install   # Install the polymind-tui command (~/.local/bin)
make tui-rs-upgrade   # Upgrade the installed polymind-tui command
make tui-rs-uninstall # Remove the installed polymind-tui command
make tui-rs-build     # Build the Rust TUI release binary
make tui-rs-check     # Run cargo fmt --check + clippy
make tui-rs-test      # Run Rust tests
make test-all         # Run Python and Rust tests
make check-all        # Run Python and Rust checks
make cli ARGS="..."   # Run CLI with arguments
make cli-help         # Show CLI help
make test             # Run Python tests
make lint             # Lint Python code
make format           # Format Python code
make build            # Build distribution (sdist + wheel)
```

---

## Agent mode

`polymind agent` turns a local GGUF model into an autonomous tool user. It works with two tool-call protocols and switches automatically:

| Mode | Behavior |
|------|----------|
| `auto` (default) | Try native OpenAI-style function calling; fall back to the text protocol if the chat template rejects tools |
| `native` | Only native function calling |
| `prompt` | Only text-based `<tool_call>...</tool_call>` parsing -- works with **any** chat model |
| `off` | Plain chat, no tools |

The prompt parser accepts Qwen XML, `<tool_call>` JSON, `<|python_tag|>`, Mistral `[TOOL_CALLS]`, ReAct `Action:` lines, fenced JSON, and Python-style `tool(arg="value")` calls. Malformed JSON is repaired (single quotes, trailing commas, Python literals) before giving up.

### Built-in tools

`read_file`, `write_file`, `edit_file`, `view_file`, `list_dir`, `search_files`, `shell`, `python_exec`, `web_fetch`, plus the `skill` loader.

### Session commands

Inside an interactive session:

```
/help  /tools  /skills  /mcp  /skill <name>
/compact  /memory [query]  /remember <text>  /forget <id|text>
/session  /new  /clear  /history  /exit
/approve  /read-only  /network  /verbose  /mode auto|native|prompt|off
/steps <n>
```

Any discovered skill can be invoked directly: `/brag make a launch video`.

### Memory and context compaction

Long sessions are compacted automatically before each model call. The agent first stubs old tool output (no model call), then summarizes turns outside the recent window. Summaries roll forward, so the next compaction extends the previous one instead of re-reading the whole conversation. Native tool calls and their results are never split.

```bash
polymind agent --continue                  # resume the most recent session
polymind agent --session refactor "..."    # resume or create a named session
polymind agent --session scratch --no-persist "..."  # do not save this session
polymind agent --no-memory "..."           # disable notes, recall, and compaction
```

Inside the REPL:

```
/compact             force a compaction pass now
/remember Tests use pytest and uv
/memory pytest       search saved notes
/forget <id|text>    delete a note
/session             show session id, turns, summary size, and notes
/new                 start a fresh session (keeps long-term notes)
```

Long-term notes are captured only from explicit statements ("remember ...", "I prefer ...", "always/never ...", "my timezone is ..."), ranked lexically at recall time, and pinned when they are preferences or decisions. State lives under `.polymind/`:

```
.polymind/memory.json       # durable notes
.polymind/sessions/*.json   # resumable conversation snapshots
```

Tune compaction in `.polymind/polymind.yaml`:

```yaml
agent:
  memory:
    enabled: true
    compaction: true          # stub + summarize old context
    summarize: true           # false = drop old turns without an LLM call
    compact_threshold: 0.80   # compact at 80% of the usable context
    compact_target: 0.45      # target size after compaction
    preserve_turns: 3         # recent turns kept verbatim
    observation_keep_chars: 400
    summary_max_tokens: 400
    summary_input_tokens: 4096
    min_compact_tokens: 512
    long_term: true
    auto_capture: true
    max_memories: 500
    recall_limit: 8
    recall_chars: 1200
    sessions: true
    max_sessions: 20
```

### SKILL.md packages

Claude-style instruction packages are discovered from:

```
./.agents/skills/<name>/SKILL.md
./.polymind/skills/<name>/SKILL.md
~/.polymind/skills/<name>/SKILL.md
$POLYMIND_SKILLS_DIR
```

Only the name and description are injected into the system prompt (progressive disclosure). The full body is loaded on demand with the `skill` tool or `/skill`. Supporting files are loaded with `skill(name="demo", file="references/step-1.md")`.

```markdown
---
name: repo-review
description: Review a repository for bugs and missing tests.
---

# Repo review

1. List the project files.
2. Read the entry points.
3. Run the test suite and report failures.
```

### MCP servers

MCP tools are discovered at startup, kept in persistent sessions, and namespaced as `mcp__<server>__<tool>`.

```bash
# stdio server
polymind skills mcp add filesystem --command npx \
  --args '["-y", "@modelcontextprotocol/server-filesystem", "."]'

# Streamable HTTP server
polymind skills mcp add remote --url https://example.com/mcp --transport http

# Legacy SSE server
polymind skills mcp add legacy --url https://example.com/sse --transport sse

polymind skills mcp list
polymind skills mcp tools filesystem
polymind skills mcp test filesystem
polymind skills mcp disable filesystem
```

Servers can also be declared in `./.mcp.json` using the standard `mcpServers` format. `${ENV_VAR}` values are expanded in URLs, headers, args, and environment variables.

### Approvals and sandboxing

Dangerous tools are gated by permission. By default, shell, Python, filesystem writes, network access, and tools marked `requires_approval` prompt before running. `--approve` auto-approves for one session; `--read-only` disables writes, shell, and Python.

The sandbox enforces allowed directories, read-only mode, blocked commands, output limits, and network policy. Configure defaults in `.polymind/polymind.yaml`:

```yaml
agent:
  tool_mode: auto
  max_steps: 15
  max_observation_chars: 6000
  read_only: false
  network_allowed: true
  allowed_dirs: []
  auto_approved_skills: []
  require_approval_for: [fs_write, shell, python, network]
```

### JSON output

Use `--json` for scripting. The result includes the final response, steps, tools used, duration, and errors:

```bash
polymind agent "List the Python files" --json --approve
polymind agent "Review README.md" --json --tool-mode prompt
```

---

## CLI reference

### Model management

| Command | Description |
|---------|-------------|
| `polymind model search <query>` | Search Hugging Face for GGUF models |
| `polymind model download <repo> <file>` | Download a GGUF model file |
| `polymind model list` | List all installed models |
| `polymind model delete <model_id>` | Remove a model from disk and registry |
| `polymind model scan` | Scan directories for GGUF files |
| `polymind model migrate` | Migrate models from legacy locations |

### Hardware

| Command | Description |
|---------|-------------|
| `polymind hardware scan` | Detect CPU, RAM, GPUs, llama.cpp backends |
| `polymind hardware show` | Display saved hardware profile |
| `polymind hardware validate` | Validate hardware profile consistency |

### Runtime

| Command | Description |
|---------|-------------|
| `polymind runtime run -m <model>` | Launch interactive chat session |
| `polymind runtime run -m <model> --agent` | Launch interactive agent session |
| `polymind runtime run -m <model> --agent -p "..."` | Run one agent prompt |
| `polymind runtime optimize -m <model>` | Adaptive benchmark for optimal settings |
| `polymind runtime optimize --all` | Optimize all installed models |

### Agent

| Command | Description |
|---------|-------------|
| `polymind agent "<prompt>"` | Run one prompt with tools |
| `polymind agent` | Interactive agent REPL |
| `polymind agent --tool-mode prompt` | Force text tool calls (weak models) |
| `polymind agent --approve` | Auto-approve permissions for the session |
| `polymind agent --read-only` | Disable writes, shell, and Python |
| `polymind agent --continue` | Resume the most recent session |
| `polymind agent --session <id>` | Resume or create a named session |
| `polymind agent --no-memory` | Disable notes, recall, and compaction |
| `polymind agent --no-persist` | Do not save session state |
| `polymind agent --json` | Machine-readable result |

### Skills and MCP

| Command | Description |
|---------|-------------|
| `polymind skills list` | List tool skills and their status |
| `polymind skills agents` | List discovered `SKILL.md` packages |
| `polymind skills show <name>` | Show a tool or agent skill |
| `polymind skills enable/disable <name>` | Persist tool enable/disable state |
| `polymind skills run "<prompt>"` | Run a one-shot agent with skills |
| `polymind skills test <name> --args '{...}'` | Execute a tool directly |
| `polymind skills install <path>` | Install a user tool skill |
| `polymind skills mcp add/list/remove/test` | Manage MCP servers |
| `polymind skills mcp tools <name>` | List a server's tools |
| `polymind skills mcp enable/disable <name>` | Toggle a server |

### Configuration

| Command | Description |
|---------|-------------|
| `polymind config show` | Display all configuration |
| `polymind config get <key>` | Get a config value |
| `polymind config set <key> <value>` | Set a config value |
| `polymind config edit` | Open config in $EDITOR |

### TUI

Polymind ships two full-screen frontends over the same backend and feature set:

| Client | Launch | Installation |
|--------|--------|--------------|
| Python/Textual | `polymind tui` | Included in the normal `polymind-ai` install |
| Rust/ratatui | `polymind-tui` | One-line installer (prebuilt binary or source fallback) |

Both cover the same CLI surface, run long operations off the UI thread, and
share the core approval and sandbox behavior. See
[`TUI_BENCHMARKS.md`](TUI_BENCHMARKS.md) for measured startup, rendering,
memory, backend-IPC, and responsiveness numbers.

#### Python/Textual install

```bash
pip install polymind-ai      # install
pip install -U polymind-ai   # upgrade
pip uninstall polymind-ai    # uninstall the Python frontend and CLI
```

Launch it with `polymind tui`.

#### Rust/ratatui install

```bash
# Install
curl -fsSL https://raw.githubusercontent.com/AnkithMall/polymind/main/tui-rs/install.sh | sh

# Upgrade
curl -fsSL https://raw.githubusercontent.com/AnkithMall/polymind/main/tui-rs/install.sh | sh

# Uninstall
curl -fsSL https://raw.githubusercontent.com/AnkithMall/polymind/main/tui-rs/install.sh | sh -s -- uninstall
```

Launch it with `polymind-tui`. The Rust TUI is a native frontend, so it still
needs the Python backend: install or upgrade `polymind-ai` first for the full
feature set. The installer downloads the matching release binary for Linux,
macOS, or Windows (Git Bash) when one is available. If no prebuilt binary
matches the platform, it falls back to building from source, which requires
Rust (`rustup.rs`). Install to a different prefix with
`POLYMIND_TUI_PREFIX=/usr/local`. From a checkout, use
`./tui-rs/install.sh install`, `upgrade`, or `uninstall`.

`polymind-tui` finds the Python backend through `POLYMIND_BIN`, then an
installed `polymind` on `PATH`, then `uv run polymind` inside a source
checkout. Use `POLYMIND_BIN=/path/to/polymind polymind-tui` to select one
explicitly.

| Key | Screen | Coverage |
|-----|--------|----------|
| `1` | Dashboard | Status cards, setup guide, quick actions |
| `2` | Models | Installed models, Hugging Face search (author/size/quant/sort), download, delete, scan, migrate |
| `3` | Hardware | Profile overview, rescan, validation |
| `4` | Runtime | Profiles, show/validate, optimize one or all models, plain chat |
| `5` | Pipelines | Run, quick run, role overrides, status, model suggestions |
| `6` | Confidence | Scores, model/domain detail, domain list, compute, reset |
| `7` | Library | Domain/category CRUD + clone/import/export, suite and question CRUD |
| `8` | Config | Overview, get/set, logging settings, pipeline settings |
| `9` | Skills | Tool skills, SKILL.md packages, MCP servers, test/install/toggle |
| `0` | Agent | Chat plus model/tool-mode/max-step/network/MCP/memory/session controls; sensitive tools require approval |
| `D` | Diagnostics | Doctor checks, demo seed/reset, capability matrix |
| `C` | Console | Run any non-interactive `polymind` command |

Global keys: `?`/`F1` for help, `q` to quit. Confirmation, form, detail, and
approval dialogs are reused across screens.

#### Rust frontend internals

`tui-rs/` contains a second, native frontend built with `ratatui` and
`crossterm`. It exposes the same 12 screens, tabs, forms, confirmations, detail
views, help, and status bar. Rather than duplicating Polymind logic, it is a
thin client over the existing `CoreBackend` through a hidden local JSON bridge
(`polymind tui-api serve`). The bridge is not listed in the public CLI help.

```bash
# Development from a checkout
make tui-rs
make tui-rs-build
./tui-rs/target/release/polymind-tui

# Or install the command
make tui-rs-install
polymind-tui

# Point the frontend at a specific installation or checkout
POLYMIND_BIN="uv run polymind" polymind-tui
POLYMIND_BIN=/usr/local/bin/polymind polymind-tui
```

The Rust worker keeps one backend child process alive and sends
newline-delimited JSON batches, so startup happens once and long operations do
not block rendering. See [`tui-rs/README.md`](tui-rs/README.md) for controls,
architecture, and the protocol.

#### Agent approvals

Sensitive tools — shell commands, Python execution, and network access — ask
for approval before running. File writes inside the agent's working directory
are allowed; writes outside it ask first. Approval dialogs offer **Allow once**,
**Always allow** (for the rest of the session), and **Deny**. Read-only mode
blocks writes, shell, and Python entirely. The same policy applies to the
Python TUI, the Rust TUI, and the JSON bridge.

---

## Architecture

```
polymind/
  src/polymind/
    core/
      hardware/       # System detection (CPU, GPU, memory, llama.cpp)
      model/          # Search, download, rank, registry, grouping
      runtime/        # Benchmark, optimize, chat runner
      pipeline/       # Task decomposition, routing, orchestration
      confidence/     # Domain scoring and artifacts
      skills/         # Tool-calling engine, memory/compaction, sandbox, SKILL.md, MCP
      config.py       # polymind.yaml configuration
      paths.py        # Artifact and model path resolution
    client/
      cli/            # Typer CLI (16 subcommands) + shared agent runtime
      tui/            # Textual TUI (12 screens, async workers)
  tui-rs/             # Rust/ratatui TUI (thin JSON-bridge frontend)
```

### Artifact storage

All persistent data lives in `.polymind/`:

| File | Contents |
|------|----------|
| `hardware.yaml` | System hardware profile |
| `runtime.yaml` | Per-model optimized runtime configs |
| `registry.yaml` | Index of downloaded models |
| `models/` | Downloaded GGUF model files |
| `skills.yaml` | Persisted tool enable/disable state |
| `skills/` | User-installed tool skills |
| `mcp_servers.yaml` | Configured MCP servers |
| `memory.json` | Durable agent notes (facts, preferences, decisions) |
| `sessions/` | Resumable agent conversation snapshots |

---

## Configuration

Override defaults with environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `POLYMIND_ARTIFACT_DIR` | `./.polymind/` | Artifact storage directory |
| `POLYMIND_MODEL_DIR` | `./.polymind/models/` | Model download directory |
| `POLYMIND_SKILLS_DIR` | -- | Extra `SKILL.md` roots (`:`-separated) |
| `HF_TOKEN` | -- | Hugging Face auth token |

---

## Releasing

The `Build & Release` workflow runs on every push to `main`:

1. Tests, lint, and format checks on Python 3.12 and 3.13.
2. Builds the sdist and wheel with `uv build`.
3. Creates tag `v<version>` and a GitHub Release.
4. Publishes to PyPI using PyPI Trusted Publishing.

Before merging a release:

```bash
# Bump the version in pyproject.toml and src/polymind/__init__.py, then:
uv lock
make check
uv build
```

The release step is skipped when `v<version>` already exists. If the version
is already on PyPI but the tag is missing, the upload fails -- always bump the
version before merging. PyPI Trusted Publishing must be configured once for
this repository with workflow name `release.yml`.

See [MANUAL_TESTING.md](MANUAL_TESTING.md#will-merging-to-main-publish-to-pypi)
for pre-merge checks and post-merge verification.

---

## Development

```bash
# Setup
git clone git@github.com:AnkithMall/polymind.git
cd polymind
uv sync

# Test
uv run pytest tests/ -v

# Lint + format
uv run ruff check src/ tests/
uv run ruff format src/ tests/

# Build & publish
uv build
uv publish
```

---

## License

MIT License. See [LICENSE](LICENSE) for details.

---

## Author

**Ankith Mall** -- [ankithmall1729@gmail.com](mailto:ankithmall1729@gmail.com)

Repository: [github.com/AnkithMall/polymind](https://github.com/AnkithMall/polymind)
