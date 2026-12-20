"""Drives navigation_app.py (examples/navigation) in a real window: links, frames and navigation from Python.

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


def click(x, y, hold=None):
    tool("mousemove", str(x), str(y))
    time.sleep(0.25)
    if hold:
        tool("keydown", hold)
    tool("click", "1")
    if hold:
        tool("keyup", hold)
    time.sleep(0.25)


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


def expect_nothing(prefix, wait=1.2):
    end = time.time() + wait
    while time.time() < end:
        try:
            line = lines.get(timeout=0.1)
        except queue.Empty:
            continue
        seen.append(line)
        assert not line.startswith(prefix), f"unexpected {line!r}"


def window(name, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        found = tool("search", "--name", f"^{name}$").split()
        if found:
            return found[0]
        time.sleep(0.2)
    raise AssertionError(f"window {name!r} never appeared")


def close_window(win):
    """What a window manager's close button does: ask the window to close (WM_DELETE_WINDOW)."""
    from Xlib import X, display, protocol

    d = display.Display()
    target = d.create_resource_object("window", int(win))
    event = protocol.event.ClientMessage(
        window=target,
        client_type=d.intern_atom("WM_PROTOCOLS"),
        data=(32, [d.intern_atom("WM_DELETE_WINDOW"), X.CurrentTime, 0, 0, 0]),
    )
    target.send_event(event, event_mask=X.NoEventMask)
    d.flush()
    d.close()


def focus(win):
    """No window manager runs under xvfb, so hand the keyboard focus over ourselves."""
    tool("windowfocus", win)
    time.sleep(0.3)


checks = []


def check(name, condition):
    checks.append((name, bool(condition)))
    print(("PASS " if condition else "FAIL ") + name, flush=True)


app = subprocess.Popen(
    [sys.executable, str(Path(__file__).with_name("navigation_app.py"))],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    env={**os.environ, "HTMLDESK_AUDIO": "null"},
)
threading.Thread(target=reader, args=(app.stdout,), daemon=True).start()


def nav(expected):
    return expect("NAV").strip() == expected


try:
    main = window("navwin")
    time.sleep(2.0)  # first render
    focus(main)

    click(40, 96)  # menu link, target="content"
    check("a link with target=name loads into that frame", nav("NAV content topics.html navigate"))
    click(286, 209)  # link inside the page, target="reader" (a frame inside the content frame)
    check("a link can target a frame nested in the page", nav("NAV reader topic-b.html navigate"))
    click(240, 209)
    check("the nested frame has its own link target", nav("NAV reader topic-a.html navigate"))
    click(376, 364)  # target="_parent"
    check("target=_parent loads into the frame around the link's frame", nav("NAV content welcome.html navigate"))

    click(40, 130)  # no target: the frame the link is in (the menu)
    check("a link without target loads into its own frame", nav("NAV menu menu2.html navigate"))
    click(60, 96)
    check("the new menu page still targets the content frame", nav("NAV content about.html navigate"))

    click(236, 21)  # Back button -> window.back("content")
    check("back() steps the content frame back", nav("NAV content welcome.html back"))
    click(326, 21)  # Forward button
    check("forward() steps it forward again", nav("NAV content about.html forward"))

    click(372, 62)  # navigate("greeting.html", {...}, target="content")
    check("navigate() from Python passes data to the template", nav("NAV content greeting.html navigate Ada"))
    click(298, 268)  # a Frame controller navigating its own frame from a click inside it
    check("a frame controller can navigate its own frame", nav("NAV content greeting.html navigate Linus"))
    click(490, 62)  # set_attribute("src", "about.html")
    check("setting src loads a view", nav("NAV content about.html src"))

    click(40, 62)  # menu2: "<- Links" (menu.html), no target
    check("the menu frame goes back to its first page by a link", nav("NAV menu menu.html navigate"))
    click(40, 165)  # target="_top"
    check("target=_top replaces the whole window", nav("NAV None fullpage.html navigate"))
    click(100, 157)  # window.back() from Python
    check("window.back() returns to the frames", nav("NAV None index.html back"))
    click(40, 62)
    check("the links work again after coming back", nav("NAV content welcome.html navigate"))
    click(624, 62)  # navigate("fullpage.html") for the whole window
    check("navigate() without a target replaces the whole window", nav("NAV None fullpage.html navigate"))

    focus(main)
    close_window(main)
    check("htmldesk.run() returned", expect("RUN RETURNED") == "RUN RETURNED")
    app.wait(timeout=10)
    check("the process exited cleanly", app.returncode == 0)
finally:
    if app.poll() is None:
        app.kill()
    print("--- app output ---")
    print("\n".join(seen[-60:]))

failed = [name for name, ok in checks if not ok]
print(f"\n{len(checks) - len(failed)} of {len(checks)} checks passed")
sys.exit(1 if failed else 0)
