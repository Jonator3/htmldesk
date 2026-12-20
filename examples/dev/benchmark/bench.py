"""Benchmark: DOM work and animation pacing, for the Vulkan and the CPU renderer.

    python examples/dev/benchmark/bench.py                      # auto renderer, 1280x720
    python examples/dev/benchmark/bench.py --renderer cpu
    python examples/dev/benchmark/bench.py --size 1920x1080
    python examples/dev/benchmark/bench.py --size 3840x2160     # 4K (the window may be capped by your screen)
    python examples/dev/benchmark/bench.py --compare            # runs vulkan, then cpu, and prints both side by side
    python examples/dev/benchmark/bench.py --seconds 5          # longer animation runs (default 3)

Leave the window alone while it runs (about 30 seconds); moving or covering it changes the numbers.
Results go to the terminal and to `benchmark-results-<renderer>-<size>.json` in the current folder.

What the numbers mean
  DOM rows         Python time for one operation (build rows, change 1000 elements, query).
  Animation rows   a loop changes the page as fast as it can for a few seconds, and the window
                   counts the frames it really draws. "frames/s" is the effective frame rate of
                   that scene (one frame is drawn per change, so it tops out near your
                   screen / loop rate); "frame gap" is the time between two frames (p95 and max
                   show hitches; 16.7 ms = 60 fps); "draw" is how long layout + painting + presenting
                   one frame took.
"""

import argparse
import asyncio
import json
import statistics
import subprocess
import sys
import time

import htmldesk
from htmldesk import Window

parser = argparse.ArgumentParser()
parser.add_argument("--renderer", default="auto", choices=["auto", "vulkan", "cpu"])
parser.add_argument("--size", default="1280x720")
parser.add_argument("--seconds", type=float, default=3.0)
parser.add_argument("--compare", action="store_true")
args = parser.parse_args()

if args.compare:
    results = {}
    import os

    for name in ("vulkan", "cpu"):
        if os.path.exists(f"benchmark-results-{name}-{args.size}.json"):
            os.remove(f"benchmark-results-{name}-{args.size}.json")  # never show an older run
        print(f"\n===== {name} =====", flush=True)
        proc = subprocess.run(
            [sys.executable, __file__, "--renderer", name, "--size", args.size, "--seconds", str(args.seconds)]
        )
        try:
            with open(f"benchmark-results-{name}-{args.size}.json") as f:
                results[name] = json.load(f)
        except OSError:
            print(f"{name}: no result (exit code {proc.returncode})")
    if len(results) == 2:
        v, c = results["vulkan"], results["cpu"]
        print(f"\n{'':34}{'vulkan':>14}{'cpu':>14}")
        for key in v["results"]:
            a, b = v["results"][key], c["results"].get(key)
            print(f"{key:34}{a:>14}{b if b is not None else '-':>14}")
    sys.exit(0)

WIDTH, HEIGHT = (int(n) for n in args.size.lower().split("x"))

PAGE = """<!DOCTYPE html><html><head><style>
  body { margin: 0; font-family: sans-serif; font-size: 13px; }
  #bar { position: absolute; left: 0; top: 0; right: 0; height: 56px; padding: 8px 12px; background: var(--surface); }
  #stage { position: absolute; left: 0; top: 56px; right: 0; bottom: 0; overflow: hidden; }
  #ball { position: absolute; width: 40px; height: 40px; border-radius: 20px; background: var(--accent); left: 0; top: 20px; }
  .box { float: left; width: 24px; height: 24px; margin: 2px; }
  .row { height: 22px; padding: 0 8px; border-bottom: 1px solid var(--border); }
  #list { position: absolute; left: 0; top: 80px; right: 0; bottom: 0; overflow-y: scroll; }
</style></head><body>
  <div id="bar"><b id="title">benchmark</b><br><span id="now">starting...</span></div>
  <div id="stage"><div id="ball"></div><div id="list"></div></div>
</body></html>"""

window = Window(html=PAGE, title="htmldesk benchmark", width=WIDTH, height=HEIGHT)
results = {}
table = []


def say(key, value, text):
    results[key] = value
    table.append((key, text))
    print(f"{key:34}{text}", flush=True)


def timed(label, fn, repeat=1):
    start = time.perf_counter()
    for _ in range(repeat):
        fn()
    ms = (time.perf_counter() - start) * 1000 / repeat
    say(label, round(ms, 2), f"{ms:9.2f} ms")
    return ms


