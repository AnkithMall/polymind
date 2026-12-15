# TUI performance: Python/Textual vs Rust/ratatui

Both frontends drive the same Python backend. The Python client calls
`CoreBackend` in-process; the Rust client keeps a `polymind tui-api serve` child
alive and talks to it over newline-delimited JSON. Every number below is
measured on the same machine with the same artifact directory, not estimated.

## TL;DR

| Metric | Python/Textual | Rust/ratatui | Difference |
|--------|---------------|--------------|------------|
| First frame visible | 1,152 ms | 1.46 ms | Rust **791x** faster |
| Dashboard data visible | 1,152 ms | 738 ms | Rust **1.56x** faster |
| Key to new screen | 51.8 ms | 0.70 ms | Rust **74x** faster |
| Quit | 407 ms | 5.43 ms | Rust **75x** faster |
| Same-page frame | 2.10 ms (476 fps) | 0.214 ms (4,684 fps) | Rust **9.8x** faster |
| Page switch + frame | 36.0 ms (27.7/s) | 0.247 ms (4,047/s) | Rust **146x** faster |
| Idle RSS, whole tree | 275.0 MiB | 252.1 MiB | Rust **8.3%** lower |
| Idle CPU | 0.1% | 0.5–0.6% | Python **5–6x** lower |
| Dashboard refresh | 154 µs | 382 µs | Python **2.5x** faster |
| TUI layer footprint | 8.32 MiB (Textual + Rich + deps) | 1.95 MiB binary | Rust layer **4.3x** smaller |

The Rust client wins on startup, interaction latency, render throughput, and
total memory. The Python client wins on backend-call latency and idle CPU, and
it is a single process. The Rust memory advantage is much smaller than its
4.25 MiB TUI process suggests: its Python child uses 247.9 MiB.

## Environment

| Item | Value |
|------|-------|
| Measured | 2026-12-15 |
| CPU | Intel Core i7-9850H, 12 threads |
| Memory | 31 GiB |
| OS | Linux 7.3.8, x86-64 |
| Python | 3.12.13 |
| Textual | 8.2.8 |
| Rust | 1.97.1 |
| ratatui | 0.30.2 |
| Build | `cargo build --release` |
| Terminal | 160x45 PTY |
| Fixture | Empty artifact directory; no models or hardware profile |
| Cache | Warm page cache |

## Startup, interaction, and shutdown

Measured over 5 fresh process runs per client in a pseudo-terminal. Values are
medians with min–max in parentheses. Quit and key-to-frame were measured after
six page switches.

| Metric | Python/Textual | Rust/ratatui |
|--------|---------------|--------------|
| First frame visible | **1,152.0 ms** (1,133.4–1,159.1) | **1.46 ms** (1.40–1.64) |
| Dashboard data visible | **1,152.1 ms** (1,133.5–1,159.2) | **737.7 ms** (736.8–738.2) |
| Key to new screen | **51.8 ms** (43.3–90.7, n=30) | **0.70 ms** (0.41–3.40, n=30) |
| Quit | **406.6 ms** (403.8–414.0) | **5.43 ms** (4.55–5.59) |
| Process-tree RSS | **275.0 MiB** | **252.1 MiB** |
| Idle CPU, 10 s window | **0.1%** (0.1–0.2) | **0.6%** (0.5–0.6) |
| Idle terminal output | **0 B/s** | **100 B/s** |

"First frame visible" is the first frame with the client's dashboard marker.
The Python client refreshes the dashboard synchronously before its first paint,
so its first frame already contains data. The Rust client paints its shell
immediately and fills in dashboard data asynchronously.

### Startup breakdown

| Phase | Python/Textual | Rust/ratatui |
|-------|---------------|--------------|
| TUI boot only | 691 ms (`DummyBackend`) | 1.46 ms shell |
| Dashboard backend load | ~461 ms (derived) | 453 ms cold bridge request |
| First data on screen | 1,152 ms | 738 ms |

The Python client serializes Textual boot and backend loading: ~0.69 s of
framework startup followed by ~0.46 s of synchronous `summary`/`doctor`/
`list_models` work. The Rust client starts its Python child while the native
TUI boots, so the backend work overlaps the (very short) native startup. That
is why Rust shows data 1.56x sooner despite being a thin client over IPC.

There is still a measurable Rust delay after the backend responds: the cold
bridge dashboard request takes 453 ms, but dashboard data first appears at
738 ms. The event loop draws, then waits up to 250 ms in `event::poll`; after it
applies a backend response it can wait another idle timeout before drawing the
refreshed frame. That ~285 ms post-response lag is an implementation detail,
not inherent to ratatui, and is the clearest remaining startup optimization.

## Rendering throughput

Headless, in-memory rendering at 160x45. Terminal encoding and emulator work are
excluded; the PTY numbers above include them.

