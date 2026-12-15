"""PTY benchmark for the Python/Textual and Rust/ratatui Polymind TUIs.

Linux-only: uses a pseudo-terminal and reads ``/proc`` for process-tree RSS and
CPU time. From the repository root, after building the Rust release binary:

    make tui-rs-build
    uv run python scripts/bench_tui.py --runs 5

The harness reports time to first frame, time to dashboard data, key-to-frame
latency, quit time, process-tree RSS, idle CPU, and idle terminal output. It
uses a temporary artifact directory, so it never writes to ``.polymind``.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import pty
import select
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import tempfile
import termios
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CLK_TCK = os.sysconf("SC_CLK_TCK")


@dataclass(frozen=True)
class Client:
    name: str
    command: list[str]
    first_frame: bytes
    data_ready: bytes
    interactions: list[tuple[bytes, bytes]] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)


@dataclass
class Run:
    ok: bool
    first_frame_s: float | None = None
    data_ready_s: float | None = None
    quit_s: float | None = None
    rss_kb: int | None = None
    cpu_percent: float | None = None
    idle_bytes_per_s: float | None = None
    interactions: list[dict[str, Any]] = field(default_factory=list)
    processes: list[dict[str, Any]] = field(default_factory=list)
    output_bytes: int = 0
    error: str | None = None


def clients() -> dict[str, Client]:
    python = str(ROOT / ".venv/bin/polymind")
    if not Path(python).exists():
        python = shutil.which("polymind") or ""
    if not python:
        raise SystemExit(
            "Could not find the Python Polymind CLI. Run from a checkout or install it."
        )

    rust = ROOT / "tui-rs/target/release/polymind-tui"
    if not rust.exists():
        raise SystemExit(f"Missing {rust}. Run `make tui-rs-build` first.")

    return {
        "python": Client(
            name="python",
            command=[python, "tui"],
            first_frame=b"Polymind Dashboard",
            data_ready=b"Pipeline:",
            interactions=[
                (b"2", b"Installed GGUF models"),
                (b"3", b"Detected CPU, memory"),
            ],
        ),
        "python-dummy": Client(
            name="python-dummy",
            command=[
                sys.executable,
                "-c",
                "from polymind.client.tui.app import PolymindApp; "
                "from polymind.client.tui.backend import DummyBackend; "
                "PolymindApp(backend=DummyBackend()).run()",
            ],
            first_frame=b"Polymind Dashboard",
            data_ready=b"Pipeline:",
        ),
        "rust": Client(
            name="rust",
            command=[str(rust)],
            first_frame=b"POLYMIND",
            data_ready=b"Dashboard refreshed",
            interactions=[
                (b"2", b"Installed models"),
                (b"3", b"f scan"),
            ],
            env={"POLYMIND_BIN": python},
        ),
    }


def read_status(pid: int) -> dict[str, int]:
    try:
        text = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return {}
    values = {}
    for line in text.splitlines():
        if line.startswith(("VmRSS:", "VmHWM:")):
            key, value, _unit = line.split()
            values[key.rstrip(":")] = int(value)
    return values


def children(pid: int) -> list[int]:
    """Collect children from every thread (Linux tracks them per thread)."""
    found: list[int] = []
    try:
        tasks = Path(f"/proc/{pid}/task").iterdir()
    except OSError:
        return found
    for task in tasks:
        try:
            text = (task / "children").read_text()
        except OSError:
            continue
        found.extend(int(value) for value in text.split())
    return found


def process_tree(pid: int) -> list[int]:
    result = [pid]
    for child in children(pid):
        result.extend(process_tree(child))
    return result


def cpu_ticks(pid: int) -> int:
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return 0
    fields = text[text.rfind(")") + 2 :].split()
    # utime and stime are fields 14 and 15 in proc(5); 11 and 12 here.
    return int(fields[11]) + int(fields[12])


def tree_usage(pid: int) -> tuple[int, int]:
    pids = process_tree(pid)
    rss = sum(read_status(item).get("VmRSS", 0) for item in pids)
    ticks = sum(cpu_ticks(item) for item in pids)
    return rss, ticks


def process_details(pid: int) -> list[dict[str, Any]]:
    details = []
    for item in process_tree(pid):
        try:
            command = Path(f"/proc/{item}/cmdline").read_bytes().replace(b"\0", b" ")
        except OSError:
            command = b""
        details.append(
            {
                "pid": item,
                "rss_kb": read_status(item).get("VmRSS", 0),
                "command": command.decode("utf-8", "replace").strip(),
            }
        )
    return details


def drain(master: int, output: bytearray, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        timeout = max(0.0, min(0.05, deadline - time.monotonic()))
        ready, _, _ = select.select([master], [], [], timeout)
        if not ready:
            continue
        try:
            chunk = os.read(master, 65536)
        except OSError:
            return
        if not chunk:
            return
        output.extend(chunk)


def wait_for_marker(
    master: int,
    output: bytearray,
    marker: bytes,
    start: int,
    deadline: float,
) -> bool:
    while time.monotonic() < deadline:
        if output.find(marker, start) != -1:
            return True
        ready, _, _ = select.select([master], [], [], 0.005)
        if not ready:
            continue
        try:
            chunk = os.read(master, 65536)
        except OSError:
            return False
        if not chunk:
            return False
        output.extend(chunk)
    return False


def stop(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def run_once(
    client: Client,
    artifacts: Path,
    settle: float,
    cpu_seconds: float,
    timeout: float,
) -> Run:
    env = os.environ.copy()
    env.update(
        {
            "TERM": "xterm-256color",
            "COLORTERM": "truecolor",
            "POLYMIND_ARTIFACT_DIR": str(artifacts),
            **client.env,
        }
    )
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 45, 160, 0, 0))
    started = time.perf_counter()
    proc = subprocess.Popen(
        client.command,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=env,
        cwd=ROOT,
        start_new_session=True,
        close_fds=True,
    )
    os.close(slave)
    output = bytearray()

    try:
        deadline = started + timeout
        if not wait_for_marker(master, output, client.first_frame, 0, deadline):
            return Run(
                ok=False,
                error="first-frame marker not found",
                output_bytes=len(output),
            )
        first_frame = time.perf_counter() - started

        if not wait_for_marker(master, output, client.data_ready, 0, deadline):
            return Run(
                ok=False,
                error="data-ready marker not found",
                output_bytes=len(output),
            )
        data_ready = time.perf_counter() - started

        drain(master, output, settle)
        rss, _ = tree_usage(proc.pid)
        details = process_details(proc.pid)

        cpu_percent = None
        idle_bytes_per_s = None
        if cpu_seconds > 0:
            _, before = tree_usage(proc.pid)
            bytes_before = len(output)
            cpu_started = time.perf_counter()
            drain(master, output, cpu_seconds)
            cpu_elapsed = time.perf_counter() - cpu_started
            _, after = tree_usage(proc.pid)
            cpu_percent = (after - before) / CLK_TCK / cpu_elapsed * 100.0
            idle_bytes_per_s = (len(output) - bytes_before) / cpu_elapsed

        interactions = []
        offset = len(output)
        for _cycle in range(3):
            for key, marker in client.interactions:
                interaction_started = time.perf_counter()
                os.write(master, key)
                found = wait_for_marker(
                    master,
                    output,
                    marker,
                    offset,
                    interaction_started + 5.0,
                )
                interactions.append(
                    {
                        "marker": marker.decode("utf-8", "replace"),
                        "ok": found,
                        "latency_s": time.perf_counter() - interaction_started if found else None,
                    }
                )
                offset = len(output)

        quit_started = time.perf_counter()
        os.write(master, b"q")
        quit_s = None
        quit_deadline = quit_started + 10.0
        while time.monotonic() < quit_deadline:
            drain(master, output, 0.02)
            if proc.poll() is not None:
                quit_s = time.perf_counter() - quit_started
                break
        if quit_s is None:
            stop(proc)
            return Run(
                ok=False,
                error="process did not quit after 'q'",
                output_bytes=len(output),
            )

        return Run(
            ok=True,
            first_frame_s=first_frame,
            data_ready_s=data_ready,
            quit_s=quit_s,
            rss_kb=rss,
            cpu_percent=cpu_percent,
            idle_bytes_per_s=idle_bytes_per_s,
            interactions=interactions,
            processes=details,
            output_bytes=len(output),
        )
    finally:
        stop(proc)
        try:
            os.close(master)
        except OSError:
            pass


def median(values: list[float]) -> float:
    return statistics.median(values)


def summary(name: str, runs: list[Run]) -> dict[str, Any]:
    ok = [run for run in runs if run.ok]
    latencies = [
        interaction["latency_s"]
        for run in ok
        for interaction in run.interactions
        if interaction["ok"] and interaction["latency_s"] is not None
    ]
    data: dict[str, Any] = {
        "client": name,
        "runs": len(runs),
        "ok": len(ok),
        "failed": len(runs) - len(ok),
    }
    for key in ("first_frame_s", "data_ready_s", "quit_s", "rss_kb", "cpu_percent"):
        values = [getattr(run, key) for run in ok if getattr(run, key) is not None]
        if values:
            data[key] = {
                "median": median(values),
                "min": min(values),
                "max": max(values),
            }
    if latencies:
        data["interaction_s"] = {
            "median": median(latencies),
            "min": min(latencies),
            "max": max(latencies),
            "count": len(latencies),
        }
    idle = [run.idle_bytes_per_s for run in ok if run.idle_bytes_per_s is not None]
    if idle:
        data["idle_bytes_per_s"] = median(idle)
    return data


def print_summary(data: dict[str, Any]) -> None:
    print(f"\n{data['client']}: {data['ok']}/{data['runs']} runs")
    labels = [
        ("first_frame_s", "first frame", 1000.0, "ms"),
        ("data_ready_s", "data ready", 1000.0, "ms"),
        ("interaction_s", "key to frame", 1000.0, "ms"),
        ("quit_s", "quit", 1000.0, "ms"),
        ("rss_kb", "process-tree RSS", 1 / 1024, "MiB"),
        ("cpu_percent", "idle CPU", 1.0, "%"),
    ]
    for key, label, scale, unit in labels:
        value = data.get(key)
        if not value:
            continue
        prefix = "  " if key != "interaction_s" else "  "
        count = f" (n={value['count']})" if "count" in value else ""
        print(
            f"{prefix}{label:<18}{value['median'] * scale:9.3f} {unit}"
            f"   min {value['min'] * scale:.3f}   max {value['max'] * scale:.3f}{count}"
        )
    if "idle_bytes_per_s" in data:
        print(f"  {'idle terminal I/O':<18}{data['idle_bytes_per_s']:9.1f} B/s")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--settle", type=float, default=2.0)
    parser.add_argument("--cpu-seconds", type=float, default=10.0)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument(
        "--client",
        choices=[*clients(), "both"],
        default="both",
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        default=Path(tempfile.gettempdir()) / "polymind-tui-bench-artifacts",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(tempfile.gettempdir()) / "polymind-tui-bench.json",
    )
    args = parser.parse_args()

    available = clients()
    names = ["python", "rust"] if args.client == "both" else [args.client]
    artifacts = args.artifacts.expanduser().resolve()
    artifacts.mkdir(parents=True, exist_ok=True)

    results: dict[str, list[Run]] = {}
    for name in names:
        runs = []
        for index in range(args.runs):
            result = run_once(
                available[name],
                artifacts=artifacts,
                settle=args.settle,
                cpu_seconds=args.cpu_seconds,
                timeout=args.timeout,
            )
            runs.append(result)
            if result.ok:
                key_ms = median(
                    [
                        item["latency_s"]
                        for item in result.interactions
                        if item["ok"] and item["latency_s"] is not None
                    ]
                    or [0.0]
                )
                cpu = "n/a" if result.cpu_percent is None else f"{result.cpu_percent:.2f}%"
                print(
                    f"{name} run {index + 1}: "
                    f"first={result.first_frame_s * 1000:.3f}ms "
                    f"data={result.data_ready_s * 1000:.1f}ms "
                    f"key={key_ms * 1000:.3f}ms "
                    f"quit={result.quit_s * 1000:.1f}ms "
                    f"rss={result.rss_kb / 1024:.1f}MiB "
                    f"cpu={cpu}",
                    flush=True,
                )
            else:
                print(f"{name} run {index + 1}: FAILED: {result.error}", flush=True)
        results[name] = runs

    summaries = [summary(name, runs) for name, runs in results.items()]
    for data in summaries:
        print_summary(data)

    payload = {
        "environment": {
            "platform": os.uname().sysname,
            "release": os.uname().release,
            "machine": os.uname().machine,
            "python": sys.version.split()[0],
            "terminal": "160x45",
        },
        "summary": summaries,
        "runs": {
            name: [
                {
                    **{
                        key: getattr(run, key)
                        for key in (
                            "ok",
                            "first_frame_s",
                            "data_ready_s",
                            "quit_s",
                            "rss_kb",
                            "cpu_percent",
                            "idle_bytes_per_s",
                            "output_bytes",
                            "error",
                        )
                    },
                    "interactions": run.interactions,
                    "processes": run.processes,
                }
                for run in runs
            ]
            for name, runs in results.items()
        },
    }
    args.output.expanduser().resolve().write_text(json.dumps(payload, indent=2) + "\n")
    print(f"\nSaved {args.output}")
    return 0 if all(run.ok for runs in results.values() for run in runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
