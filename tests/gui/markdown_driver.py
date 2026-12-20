"""Drives markdown_app.py (examples/markdown) in a real window: clicking task-list checkboxes in the preview.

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


DLG = "/tmp/htmldesk_dlg"
shutil.rmtree(DLG, ignore_errors=True)
os.makedirs(DLG)
Path(DLG, "a_dbl.md").write_text("# double clicked\n", encoding="utf-8")
Path(DLG, "b_typed.md").write_text("# typed\n", encoding="utf-8")

app = subprocess.Popen(
    [sys.executable, str(Path(__file__).with_name("markdown_app.py"))],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    env={**os.environ, "HTMLDESK_AUDIO": "null"},
    cwd=DLG,
)
threading.Thread(target=reader, args=(app.stdout,), daemon=True).start()

def key(*names):
    tool("key", *names)
    time.sleep(0.2)


try:
    expect("READY")
    main = window("Markdown editor")
    time.sleep(2.0)
    focus(main)
    check("an image from a trusted address (127.0.0.1) loads without a click", expect("IMAGE") == "IMAGE failed")
    click(629, 100)  # first checkbox in the preview
    line = expect("TASK")
    check("clicking an unchecked box fires MARKDOWN_CHANGED with index 0, checked", line.startswith("TASK 0 True"))
    check("the source text and the event agree", "'- [x] one\\n- [x] two\\n- [ ] three\\n" in line)
    click(629, 132)  # second checkbox (checked)
    line = expect("TASK")
    check("unchecking the second box changes the source", line.startswith("TASK 1 False") and "- [ ] two" in line)
    click(652, 203)  # the external web link in the preview
    dialog = window("Open external link")
    check("an external link asks first", bool(dialog))
    time.sleep(0.5)
    focus(dialog)
    key("Escape")
    time.sleep(0.8)
    check("Cancel (Escape) does not open it", not tool("search", "--name", "^Open external link$") and "OPEN" not in "".join(seen))
    click(652, 203)
    dialog = window("Open external link")
    time.sleep(0.5)
    focus(dialog)
    click(124, 163)  # the Open button (Cancel is the default)
    check("pressing Open opens the address", expect("OPEN") == "OPEN https://example.com/page")
    focus(main)
    click(1155, 25)  # Settings
    check("the Settings button opens the settings view", expect("NAV").strip() == "NAV settings.html")
    click(566, 443)  # the domain box
    tool("type", "Example.COM")
    key("Return")
    check("Enter in the box adds a trusted domain", expect("SETTING trusted_domains") == "SETTING trusted_domains ['example.com']")
    click(566, 488)
    tool("type", "not a domain")
    click(854, 489)  # Add (the list grew by one row)
    time.sleep(0.4)
    check("an invalid entry is rejected", not any(l.startswith("SETTING trusted_domains ['example.com', ") for l in seen))
    click(831, 444)  # Remove on the new row
    check("Remove drops the domain again", expect("SETTING trusted_domains") == "SETTING trusted_domains []")
    click(570, 94)  # Dark
    check("the Dark radio changes the theme setting", expect("SETTING") == "SETTING theme dark")
    click(339, 44)  # Back
    check("Back returns to the editor", expect("NAV").strip() == "NAV editor.html")
    click(629, 164)  # third checkbox, in the text kept across the visit
    line = expect("TASK")
    check("the editor text survived the visit to the settings", line.startswith("TASK 2 True") and "- [x] one\\n- [ ] two" in line)
    focus(main)
    click(673, 308)  # "next document": the preview has no_navigation
    check("the editor loads the linked markdown file", expect("LOADED") == "LOADED second.md")
    check("a link in a no_navigation element fires LINK_CLICKED", expect("LINK") == "LINK second.md second.md")
    time.sleep(0.5)
    key("alt+Left")
    check("Alt+Left goes back to the previous document", expect("LOADED") == "LOADED Markdown editor")
    focus(main)
    click(28, 25)  # the open button
    opener = window("Open file")
    check("the Open button opens the file dialog", bool(opener))
    time.sleep(0.6)
    focus(opener)
    tool("type", "b_typed.md")
    key("Return")
    check("opening a typed name loads the file", expect("LOADED") == "LOADED b_typed.md")
    time.sleep(0.5)
    focus(main)
    key("alt+Left")
    check("Alt+Left returns from the opened file", expect("LOADED") == "LOADED Markdown editor")
    focus(main)
    click(28, 25)
    opener = window("Open file")
    time.sleep(0.6)
    focus(opener)
    tool("mousemove", "330", "80")
    time.sleep(0.3)
    tool("click", "--repeat", "2", "--delay", "90", "1")
    check("double-clicking a file in the dialog opens it", expect("LOADED") == "LOADED a_dbl.md")
    time.sleep(0.5)
    focus(main)
    key("alt+Left")
    expect("LOADED")
    focus(main)
    click(79, 25)  # the save button
    picker = window("Save as")
    check("the Save as button opens a file name window (no kdialog or zenity here)", bool(picker))
    time.sleep(0.6)
    focus(picker)
    tool("key", "ctrl+a")
    tool("type", "a_dbl.md")        # exists: the overwrite dialog must come first
    key("Return")
    confirm = window("Confirm Save As")
    check("saving over an existing file asks first", bool(confirm))
    time.sleep(0.6)
    focus(confirm)
    key("Return")                    # the default answer: choose another name
    check("the default answer keeps the file", Path(DLG, "a_dbl.md").read_text(encoding="utf-8") == "# double clicked\n")
    time.sleep(0.8)
    picker = window("Save as")
    focus(picker)
    tool("key", "ctrl+a")
    tool("type", "htmldesk_saveas_test")
    key("Return")
    check("saving loads the new file into the editor", expect("LOADED") == "LOADED htmldesk_saveas_test.md")
    check("the text was written to it", open(DLG + "/htmldesk_saveas_test.md", encoding="utf-8").read().startswith("- [x] one"))
    shutil.rmtree(DLG, ignore_errors=True)
    focus(main)
    close_window(main)
    check("htmldesk.run() returned", expect("RUN RETURNED") == "RUN RETURNED")
finally:
    if app.poll() is None:
        app.kill()
    print("--- app output ---")
    print("\n".join(seen[-30:]))

failed = [name for name, ok in checks if not ok]
print(f"\n{len(checks) - len(failed)} of {len(checks)} checks passed")
sys.exit(1 if failed else 0)
