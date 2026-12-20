"""The app that tests/gui/navigation_driver.py drives: examples/navigation in a real window, with NAVIGATED printed."""

import importlib.util
import os
from pathlib import Path

os.environ.setdefault("HTMLDESK_AUDIO", "null")

import htmldesk
from htmldesk import EventType

path = Path(__file__).resolve().parents[2] / "examples" / "navigation" / "app.py"
spec = importlib.util.spec_from_file_location("navigation_example", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def report(e):
    print("NAV", e.target, e.view, e.kind, (e.data or {}).get("name", ""), flush=True)


window = module.Browser()
window.add_event_listener(EventType.NAVIGATED, report)
window.title = "navwin"
htmldesk.run()
print("RUN RETURNED", flush=True)