| Operation | Python/Textual | Rust/ratatui | Speedup |
|-----------|---------------|--------------|---------|
| Same page | 2.10 ms/frame, **476 fps** | 0.214 ms/frame, **4,684 fps** | **9.8x** |
| Switch page + frame | 36.0 ms, **27.7/s** | 0.247 ms, **4,047/s** | **146x** |

Python measurements use `CoreBackend`; Rust measurements load every page
through the JSON bridge before timing. The Python `DummyBackend` switch costs
28.9 ms versus 36.0 ms with `CoreBackend`, so ~7.1 ms of a Python page switch is
backend refresh and the rest is Textual layout/DOM work. Rust draws the new
screen immediately and refreshes its data asynchronously.

## Backend call latency

Means over 500 calls per method, repeated 3 times; the table shows the median
run. Python direct calls are `CoreBackend` in-process. "Python worker" is
`asyncio.to_thread`, the pattern the Textual UI uses for long actions. Rust
values are round trips through the persistent JSON bridge.

| Call | Python direct | Python worker | Rust bridge | Bridge vs direct |
|------|--------------|---------------|-------------|------------------|
| `summary` | 56.1 µs | 113.1 µs | 150.7 µs | **2.7x** slower |
| `doctor` | 82.2 µs | — | 208.0 µs | **2.5x** slower |
| `list_models` | 9.5 µs | — | 65.1 µs | **6.9x** slower |
| Dashboard batch (`summary` + `doctor` + `list_models`) | 153.7 µs | — | 382.4 µs | **2.5x** slower |

The bridge adds ~56–126 µs per call, or ~229 µs for the three-call dashboard
batch. For tiny calls the fixed pipe/JSON overhead dominates, which is why
`list_models` is 6.9x slower even though its absolute cost is only 65 µs.
The bridge is 1.33x slower than the Python worker-thread path for `summary`.

The first dashboard request after spawning the Rust backend is much more
expensive: **453 ms** cold, dominated by Python interpreter and import startup.
That cost is paid once per Rust TUI session and overlaps native startup.

## Memory, CPU, and footprint

| Metric | Python/Textual | Rust/ratatui |
|--------|---------------|--------------|
| TUI process RSS | **275.0 MiB** | **4.25 MiB** |
| Python backend child | — | **247.9 MiB** |
| Whole process tree | **275.0 MiB** | **252.1 MiB** |
| Idle CPU | **0.1%** | **0.5–0.6%** |
| Idle terminal output | **0 B/s** | **100 B/s** |
| TUI layer install size | **8.32 MiB** (Textual 5.10 + Rich 2.18 + parser deps) | **1.95 MiB** binary |

Both clients need Python and the core backend, so the install-size comparison
is only the UI layer. Textual alone is 5.10 MiB; excluding Rich, which the CLI
already needs, Textual plus parser dependencies is 5.98 MiB. The Rust binary is
1.95 MiB.

The Rust TUI process is 65x smaller than the Python TUI process, but the Python
child erases most of that advantage at the process-tree level: total Rust RSS is
only 22.9 MiB (8.3%) lower. The child is smaller than the Python TUI because it
does not import Textual or Rich.

Rust idles at 0.5–0.6% CPU versus 0.1% for Python because the Rust event loop
redraws unconditionally at 4 Hz (250 ms poll timeout), producing 100 B/s of
terminal output even when nothing changes. This is an implementation choice,
not a ratatui limitation.

## Measured advantages

### Python/Textual

- **Lower backend latency.** In-process calls are 2.5–2.7x faster for
  `summary`, `doctor`, and the dashboard batch, and 6.9x faster for
  `list_models`. No pipe, JSON encode/decode, or child process is involved.
- **Lower idle CPU.** 0.1% versus 0.5–0.6%, with zero idle terminal writes.
- **Single process.** No backend child lifecycle, bridge protocol, or
  two-part install. This is also why it uses less memory than the Rust TUI's
  two-process tree would suggest.
- **No stale first frame.** Data is loaded before the first paint, so the user
  never sees a shell with placeholder values.

### Python/Textual disadvantages

- **Slow first paint.** 1,152 ms versus 1.46 ms for the Rust shell, because
  Textual boot and synchronous backend loading run one after the other.
- **Slow navigation.** 51.8 ms key-to-screen versus 0.70 ms, and 36.0 ms
  switch-plus-render versus 0.247 ms. Textual layout/DOM work dominates.
- **Slow frames.** 2.10 ms per same-page frame (476 fps) versus 0.214 ms
  (4,684 fps).
- **Slow shutdown.** 407 ms versus 5.43 ms.
- **Higher total memory.** 275.0 MiB versus 252.1 MiB (8.3% higher).
- **Larger UI dependency set.** 8.32 MiB including Rich, or 5.98 MiB without
  it, versus a 1.95 MiB Rust binary.

