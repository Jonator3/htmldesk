"""Drives phase3_app.py in a real window: Phase 3 (tree, style, focus, sound) end to end.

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
    [sys.executable, str(Path(__file__).with_name("phase3_app.py"))],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    env={**os.environ, "HTMLDESK_AUDIO": "null", "HTMLDESK_SOUND_EVENTS": "0"},
)
threading.Thread(target=reader, args=(app.stdout,), daemon=True).start()

try:
    main = window("main3")
    time.sleep(2.0)  # first render
    focus(main)

    # focus(), blur(), active_element and the focus events
    click(80, 40)
    check("focus() gives the field the keyboard focus", expect("ACTIVE") == "ACTIVE in1")
    check("a FOCUS event reached the listener", expect("FOCUS") == "FOCUS in1")
    tool("type", "hi")
    check("typing goes into the focused field", expect("INPUT hi") == "INPUT hi")
    click(80, 90)
    check("focus() moves the focus back to the field", expect("ACTIVE") == "ACTIVE in1")
    check("blur() clears the focus", expect("ACTIVE") == "ACTIVE none")
    check("a BLUR event reached the listener", expect("BLUR") == "BLUR in1")

    # disabled
    click(80, 150)
    check("an enabled button is clicked", expect("TARGET") == "TARGET")
    click(210, 150)
    check("disabled = True", expect("DISABLED") == "DISABLED True")
    click(80, 150)
    expect_nothing("TARGET")
    check("a disabled button ignores clicks", True)
    click(210, 150)
    expect("DISABLED False")
    click(80, 150)
    check("enabled again: clicks work", expect("TARGET") == "TARGET")

    # create_element + append_child + Style (calc) + hit testing at the laid-out size
    click(360, 220)
    check("a new element gets the calc() width (5% of 200px + 5px = 15px)", expect("KIDWIDTH") == "KIDWIDTH 15")
    click(28, 220)
    check("a created element receives clicks (delegation)", expect("KID") == "KID")
    click(50, 220)
    expect_nothing("KID")
    check("outside its 15px width the click misses it", True)
    click(360, 270)
    check("restyle: 50% - 10px = 90px", expect("KIDWIDTH") == "KIDWIDTH 90")
    click(100, 220)
    check("the new width is really laid out: a click at x=100 hits", expect("KID") == "KID")

    # class_list
    click(470, 310)
    check("class_list add/toggle/replace", expect("CLASSES") == "CLASSES c")

    # a handler that changes a lot is fast
    click(340, 310)
    elapsed = float(expect("MANY").split()[1])
    check(f"3000 DOM changes in one handler took {elapsed:.2f}s (under 1.5s)", elapsed < 1.5)

    # sound: await Sound.finished does not block the window
    click(80, 310)
    done = expect("SOUND").split()
    check("await sound.finished waited for the sound to play (about its length)",
          abs(float(done[1]) - float(done[2])) < 0.35 and float(done[1]) >= float(done[2]) - 0.05)

    # a dialog with a system sound still works (no event sounds on this machine)
    click(210, 310)
    dialog = window("dlg3")
    time.sleep(1.0)
    focus(dialog)
    tool("key", "Return")
    check("a Dialog with sound= opens and answers", expect("DIALOG3") == "DIALOG3 True")

    focus(main)
    close_window(main)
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
