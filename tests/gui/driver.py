"""Drives gui_app.py in a real window with simulated mouse and keyboard.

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


QUIT_MODE = sys.argv[1:] == ["quit"]
app = subprocess.Popen(
    [sys.executable, str(Path(__file__).with_name("gui_app.py")), *(["quit"] if QUIT_MODE else [])],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
)
threading.Thread(target=reader, args=(app.stdout,), daemon=True).start()

try:
    main = window("main")
    time.sleep(2.0)  # first render
    focus(main)

    if QUIT_MODE:
        # A window opened from a handler while running; quit() from it ends everything
        click(650, 60)
        expect("OPENED second")
        second = window("second")
        time.sleep(1.5)
        focus(second)
        click(40, 40)
        check("a window opened while running receives events", expect("QUIT") == "QUIT")
        check("quit() closes every window and run() returns", expect("CLOSED") == "CLOSED" and expect("RUN RETURNED") == "RUN RETURNED")
        app.wait(timeout=10)
        check("the process exited after quit()", app.returncode == 0)
    else:
        # Clicks, coordinates, modifier keys
        click(510, 60)
        line = expect("ON b1")
        check("click reaches the @on(id) handler", line.startswith("ON b1 False False 5"))
        click(510, 60, hold="ctrl")
        check("ctrl_key is set while Ctrl is held", expect("ON b1").startswith("ON b1 True False"))

        # @on(selector=...): matches existing and later-added elements, current_target is the match
        click(510, 292)
        check("selector handler, existing element", expect("ITEM").startswith("ITEM i1 i1"))
        click(510, 322)
        check("selector handler, element added later", expect("ITEM").startswith("ITEM i2 i2"))

        # async handler
        click(510, 130)
        expect("ASYNC start")
        check("async handler finished and changed the DOM", expect("ASYNC end").endswith("async done"))

        # keyboard + Element.value
        click(510, 245)
        tool("type", "--delay", "80", "ab")
        check("key events", expect("KEY a").startswith("KEY a False"))
        expect("KEY b")
        check("input events carry the value", expect("INPUT ab") == "INPUT ab ab")

        tool("key", "Escape")
        check("Escape reaches key handlers", expect("KEY Escape").startswith("KEY Escape"))

        # double click, focus/blur, change, scroll
        click(60, 40)
        expect_nothing("DBLCLICK", 0.3)
        tool("click", "--repeat", "2", "--delay", "60", "1")
        check("DOUBLE_CLICK fires on a double click", expect("DBLCLICK") == "DBLCLICK")
        click(60, 94)
        check("FOCUS fires when an input gets focus", expect("F1") == "F1 FOCUS")
        click(60, 134)
        check("BLUR fires when focus moves away", expect("F1") == "F1 BLUR")
        check("FOCUS on the other input", expect("F2") == "F2 FOCUS")
        click(60, 174)
        tool("type", "--delay", "80", "hi")
        click(60, 94)  # leaving the field commits the value
        check("CHANGE fires for a text input on commit", expect("CHANGE txt") == "CHANGE txt hi")
        click(24, 210)
        check("CHANGE fires for a checkbox", expect("CHANGE chk") == "CHANGE chk")
        tool("mousemove", "100", "290")
        time.sleep(0.2)
        tool("click", "5")
        check("WHEEL has delta_y > 0 (down) in pixels, delta_x 0", expect("WHEEL") == "WHEEL 0.0 20.0 True False")
        check("SCROLL fires when the wheel scrolls a container", expect("SCROLL") == "SCROLL")
        tool("click", "4")
        check("WHEEL has delta_y < 0 when turned up", expect("WHEEL") == "WHEEL 0.0 -20.0 True False")
        expect("SCROLL")

        # forms
        click(510, 414)
        tool("type", "--delay", "80", "Ada")
        click(510, 538)
        check(
            "SUBMIT form_data (str, unchecked box = False, number = float)",
            expect("SUBMIT") == 'SUBMIT {"age": 3.0, "agree": false, "who": "Ada"}',
        )
        click(506, 446)
        click(510, 538)
        check("a checked box is True", '"agree": true' in expect("SUBMIT"))

        # Dialog: modal parent, Enter, Escape, closing the window
        click(510, 190)
        dialog = window("dlg")
        time.sleep(1.0)
        measured = expect("DLGH").split()[1]
        geometry = tool("getwindowgeometry", dialog)
        check("the dialog window is as big as its measured content",
              measured in geometry.replace(" ", ""))
        click(510, 60)
        expect_nothing("ON b1")
        check("the parent ignores clicks while a dialog is open", True)
        focus(dialog)
        tool("key", "Return")
        check("Enter presses the default button (Yes -> True)", expect("DIALOG") == "DIALOG True")
        focus(main)
        click(510, 60)
        check("the parent works again afterwards", expect("ON b1").startswith("ON b1"))

        click(510, 190)
        dialog = window("dlg")
        time.sleep(1.0)
        focus(dialog)
        tool("key", "Escape")
        check("Escape answers None", expect("DIALOG") == "DIALOG None")

        click(510, 190)
        dialog = window("dlg")
        time.sleep(1.0)
        close_window(dialog)  # the window manager's close button
        check("closing the dialog window answers None", expect("DIALOG") == "DIALOG None")

        # hide() / show() / title setter
        click(650, 120)
        expect("HIDDEN False")
        expect("SHOWN again")
        time.sleep(1.5)
        check("a hidden window comes back with the new title", bool(tool("search", "--name", "^renamed$")))
        check("the old title is gone", not tool("search", "--name", "^main$"))
        main = window("renamed")
        focus(main)
        click(510, 292)
        check("the shown-again window works, with content changed while hidden", expect("ITEM").startswith("ITEM i1"))
        click(650, 180)
        time.sleep(0.8)
        check("the title changes while the window is on screen", bool(tool("search", "--name", "^live title$")))
        main = window("live title")

        # A window opened from a handler while running; closing it leaves the first one alone
        click(650, 60)
        expect("OPENED second")
        second = window("second")
        time.sleep(1.5)
        focus(second)
        click(40, 40)
        check("a window opened while running receives events", expect("SECOND CLOSE") == "SECOND CLOSE")
        time.sleep(0.8)
        check("close() removes only that window", not tool("search", "--name", "^second$") and app.poll() is None)
        focus(main)

        # CLOSE_REQUESTED can keep the window open
        close_window(main)
        check("close requested: listener ran", expect("CLOSE_REQUESTED") == "CLOSE_REQUESTED 1")
        time.sleep(0.5)
        check("the window stayed open after prevent_default()", app.poll() is None)
        close_window(main)
        expect("CLOSE_REQUESTED 2")
        check("closed hook ran", expect("CLOSED") == "CLOSED")
        check("htmldesk.run() returned", expect("RUN RETURNED") == "RUN RETURNED")
        app.wait(timeout=10)
        check("the process exited cleanly", app.returncode == 0)
finally:
    if app.poll() is None:
        app.kill()
    print("--- app output ---")
    print("\n".join(seen[-40:]))

failed = [name for name, ok in checks if not ok]
print(f"\n{len(checks) - len(failed)} of {len(checks)} checks passed")
sys.exit(1 if failed else 0)
