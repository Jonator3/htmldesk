"""Headless-window test of the markdown editor's file sync (examples/markdown/app.py FILE).

Runs the example in this process under a virtual display: types into the editor, then checks the file;
changes the file, then checks the editor. Prints PASS/FAIL lines.
"""

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("HTMLDESK_AUDIO", "null")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples" / "markdown"))

import app as example
import htmldesk

folder = Path(tempfile.mkdtemp())
path = folder / "notes.md"
path.write_text("# first\n", encoding="utf-8")
window = example.App(path)
results = []


def check(name, ok):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name, flush=True)


def on_gui(fn):
    """Run fn on the GUI thread and wait for its result."""
    box, done = [], threading.Event()

    def run():
        try:
            box.append(fn())
        finally:
            done.set()

    htmldesk.call_soon_threadsafe(run)
    done.wait(5)
    return box[0] if box else None


def wait_for(fn, timeout=4):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.1)
    return False


def script():
    time.sleep(1.5)
    editor = lambda: window.views["main"]
    check("the file is loaded into the editor", on_gui(lambda: editor()["src"].value) == "# first\n")

    def type_text():
        editor()["src"].value = "# first\nedited in the editor\n"
        editor().refresh()          # what an INPUT event does

    on_gui(type_text)
    check("an edit in the editor is saved to the file", wait_for(lambda: path.read_text() == "# first\nedited in the editor\n"))

    path.write_text("# changed on disk\n- [ ] task\n", encoding="utf-8")
    check("a change on disk loads into the editor", wait_for(lambda: on_gui(lambda: editor()["src"].value) == "# changed on disk\n- [ ] task\n"))
    check("... and into the preview", "changed on disk" in (on_gui(lambda: editor()["preview"].inner_text) or ""))
    time.sleep(1.0)
    check("the loaded text was not written back as a new save", path.read_text() == "# changed on disk\n- [ ] task\n")

    def edit_and_close():
        editor()["src"].value = "last words\n"
        editor().refresh()
        window.close()                       # before the 0.4 s save delay is over

    on_gui(edit_and_close)
    check("closing the window saves an edit that was still waiting", wait_for(lambda: path.read_text() == "last words\n", 2))
    print(f"\n{sum(results)} of {len(results)} checks passed", flush=True)
    os._exit(0 if all(results) else 1)


threading.Thread(target=script, daemon=True).start()
htmldesk.run()