### Rust/ratatui

- **Near-instant first paint.** 1.46 ms versus 1,152 ms (791x faster).
- **Faster data readiness.** 738 ms versus 1,152 ms (1.56x faster), because the
  backend child starts in parallel with the native UI.
- **Fast navigation.** 0.70 ms key-to-screen (74x faster) and 0.247 ms
  switch-plus-render (146x faster).
- **High frame throughput.** 0.214 ms per same-page frame (4,684 fps), 9.8x
  faster than Textual.
- **Fast shutdown.** 5.43 ms versus 407 ms (75x faster).
- **Small TUI process.** 4.25 MiB versus 275.0 MiB (65x smaller).
- **Small binary.** 1.95 MiB.

### Rust/ratatui disadvantages

- **IPC tax on every backend call.** 2.5–2.7x slower for `summary`, `doctor`,
  and the dashboard batch, and 6.9x slower for `list_models`. The absolute
  overhead is 56–126 µs per call.
- **The Python child dominates memory.** 247.9 MiB of the 252.1 MiB total.
  The native TUI's 4.25 MiB footprint is mostly offset at the process-tree
  level, leaving only an 8.3% total advantage.
- **Higher idle CPU and terminal writes.** 0.5–0.6% versus 0.1%, and 100 B/s
  versus 0 B/s, caused by the unconditional 4 Hz redraw.
- **Refreshed data can lag the backend response.** The cold bridge request
  completes in 453 ms, but the refreshed dashboard appears at 738 ms. The
  event loop can wait a full polling timeout before drawing the frame that
  applies the response.
- **Two-part install and version coupling.** The native binary still requires a
  compatible Python backend, so installation, upgrades, and troubleshooting
  involve both pieces.

## Bottom line

Rust/ratatui is the clear winner for perceived responsiveness: it paints almost
instantly, switches screens ~74–146x faster, renders frames ~10x faster, exits
~75x faster, and uses ~8% less memory overall. Python/Textual is the better
choice when backend-call efficiency, idle CPU, or single-process simplicity
matter more than UI latency; its in-process backend calls are 2.5–2.7x faster
and its idle CPU is 5–6x lower.

Because model loading, downloads, scans, and inference dominate real workloads,
these UI differences matter most during startup, navigation, and large table
updates. The two Rust regressions worth addressing next are the 4 Hz idle
redraw (idle CPU and terminal writes) and the ~285 ms delay between a backend
response and the refreshed frame.

## Reproducing

Build the release binary first:

```bash
make tui-rs-build
```

End-to-end PTY benchmark (5 runs per client; Linux only):

```bash
uv run python scripts/bench_tui.py --runs 5
uv run python scripts/bench_tui.py --runs 5 --client python-dummy --cpu-seconds 0
```

The harness writes full JSON to `/tmp/polymind-tui-bench.json` and uses
`/tmp/polymind-tui-bench-artifacts` as an empty artifact directory.

Python headless render benchmark:

```bash
uv run python scripts/bench_tui_render.py --backend core
uv run python scripts/bench_tui_render.py --backend dummy
```

Rust render and bridge benchmarks (ignored by default):

```bash
POLYMIND_BIN="$PWD/.venv/bin/polymind" \
POLYMIND_ARTIFACT_DIR=/tmp/polymind-tui-bench-artifacts \
cargo test --release --manifest-path tui-rs/Cargo.toml \
  bench_render_throughput -- --ignored --nocapture

POLYMIND_BIN="$PWD/.venv/bin/polymind" \
POLYMIND_ARTIFACT_DIR=/tmp/polymind-tui-bench-artifacts \
cargo test --release --manifest-path tui-rs/Cargo.toml \
  bench_bridge_latency -- --ignored --nocapture
```

## Methodology and caveats

- PTY runs spawn each client in a new session, start the timer before
  `Popen`, and wait for output markers. Marker detection is done on cumulative
  terminal bytes, so a marker split across reads is still found.
- RSS is the sum of `VmRSS` across the process tree. CPU is the sum of
  `utime + stime` over a 10 s window after a 2 s settle. At a 100 Hz tick,
  0.1% is near the measurement floor.
- Python rendering uses Textual's `run_test` and
  `Compositor.render_update(full=True)`. Rust rendering uses ratatui's
  `TestBackend` at the same size.
- The Rust render benchmark loads every page through the real bridge before
  timing, so tables and lists contain the same kind of data as normal use.
- Both clients used the same empty artifact directory. No model scans,
  downloads, or inference were involved; those are backend-bound and would
  dominate timings in a populated installation.
- Absolute numbers depend on the machine, terminal, Python/Rust versions, and
  fixture. Ratios are the useful part.
- The Rust idle-CPU and post-response-redraw numbers describe the current event
  loop, not limits of ratatui or crossterm.
