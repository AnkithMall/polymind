"""Headless render benchmark for the Python/Textual TUI.

This measures the Textual compositor without terminal I/O. It is the Python
counterpart to the ignored ``bench_render_throughput`` Rust test:

    uv run python scripts/bench_tui_render.py               # CoreBackend
    uv run python scripts/bench_tui_render.py --backend dummy

The ``core`` backend includes real page refreshes during navigation; ``dummy``
isolates the Textual layout and render cost.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from typing import Any

from polymind.client.tui.app import PAGES, PolymindApp
from polymind.client.tui.backend import CoreBackend, DummyBackend, TuiBackend


def stats(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    return {
        "count": len(ordered),
        "mean_s": statistics.mean(ordered),
        "p50_s": statistics.median(ordered),
        "p95_s": ordered[int(len(ordered) * 0.95) - 1],
        "min_s": ordered[0],
        "max_s": ordered[-1],
        "fps_mean": 1.0 / statistics.mean(ordered),
    }


async def measure(backend: TuiBackend, width: int, height: int) -> dict[str, Any]:
    app = PolymindApp(backend=backend)
    async with app.run_test(size=(width, height)) as pilot:
        await pilot.pause()
        for _ in range(2):
            for page in PAGES:
                app.show_page(page.page_id)
                await pilot.pause()
        app.show_page("dashboard")
        await pilot.pause()

        same_page = []
        for _ in range(1000):
            started = time.perf_counter()
            app.screen._compositor.render_update(
                full=True,
                screen_stack=app._background_screens,
            )
            same_page.append(time.perf_counter() - started)

        switch_render = []
        for index in range(600):
            page = PAGES[(index + 1) % len(PAGES)]
            started = time.perf_counter()
            app.show_page(page.page_id)
            app.screen._compositor.render_update(
                full=True,
                screen_stack=app._background_screens,
            )
            switch_render.append(time.perf_counter() - started)

    return {
        "backend": type(backend).__name__,
        "size": f"{width}x{height}",
        "same_page": stats(same_page),
        "switch_render": stats(switch_render),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=["core", "dummy"], default="core")
    parser.add_argument("--width", type=int, default=160)
    parser.add_argument("--height", type=int, default=45)
    parser.add_argument("--json", action="store_true", help="print JSON instead of a summary")
    args = parser.parse_args()

    backend = CoreBackend() if args.backend == "core" else DummyBackend()
    result = asyncio.run(measure(backend, args.width, args.height))

    if args.json:
        print(json.dumps(result, indent=2))
        return 0

    same = result["same_page"]
    switch = result["switch_render"]
    print(
        f"{result['backend']} same-page render: "
        f"p50={same['p50_s'] * 1e6:.1f}us mean={same['mean_s'] * 1e6:.1f}us "
        f"p95={same['p95_s'] * 1e6:.1f}us fps={same['fps_mean']:.1f}"
    )
    print(
        f"{result['backend']} switch + render:  "
        f"p50={switch['p50_s'] * 1e3:.3f}ms mean={switch['mean_s'] * 1e3:.3f}ms "
        f"p95={switch['p95_s'] * 1e3:.3f}ms fps={switch['fps_mean']:.1f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
