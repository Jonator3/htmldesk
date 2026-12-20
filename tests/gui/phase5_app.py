"""The app that tests/gui/phase5_driver.py drives: examples/dev/phase5 in a real window, with its events printed."""

import importlib.util
import os
from pathlib import Path

os.environ.setdefault("HTMLDESK_AUDIO", "null")

import htmldesk
from htmldesk import EventType

path = Path(__file__).resolve().parents[2] / "examples" / "dev" / "phase5" / "app.py"
spec = importlib.util.spec_from_file_location("phase5_example", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

window = module.Demo()
window.title = "md5win"


def preview():
    frame = window.views["main"]
    return (frame["preview"].inner_text if "preview" in frame else "").replace("\n", " | ")


def navigated(e):
    print("NAV", e.target, e.view, flush=True)
    if e.view == "editor.html":
        print("PREVIEW", preview(), flush=True)


def typed(e):
    print("PREVIEW", preview(), flush=True)


def theme(e):
    print("THEME", e.theme, flush=True)


window.add_event_listener(EventType.NAVIGATED, navigated)
window.add_event_listener([EventType.INPUT, EventType.CHANGE], typed)
window.add_event_listener(EventType.THEME_CHANGED, theme)
about = window.views["main"]["intro"]
print("ABOUT", about.query_selector("h2").inner_text, "|", len(about.query_selector_all("table")), "table",
      len(about.query_selector_all("pre")), "pre", flush=True)
htmldesk.run()
print("RUN RETURNED", flush=True)
