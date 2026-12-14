# TUI Completion Plan

This document inventories the CLI surface, maps it to TUI screens, and records
the implementation order. Layout and actions are built and tested against a
dummy backend first; the same screens are then wired to `CoreBackend`.

## 1. CLI inventory

### Root

| Command | Subcommands / behavior |
|---------|------------------------|
| `agent [prompt]` | One-shot or interactive agent. Options: model, tool mode, max steps, approve, read-only, network, MCP, memory, session, continue, persist, verbose, JSON, working dir |
| `run [prompt]` | Alias for pipeline run; `-m` switches to single-model quick run |
| `doctor` | Run diagnostics; `doctor check` is an alias |
| `tui` | Launch the TUI |
| `model` | `search`, `download`, `migrate`, `list`, `delete`, `scan` |
| `hardware` | `scan`, `show`, `validate` |
| `runtime` | `run`, `optimize`, `show`, `validate` |
| `pipeline` | `run`, `suggest`, `status`, `quick` |
| `confidence` | `compute`, `show`, `domains`, `reset` |
| `domain` | `list`, `show`, `create`, `delete`, `export`, `import` |
| `suite` | `list`, `show`, `create`, `add-question`, `remove-question`, `delete`, `edit`, `edit-question` |
| `config` | `show`, `get`, `set`, `edit`, `logging`, `logging-set`, `pipeline`, `pipeline-set` |
| `capability` | `show`, `domains` |
| `category` | `list`, `show`, `add`, `edit`, `delete`, `clone` |
| `demo` | `seed`, `status` |
| `skills` | `list`, `show`, `status`, `agents`, `enable`, `disable`, `test`, `run`, `install`, `mcp` |
| `skills mcp` | `add`, `list`, `tools`, `enable`, `disable`, `remove`, `test` |

### Model options

| Subcommand | Main inputs |
|------------|-------------|
| `search` | query, limit, author, quantization, min/max size, sort |
| `download` | repository, filename, output directory |
| `migrate` | source directory, force |
| `list` | none |
| `delete` | model ID / filename / repository, force |
| `scan` | directory, all |

### Runtime options

| Subcommand | Main inputs |
|------------|-------------|
| `run` | model, agent flag, prompt, tool mode, approve, read-only, network, MCP, memory, session, persist |
| `optimize` | model or all, workload, runs, verbose |
| `show` | model, JSON |
| `validate` | model |

### Pipeline options

| Subcommand | Main inputs |
|------------|-------------|
| `run` | prompt, decomposer, generator, regenerator, judge, no-regenerate, verbose, JSON |
| `suggest` | none |
| `status` | none |
| `quick` | prompt, model |

### Confidence / domain / suite options

| Command | Main inputs |
|---------|-------------|
| `confidence compute` | model, domain, force, JSON |
| `confidence show` | model, domain, explain, JSON |
| `confidence domains` | none |
| `confidence reset` | model, force |
| `domain create` | ID, name, description |
| `domain delete` | ID, force |
| `domain export` | ID, output path |
| `domain import` | YAML path |
| `suite create` | domain, suite ID, name, description, difficulty |
| `suite add-question` | domain, suite, question ID, prompt, expected, evaluation, keywords |
| `suite edit` | suite, domain, name, description, difficulty |
| `suite edit-question` | domain, suite, question ID, prompt, expected, evaluation, keywords |
| `suite remove-question` / `delete` | identifiers, force |

### Config / skills / diagnostics

| Command | Main inputs |
|---------|-------------|
| `config get` / `set` | key, value |
| `config edit` | runtime / hardware / registry / polymind file |
| `config logging-set` | key, value |
| `config pipeline-set` | key, value |
| `skills test` | skill name, JSON arguments |
| `skills install` | file or directory |
| `skills mcp add` | name, command/URL, args, env, headers, timeout, approval |
| `agent` | prompt plus the full agent option set |
| `demo seed` | reset |
| `capability show/domains` | none |

## 2. TUI feature map

| TUI screen | Covers |
|------------|--------|
| Dashboard | Status cards, model/hardware/runtime/skill counts, quick actions, recent diagnostics |
| Models | Installed, Search, Download, Maintenance tabs: list, search, download, delete, scan, migrate |
| Hardware | Overview and Validation tabs: scan, show, validate |
| Runtime | Profiles, Optimize, Chat tabs: show, validate, optimize one/all, plain chat |
| Pipelines | Run, Suggest, Status tabs: full pipeline, quick run, status, suggestions |
| Confidence | Scores, Domains, Compute tabs: show, detail, domains, compute, reset |
| Library | Domains, Suites, Categories tabs: list/show/create/edit/delete/export/import, suite and question CRUD, category CRUD/clone |
| Config | Overview, Get/Set, Logging, Pipeline tabs: show, get, set, config values, edit paths |
| Skills | Tools, SKILL.md, MCP tabs: list/show/status/agents, enable/disable, test, install, MCP add/list/tools/test/toggle/remove |
| Agent | Chat with model/tool-mode/session/memory/read-only/auto-approve controls, transcript, tool events, approvals |
| Diagnostics | Doctor, Demo, Capability tabs: checks, seed/status, capability profiles/domains |

Global UI:

