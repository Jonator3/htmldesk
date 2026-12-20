"""Drives phase5_app.py (examples/dev/phase5) in a real window: markdown pages, typing into a textarea, dialog.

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
    [sys.executable, str(Path(__file__).with_name("phase5_app.py"))],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    env={**os.environ, "HTMLDESK_AUDIO": "null"},
)
threading.Thread(target=reader, args=(app.stdout,), daemon=True).start()


def key(*names):
    tool("key", *names)
    time.sleep(0.2)


try:
    check("an <md> block in a view was rendered (heading, table, code block)",
          expect("ABOUT").startswith("ABOUT Markdown in htmldesk (Phase 5) | 1 table 1 pre"))
    main = window("md5win")
    time.sleep(2.0)  # first render
    focus(main)

    click(130, 22)  # "Live editor": a link into the frame
    check("the editor view is loaded", expect("NAV").strip() == "NAV main editor.html")
    check("the preview shows the markdown of the textarea", "Live preview" in expect("PREVIEW"))

    click(250, 400)  # focus the textarea
    key("ctrl+End")
    tool("type", "--delay", "40", "ZZ9")
    got = ""
    try:
        while "ZZ9" not in got:
            got = expect("PREVIEW", timeout=3)
    except AssertionError:
        pass
    check("typing into the textarea updates the preview", "ZZ9" in got)

    click(108, 62)  # tick "safe"
    got = ""
    try:
        while "<span" not in got:
            got = expect("PREVIEW", timeout=3)
    except AssertionError:
        pass
    check("safe mode shows raw HTML as text", "<span" in got)

    click(963, 23)  # theme button
    check("the theme button switches the theme", expect("THEME") == "THEME dark")

    click(857, 23)  # markdown dialog
    dialog = window("Markdown dialog")
    check("the markdown dialog opens", bool(dialog))
    time.sleep(0.5)
    focus(dialog)
    key("Escape")
    time.sleep(0.8)
    check("Escape closes the dialog", not tool("search", "--name", "^Markdown dialog$"))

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
