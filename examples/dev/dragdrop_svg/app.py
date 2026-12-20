"""Check SVG images and drag-and-drop.

    python examples/dev/dragdrop_svg/app.py [--renderer auto|vulkan|cpu]

Part 1: five SVG pictures must be visible (and one remote image must not load).
Part 2: drag files (or selected text) from your file manager onto the dashed box.
The box highlights while you drag over it, and the list shows each file's name and size.
"""

import argparse
from pathlib import Path

import htmldesk
from htmldesk import EventType, Window

parser = argparse.ArgumentParser()
parser.add_argument("--renderer", default="auto", choices=["auto", "vulkan", "cpu"])
args = parser.parse_args()

htmldesk.set_dev(True)  # prints a warning for the blocked remote image


class Main(Window):
    def __init__(self):
        super().__init__(Path(__file__).parent / "views", "main.html", title="SVG + drag and drop", width=860, height=760)
        zone = self["zone"]
        zone.add_event_listener(EventType.DRAG_ENTER, self.enter)
        zone.add_event_listener(EventType.DRAG_OVER, self.over)
        zone.add_event_listener(EventType.DRAG_LEAVE, self.leave)
        zone.add_event_listener(EventType.DROP, self.drop)  # a DROP listener is all a drop zone needs
        self.overs = 0

    def status(self, text):
        self["status"].inner_text = text

    def enter(self, e):
        self["zone"].class_name = "over"
        self["zone"].inner_text = "Release to drop"
        self.status(f"drag entered; carries {e.data_types}")

    def over(self, e):
        self.overs += 1
        if self.overs % 20 == 1:  # the event fires continuously while the pointer moves
            self.status(f"dragging over the box at {e.client_x:.0f},{e.client_y:.0f} (event #{self.overs})")

    def leave(self, e):
        self["zone"].class_name = ""
        self["zone"].inner_text = "Drop here"
        self.status("drag left the box")

    def drop(self, e):
        self["zone"].class_name = ""
        self["zone"].inner_text = "Drop here"
        rows = []
        for path in e.files:
            try:
                size = f"{path.stat().st_size:,} bytes" if path.is_file() else "folder"
            except OSError as error:
                size = str(error)
            rows.append(f"<div>{_esc(path.name)} <small>({size}) {_esc(str(path.parent))}</small></div>")
        self["files"].inner_html = "".join(rows)
        if e.text:
            self.status(f"dropped text: {e.text[:200]!r}")
        else:
            self.status(f"dropped {len(e.files)} file(s); modifiers: ctrl={e.ctrl_key} shift={e.shift_key}")


def _esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


Main()
htmldesk.run(renderer=args.renderer)
