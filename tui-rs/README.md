# Polymind Rust TUI

A native terminal frontend built with [`ratatui`](https://ratatui.rs) and
[`crossterm`](https://github.com/crossterm-rs/crossterm). It mirrors the
Python/Textual interface and talks to the same `CoreBackend` through a hidden,
local JSON bridge, so all Polymind behavior stays in Python.

## Requirements

- Rust 1.85+ (`cargo`, `rustfmt`, `clippy`)
- A Polymind checkout or installation that provides the hidden `tui-api`
  command (this repository does)

## Run

From the repository root:

```bash
make tui-rs
# or
cargo run --manifest-path tui-rs/Cargo.toml
```

The launcher searches for a backend in this order:

1. `POLYMIND_BIN` (for example
   `POLYMIND_BIN="uv run polymind" cargo run --manifest-path tui-rs/Cargo.toml`)
2. a `polymind` executable on `PATH` that supports `tui-api`
3. `uv run polymind` when a `pyproject.toml` is found in the current directory
   or any parent

If no backend is found, the TUI prints a short diagnostic and exits.

Build a release binary with:

```bash
make tui-rs-build
# tui-rs/target/release/polymind-tui
```

## Controls

| Key | Action |
|-----|--------|
| `1`–`9`, `0` | Dashboard, Models, Hardware, Runtime, Pipelines, Confidence, Library, Config, Skills, Agent |
| `D` / `C` | Diagnostics / Console |
| `Tab` / `Shift+Tab` | Next / previous screen |
| `←` / `→` | Switch tabs on the current screen |
| `↑` / `↓` | Move table selection or scroll chat/console output |
| `Enter` | Open the selected item, or run the screen's primary action |
| `r` | Refresh the current screen |
| `?` / `F1` | Help and keybindings |
| `q` | Quit |
| `Esc` | Close a modal or clear an error |

Screen-specific actions are listed in the help modal. Forms support text,
choice, and boolean fields; use `Tab`/`Shift+Tab` to move, `←`/`→` or `Space`
to change choices, and `Ctrl+S` or `Enter` to submit. Confirmations use
`Enter`/`y` and `Esc`/`n`.

Long-running operations run on a worker thread, so the interface stays
responsive while a search, download, optimization, pipeline, or agent turn is
in flight.

## Architecture

```
tui-rs/
  src/
    backend.rs   # backend discovery, persistent child process, newline JSON
    types.rs     # protocol envelopes and screen item types
    state.rs     # per-screen data and table selection state
    modal.rs     # reusable form/confirm/detail/help modals
    app.rs       # event loop, refresh/action dispatch, paging and tabs
    app/         # screen actions, form definitions/submission, refresh parsing
    ui.rs        # shell, sidebar, status bar, modal rendering
    ui/pages.rs  # the 12 screen renderers
    tests.rs     # TestBackend rendering and interaction tests
```

The TUI starts one persistent child process:

```text
polymind tui-api serve
```

Requests and responses are newline-delimited JSON. A batch request looks like:

```json
{"id": 1, "batch": [{"method": "summary", "args": {}}, {"method": "doctor", "args": {}}]}
```

and the response contains the same id with per-call `ok`/`result`/`error`
entries. The Rust worker sends a shutdown job on exit and terminates the child
if it does not stop promptly. Python stdout/stderr produced by a backend call
is captured and returned as optional `output`/`stderr` fields.

## Checks

```bash
make tui-rs-check   # cargo fmt --check + clippy -D warnings
make tui-rs-test    # cargo test
make check-all      # Python ruff checks + Rust checks
make test-all       # pytest + cargo test
```

Agent tool calls are auto-approved in both TUIs; use read-only mode in the
Agent options form to disable writes.
