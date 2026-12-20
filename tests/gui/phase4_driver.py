"""Drives phase4_app.py in a real window: Phase 4 (frames, links, navigation) end to end.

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
    [sys.executable, str(Path(__file__).with_name("phase4_app.py"))],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    env={**os.environ, "HTMLDESK_AUDIO": "null"},
)
threading.Thread(target=reader, args=(app.stdout,), daemon=True).start()

try:
    main = window("main4")
    time.sleep(2.0)  # first render
    focus(main)
    check("the frames were set up with their controllers", expect("SETUP main home.html") and expect("SETUP side side.html"))

    # <a href target="main"> on the page loads the view into that frame
    click(50, 21)
    check("a link with target=name tears the old view down", expect("TEARDOWN main home.html") == "TEARDOWN main home.html")
    check("a link with target=name loads the view into the frame", expect("NAV") == "NAV main settings.html navigate")

    # a link without target, inside a frame, loads into that frame (_self)
    click(55, 132)
    check("a link inside a frame loads into the same frame", expect("NAV") == "NAV main home.html navigate")

    # handlers of a frame controller only see their own frame
    click(84, 92)
    check("the frame's @on id handler fired", expect("FRAME home hb") == "FRAME home hb")
    check("the frame's selector handler fired", expect("FRAME-ANY") == "FRAME-ANY hb")
    expect_nothing("PAGE-ANY")
    check("the page's selector handler does not see the frame's button", True)

    # a button that navigates its own frame (the clicked element goes away during the click)
    click(191, 86)
    check("a button can navigate its own frame from its handler", expect("NAV") == "NAV main settings.html navigate")
    click(55, 132)
    check("and the window keeps working afterwards", expect("NAV") == "NAV main home.html navigate")

    # ... and the window's handlers only see the page
    click(75, 326)
    check("the page's @on id handler fired", expect("PAGE page-btn") == "PAGE page-btn")
    check("the page's selector handler fired", expect("PAGE-ANY") == "PAGE-ANY page-btn")
    expect_nothing("FRAME")
    check("the frame's handlers do not see the page's button", True)

    # a link in one frame that targets another
    click(488, 82)
    check("a link in the side frame with target=main loads into main", expect("NAV") == "NAV main settings.html navigate")

    # back / forward
    click(335, 326)
    check("back() fires NAVIGATED with kind=back", expect("NAV") == "NAV main home.html back")
    check("back() goes back in the frame's history", expect("BACK") == "BACK True")
    click(595, 326)
    check("forward() fires NAVIGATED with kind=forward", expect("NAV") == "NAV main settings.html forward")
    check("forward() goes forward again", expect("FORWARD") == "FORWARD True")

    # navigate() from Python into another frame
    click(205, 326)
    check("window.navigate(target=side) from a handler", expect("NAV") == "NAV side settings.html navigate")

    # set_attribute("src", ...) on the frame
    click(335, 326)  # back to home first, so that the src change is a real change
    expect("BACK")
    click(465, 326)
    check("setting src on the frame element loads the view", expect("NAV") == "NAV main settings.html src")

    # target=_blank is ignored with a warning; target=_top replaces the whole page
    click(240, 21)
    expect_nothing("NAV")
    check("target=_blank does nothing", True)
    click(143, 21)
    check("target=_top replaces the whole page and fires NAVIGATED for the window", expect("NAV") == "NAV None other.html navigate")
    click(70, 40)
    check("after navigating, the @on(optional=True) handler of the new page works", expect("OTHER ob") == "OTHER ob")
    click(60, 90)
    check("a link in the new page goes back to the first view (frames are back)", expect("NAV") == "NAV None main.html navigate")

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
