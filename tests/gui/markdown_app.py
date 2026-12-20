"""The app that tests/gui/markdown_driver.py drives: examples/markdown with a short task list."""

import importlib.util
import os
from pathlib import Path

os.environ.setdefault("HTMLDESK_AUDIO", "null")

import htmldesk
from htmldesk import EventType

path = Path(__file__).resolve().parents[2] / "examples" / "markdown" / "app.py"
spec = importlib.util.spec_from_file_location("markdown_example", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

module.App.own_file_dialog = True
window = module.App()
editor = window.views["main"]
editor["src"].value = "- [ ] one\n- [x] two\n- [ ] three\n\n[web link](https://example.com/page)\n\n![pic](http://127.0.0.1:9/none.png)\n\n[next document](second.md)\n"
editor.refresh()
window.add_event_listener(EventType.MARKDOWN_CHANGED,
                          lambda e: print("TASK", e.index, e.checked, repr(editor["src"].value), repr(e.markdown), flush=True))
window.add_event_listener(EventType.NAVIGATED, lambda e: print("NAV", e.view, flush=True))
window.add_event_listener(EventType.SETTING_CHANGED, lambda e: print("SETTING", e.key, e.value, flush=True))
window.add_event_listener(EventType.LINK_CLICKED, lambda e: print("LINK", e.href, e.view, flush=True))
_load = window._load
window._load = lambda path, text: (_load(path, text), print("LOADED", window.doc_name, flush=True))
window.open_external = lambda url: print("OPEN", url, flush=True)


async def watch_image():
    import asyncio

    while True:
        await asyncio.sleep(0.3)
        try:
            text = editor["preview"].query_selector(".htmldesk-ext-text")
            if text is not None and "Could not load" in text.inner_text:
                print("IMAGE failed", flush=True)
                return
        except Exception:
            pass


htmldesk.create_task(watch_image())
print("READY", flush=True)
htmldesk.run()
print("RUN RETURNED", flush=True)
