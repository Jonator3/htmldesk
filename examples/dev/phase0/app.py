"""Phase 0 test program: the Phase 0 checks, in one window.

    python examples/dev/phase0/app.py [--renderer auto|vulkan|cpu]
"""

import argparse
import time
from pathlib import Path

import htmldesk
from htmldesk import EventType, Window

parser = argparse.ArgumentParser()
parser.add_argument("--renderer", default="auto", choices=["auto", "vulkan", "cpu"])
args = parser.parse_args()

window = Window(Path(__file__).parent / "views", "main.html", title="htmldesk phase 0")
view = window.view

# --- 1. click -> Python -> change text -----------------------------------------------------
clicks = 0


def on_click(e):
    global clicks
    clicks += 1
    view["status"].inner_text = (
        f"Clicked {clicks}x ({e.type.name} at {e.client_x:.0f},{e.client_y:.0f}) "
        f"on <{e.target.tag_name.lower()} id={e.target.id}>"
    )


view["btn"].add_event_listener(EventType.CLICK, on_click)


# --- 2. theme switch: attribute change -> CSS variables restyle ----------------------------
def on_theme(e):
    root = view.query_selector("html")
    root.set_attribute("data-theme", "dark" if root.get_attribute("data-theme") == "light" else "light")


view["btn-theme"].add_event_listener(EventType.CLICK, on_theme)


# --- 3. text input events -> value ---------------------------------------------------------
def on_input(e):
    view["hello"].inner_text = f"Hello, {e.value or 'nobody'}"


view["name"].add_event_listener(EventType.INPUT, on_input)


# --- 4. one handler for several event types ------------------------------------------------
def on_hover(e):
    box = view["hover-box"]
    if e.type is EventType.MOUSE_ENTER:
        box.class_name = "hot"
        box.inner_text = "entered"
    else:
        box.class_name = ""
        box.inner_text = "left"


view["hover-box"].add_event_listener([EventType.MOUSE_ENTER, EventType.MOUSE_LEAVE], on_hover)


# --- 5. inner_html with many elements (rough performance feel) -----------------------------
def on_list(e):
    t0 = time.perf_counter()
    view["list"].inner_html = "".join(f"<div>row {i}: some text</div>" for i in range(2000))
    t1 = time.perf_counter()
    view["timing"].inner_text = f"inner_html set in {(t1 - t0) * 1000:.0f} ms (layout/paint not included)"


view["btn-list"].add_event_listener(EventType.CLICK, on_list)

# --- 6. whole-view listener: key presses bubble up to the root ------------------------------
view.add_event_listener(EventType.KEY_DOWN, lambda e: print("key:", e.key, e.code))

print("elements by id:", view["btn"], view.get("nope"), "btn" in view)
htmldesk.run(renderer=args.renderer)