- Sidebar navigation with keyboard shortcuts.
- Bottom status bar.
- `?` opens the command reference.
- Reusable confirmation, form, detail, and approval modals.
- Tabs inside each screen.
- All actions call the backend behind a small async wrapper so long operations do
  not freeze the UI.

## 3. Implementation steps

1. **Shell + dummy backend**: app layout, sidebar, status bar, dashboard,
   navigation tests.
2. **Reusable widgets**: tabs, action buttons, modals, forms, detail panels,
   tests.
3. **Models / Hardware / Runtime**: dummy tables and actions, then wire
   `CoreBackend`, tests.
4. **Pipelines / Confidence / Library**: dummy flows, then wire core CRUD and
   inference, tests.
5. **Config / Skills / Diagnostics**: dummy flows, then wire core, tests.
6. **Agent chat**: dummy transcript, then `AgentRuntime` with tool events and
   approval modal, tests.
7. **CLI integration and docs**: `polymind tui` launches the app, README TUI
   section, full test suite.

## 4. Backend boundary

`TuiBackend` exposes plain data and short result strings so screens do not import
core modules directly. `DummyBackend` is used by layout/action tests.
`CoreBackend` is the production implementation.

Long-running methods (search, download, optimize, pipeline, confidence compute,
agent calls) run in Textual workers with progress/status callbacks.

## 5. Implementation status

All planned screens and actions are implemented against `DummyBackend` and
wired to `CoreBackend`:

- App shell: sidebar, status bar, 12 screens, `?` help, global shortcuts.
- Reusable modal screens: confirm, message, detail, form (text/select/switch),
  and approval.
- Models: installed list, Hugging Face search with author/size/quant/sort,
  download, delete, default/all-location/custom-directory scan, migration.
- Hardware: overview, scan, validation.
- Runtime: profile list/detail/validation, optimize one or all models with
  workload and force options, plain chat.
- Pipelines: full and quick runs, status, suggestions, role overrides.
- Confidence: scores, detail, domains, compute, reset.
- Library: domain/category creation, edit, delete, clone, import, export;
  suite and question CRUD.
- Config: overview, get/set, logging, pipeline settings.
- Skills: tool list/status/detail/toggle/test/install, SKILL.md packages, MCP
  add/list/tools/toggle/remove.
- Diagnostics: doctor, demo seed/reset, capability matrix.
- Agent: chat with model, tool mode, max steps, read-only, network, MCP,
  memory, session, continue, verbose, and working-directory options. Sensitive
  tools and writes outside the working directory require approval; read-only
  mode blocks writes, shell, and Python entirely.
- Console: any non-interactive CLI command.

Test coverage lives in `tests/test_tui.py`, including navigation, tabs, all
representative button actions, modal return values, and `CoreBackend` CRUD
against a temporary artifact directory.

## 6. Rust frontend (implemented)

A second frontend lives in `tui-rs/` and uses `ratatui` + `crossterm`. It is a
thin client over the same `CoreBackend`, reached through the hidden
`polymind tui-api serve` bridge, so Python remains the single source of truth
for model, runtime, pipeline, confidence, library, config, skills, and agent
behavior.

### Architecture

- `backend.rs`: executable discovery (`POLYMIND_BIN`, source-checkout `uv run`,
  then `PATH`), one persistent child process, newline-delimited JSON batches,
  request ids, restart-after-failure, and prompt shutdown.
- `types.rs` / `state.rs`: wire types mirrored from `TuiBackend` dataclasses,
  per-page data, tab selection, and table selection state.
- `modal.rs`: reusable form, confirm, detail, and help modals with text,
  choice, and boolean fields.
- `app.rs` + `app/`: keyboard routing, page/tab navigation, refresh/action
  dispatch, Rust-side form definitions, and response parsing.
- `ui.rs` + `ui/pages.rs`: shell (sidebar, tabs, status bar), all 12 screens,
  and modal rendering.
- `tests.rs`: `TestBackend` rendering of every page/tab/modal plus navigation,
  form submission, validation, confirmation, and agent-option tests.

### Bridge protocol

The Rust process starts one child:

```text
polymind tui-api serve
```

Requests are one JSON object per line. Single calls use
`{"id": n, "method": "...", "args": {...}}`; screen refreshes use
`{"id": n, "batch": [{"method": "...", "args": {}}, ...]}`. Responses preserve
the id, report `ok`, and carry `result`/`results` or `error`/`kind`. Per-call
stdout/stderr is captured as optional `output`/`stderr`. The bridge is hidden
from `polymind --help`.

### Parity

The Rust UI implements the same 12 screens, tabs, and actions as the Textual
UI, including model search/download/delete/scan/migrate, hardware scan/validate,
runtime optimize/validate/chat, pipeline run/quick/roles/status/suggestions,
confidence compute/reset/detail, domain/suite/question/category CRUD, config
get/set/logging/pipeline values, skills test/install/toggle/MCP management,
agent chat/options/sessions, diagnostics/demo/capability, and a console that can
run any non-interactive CLI command. Long actions run on a Rust worker thread.

### Verification

```bash
make tui-rs-check   # cargo fmt --check and clippy -D warnings
make tui-rs-test    # Rust tests
```

Python bridge tests live in `tests/test_tui_api.py` and cover envelopes,
batches, per-item errors, invalid arguments, JSON errors, stdout/stderr capture,
and hidden-help behavior.
