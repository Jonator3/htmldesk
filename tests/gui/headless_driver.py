"""The same input, sent to a real window (xdotool) and to a headless one (htmldesk.testing),
must give the same events.

Needs a display (run it under ``xvfb-run``) and ``xdotool``; see run.sh.
"""

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from htmldesk.testing import headless

import headless_app

XDOTOOL = os.environ.get("XDOTOOL") or shutil.which("xdotool")
if not XDOTOOL or not os.environ.get("DISPLAY"):
    print("SKIP: needs xdotool and a display (run under xvfb-run)")
    sys.exit(77)

lines = queue.Queue()
seen = []


def reader(stream):
    for line in stream:
        lines.put(line.rstrip("\n"))


def tool(*args):
    return subprocess.run([XDOTOOL, *args], capture_output=True, text=True).stdout.strip()


def expect(prefix, timeout=6):
    """Wait for an output line starting with ``prefix``; return it."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            line = lines.get(timeout=0.1)
        except queue.Empty:
            continue
        seen.append(line)
        if line.startswith(prefix):
            return line
    raise AssertionError(f"timed out waiting for {prefix!r}; saw {seen[-8:]}")


def window(name, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        found = tool("search", "--name", f"^{name}$").split()
        if found:
            return found[0]
        time.sleep(0.2)
    raise AssertionError(f"window {name!r} never appeared")


def focus(win):
    """No window manager runs under xvfb, so hand the keyboard focus over ourselves."""
    tool("windowfocus", win)
    time.sleep(0.3)


checks = []


def check(name, ok):
    checks.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name)


def events():
    """The events the real window has reported since the last call."""
    time.sleep(0.6)
    found = []
    while not lines.empty():
        line = lines.get()
        if line.startswith("EVENT "):
            found.append(line[6:])
    return found


def move(x, y):
    tool("mousemove", str(x), str(y))
    time.sleep(0.3)


def real_click(x, y, *extra):
    move(x, y)
    tool("click", *extra, "1") if extra else tool("click", "1")
    time.sleep(0.7)  # not a double click with the next one


STEPS = [
    ("click a button", lambda: real_click(70, 40), lambda t: t.click("#b")),
    ("double click", lambda: (move(70, 40), tool("click", "--repeat", "2", "--delay", "90", "1"), time.sleep(0.7)),
     lambda t: t.double_click("#b")),
    ("right click", lambda: (move(70, 40), tool("click", "3")), lambda t: t.right_click("#b")),
    ("focus a text field", lambda: real_click(120, 95), lambda t: t.click("#text")),
    ("type", lambda: tool("type", "--delay", "60", "ab 1"), lambda t: t.type("ab 1")),
    ("Backspace", lambda: tool("key", "BackSpace"), lambda t: t.press("Backspace")),
    ("Tab to the checkbox", lambda: tool("key", "Tab"), lambda t: t.press("Tab")),
    ("toggle the checkbox", lambda: real_click(26, 136), lambda t: t.click("#check")),
    ("one wheel notch down", lambda: (move(120, 220), tool("click", "5")), lambda t: t.wheel("#box", dy=20)),
    ("one wheel notch up", lambda: tool("click", "4"), lambda t: t.wheel("#box", dy=-20)),
    ("focus the form field", lambda: real_click(375, 35), lambda t: t.click("#name")),
    ("Enter submits", lambda: (tool("type", "x"), time.sleep(0.2), tool("key", "Return")),
     lambda t: (t.type("x"), t.press("Enter"))),
]

app = subprocess.Popen([sys.executable, str(Path(__file__).with_name("headless_app.py"))], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True)
threading.Thread(target=reader, args=(app.stdout,), daemon=True).start()
try:
    expect("READY")
    main = window("headless-compare")
    time.sleep(1.0)
    focus(main)
    real = []
    for name, do, _ in STEPS:
        do()
        real.append(events())
finally:
    if app.poll() is None:
        app.kill()

simulated = []
with headless(size=(600, 400)) as t:
    found = []
    headless_app.build(found.append)
    t.settle()
    for name, _, do in STEPS:
        found.clear()
        do(t)
        simulated.append(list(found))

for (name, _, _), a, b in zip(STEPS, real, simulated):
    check(name, a == b and a)
    if a != b:
        print("     real:    ", a)
        print("     headless:", b)

failed = [name for name, ok in checks if not ok]
print(f"\n{len(checks) - len(failed)} of {len(checks)} checks passed")
sys.exit(1 if failed else 0)
