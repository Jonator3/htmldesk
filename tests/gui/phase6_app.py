"""The app that tests/gui/phase6_driver.py drives: examples/dev/phase6 in a real window, running a script of its own.

It plays animations through the real run loop and clock, prints CHECK lines for the driver and SHOT lines when
the screen should be photographed.
"""

import asyncio
import importlib.util
import math
import os
import re
import time
from pathlib import Path

os.environ.setdefault("HTMLDESK_AUDIO", "null")

import htmldesk
from htmldesk import animation

path = Path(__file__).resolve().parents[2] / "examples" / "dev" / "phase6" / "app.py"
spec = importlib.util.spec_from_file_location("phase6_example", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

window = module.Demo()
window.title = "anim6win"


def check(name, ok, detail=""):
    print(f"CHECK {name} {'ok' if ok else 'FAIL'} {detail}", flush=True)


def translate_x(element):
    m = re.search(r"translate\(([-\d.]+)px", element.style.get("transform") or "")
    return float(m.group(1)) if m else 0.0


async def shot(name, before=0.4, after=0.6):
    """Wait ``before`` seconds, ask the driver for a screenshot, give it ``after`` seconds to take it."""
    await asyncio.sleep(before)
    print(f"SHOT {name}", flush=True)
    await asyncio.sleep(after)


async def script():
    await asyncio.sleep(0.6)
    box = window["p-box"]

    # 1: a tween passes through the middle and ends exactly on target
    a = htmldesk.animate(box, translate_x=(0, 100), duration=0.6, easing="linear")
    await asyncio.sleep(0.3)
    mid = translate_x(box)
    check("tween_midway", 15 < mid < 85, f"x={mid:.1f}")
    result = await a
    check("tween_end", translate_x(box) == 100 and result is True and a.done, f"x={translate_x(box)}")

    # 2: how often the engine runs while something animates
    from htmldesk import _native

    steps0 = _native._anim_steps()
    forever = htmldesk.animate(box, rotate=(0, 360), duration=1, easing="linear", repeat=math.inf)
    t0 = time.perf_counter()
    await asyncio.sleep(1.0)
    rate = (_native._anim_steps() - steps0) / (time.perf_counter() - t0)
    forever.cancel()
    check("frame_rate", 45 < rate < 75, f"{rate:.0f} steps/s")
    check("cancel_stops_engine", _native._anim_active() == 0, str(_native._anim_active()))

    # 3: the demo's own buttons
    window.race(None)
    await shot("race_mid", 0.6, 1.5)
    window.morph(None)
    await shot("morph", 0.45, 1.0)
    window.stagger(None)
    await asyncio.sleep(0.2)
    window.sequence_demo(None)
    await shot("sequence", 0.5, 1.5)
    check("sequence_status", window["status"].inner_text == "sequence finished", window["status"].inner_text)
    window.spin(None)
    await shot("spinner", 0.45, 0.3)
    window.spin(None)
    await asyncio.sleep(0.4)

    # 4: an async handler awaiting animations
    await window.await_demo(None)
    check("await_handler", "finished (second returned True)" in window["status"].inner_text, window["status"].inner_text)
    print("DONE", flush=True)
    htmldesk.quit()


htmldesk.create_task(script())
htmldesk.run(dev=False)