async def animate(label, step, seconds):
    """Change the page once per tick for `seconds`, and report the frames that were really drawn."""
    htmldesk.frame_log()  # reset
    start = time.perf_counter()
    end = start + seconds
    ticks = 0
    while time.perf_counter() < end:
        step(ticks)
        ticks += 1
        await asyncio.sleep(0)
    await asyncio.sleep(0.1)
    elapsed = time.perf_counter() - start
    frames = htmldesk.frame_log()
    if len(frames) < 3:
        say(f"{label}: frames/s", 0, "no frames drawn")
        return
    gaps = sorted(g for g, _ in frames)
    draws = sorted(d for _, d in frames)

    def pct(values, p):
        return values[min(len(values) - 1, int(len(values) * p))]

    say(f"{label}: frames/s", round(len(frames) / elapsed, 1), f"{len(frames) / elapsed:9.1f}")
    say(f"{label}: frame gap p50 ms", round(pct(gaps, 0.5), 2), f"{pct(gaps, 0.5):9.2f}")
    say(f"{label}: frame gap p95 ms", round(pct(gaps, 0.95), 2), f"{pct(gaps, 0.95):9.2f}")
    say(f"{label}: frame gap max ms", round(gaps[-1], 2), f"{gaps[-1]:9.2f}")
    say(f"{label}: draw p50 ms", round(pct(draws, 0.5), 2), f"{pct(draws, 0.5):9.2f}")
    say(f"{label}: draw p95 ms", round(pct(draws, 0.95), 2), f"{pct(draws, 0.95):9.2f}")


async def main():
    await asyncio.sleep(1.0)  # let the window appear
    window["now"].inner_text = "running ... do not touch the window"
    real = window.viewport_size
    print(f"asked for {WIDTH}x{HEIGHT}; the window really draws {real[0]}x{real[1]} pixels", flush=True)
    if (real[0], real[1]) != (WIDTH, HEIGHT):
        print("  (the desktop capped or scaled the window: the results are for the real size)", flush=True)
    stage, ball, lst = window["stage"], window["ball"], window["list"]
    secs = args.seconds
    width = max(200, WIDTH - 60)

    # ---- DOM work ------------------------------------------------------------------------
    for count in (1000, 10_000):
        rows = "".join(f'<div class="row" id="r{i}">row {i}</div>' for i in range(count))
        timed(f"build {count} rows (inner_html)", lambda r=rows: setattr(lst, "inner_html", r))
        await asyncio.sleep(0.3)
    timed("query_selector_all('.row') x10k", lambda: window.query_selector_all(".row"))
    row_elements = [window[f"r{i}"] for i in range(1000)]
    timed("1000 x inner_text", lambda: [e.__setattr__("inner_text", "changed") for e in row_elements])
    timed("1000 x class_name", lambda: [e.__setattr__("class_name", "row hot") for e in row_elements])
    timed("1000 x set_attribute(style)", lambda: [e.set_attribute("style", "color:red") for e in row_elements])
    timed("1000 lookups by id", lambda: [window[f"r{i}"] for i in range(1000)])
    await asyncio.sleep(0.5)

    # ---- animation pacing ----------------------------------------------------------------
    lst.inner_html = ""
    await animate(
        "1 moving element",
        lambda i: ball.set_attribute("style", f"left:{(i * 7) % width}px"),
        secs,
    )

    boxes = "".join(f'<div class="box" id="b{i}"></div>' for i in range(1000))
    lst.inner_html = boxes
    box_elements = [window[f"b{i}"] for i in range(1000)]
    palette = ["#4493f8", "#3fb950", "#d29922", "#f85149", "#a371f7"]
    await animate(
        "1000 boxes recoloured",
        lambda i: [b.set_attribute("style", f"background:{palette[(i + n) % 5]}") for n, b in enumerate(box_elements)],
        secs,
    )

    lst.inner_html = "".join(f'<div class="row">row {i}</div>' for i in range(10_000))
    await asyncio.sleep(0.5)
    await animate(
        "10k rows + 1 moving element",
        lambda i: ball.set_attribute("style", f"left:{(i * 7) % width}px"),
        secs,
    )

    window["now"].inner_text = "done: see the terminal"
    renderer = htmldesk.active_renderer()
    results_doc = {"renderer": renderer, "size": args.size, "real_size": f"{real[0]}x{real[1]}", "seconds": secs, "results": results}
    name = args.renderer if args.renderer != "auto" else (renderer or "auto")
    with open(f"benchmark-results-{name}-{args.size}.json", "w") as f:
        json.dump(results_doc, f, indent=2)
    print(f"\nrenderer in use: {renderer}; window {args.size}; saved benchmark-results-{name}-{args.size}.json", flush=True)
    await asyncio.sleep(0.5)
    htmldesk.quit()


htmldesk.create_task(main())
htmldesk.run(renderer=args.renderer)
