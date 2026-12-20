"""Phase 4 demo: frames (<iframe>), links with target, navigate(), history and controllers.

    python examples/dev/phase4/app.py
"""

from pathlib import Path

import htmldesk
from htmldesk import EventType, Frame, Window, on

HERE = Path(__file__).parent

NOTES = [
    {"id": 1, "title": "Shopping", "text": "Bread, oat milk, coffee."},
    {"id": 2, "title": "Ideas", "text": "A tray icon. A markdown view. Animations from Python."},
    {"id": 3, "title": "Reminder", "text": "Rebuild with maturin after pulling."},
]


class Notes(Frame):
    """Controller of notes.html: a button per note opens note.html in this same frame."""

    @on(EventType.CLICK, selector="[data-note]")
    def open_note(self, e):
        note_id = int(e.current_target.get_attribute("data-note"))
        note = next(n for n in NOTES if n["id"] == note_id)
        self.navigate("note.html", {"note": note})


class Counter(Frame):
    """Controller of counter.html. A new one is made every time the view is loaded."""

    def setup(self):
        self.clicks = 0

    @on(EventType.CLICK, "inc")
    def inc(self, e):
        self.clicks += 1
        self["n"].inner_text = str(self.clicks)


class About(Frame):
    def setup(self):
        credits = self.views["credits"]  # the frame nested in this one
        print("about: nested frame shows", credits.view_name)


class Demo(Window):
    # by view file name, or by frame name
    controllers = {"notes.html": Notes, "counter.html": Counter, "about.html": About}

    def __init__(self):
        super().__init__(HERE / "views", "index.html", title="htmldesk frames", width=900, height=560,
                         data={"notes": NOTES})
        self.add_event_listener(EventType.NAVIGATED, self.navigated)
        self.update_toolbar()

    @on(EventType.CLICK, "back")
    def back_clicked(self, e):
        self.back("content")

    @on(EventType.CLICK, "forward")
    def forward_clicked(self, e):
        self.forward("content")

    def navigated(self, e):
        if e.target == "content":
            self.update_toolbar()

    def update_toolbar(self):
        self["back"].disabled = not self.can_go_back("content")
        self["forward"].disabled = not self.can_go_forward("content")
        self["crumb"].inner_text = self.views["content"].view_name
        self.title = f"htmldesk frames: {self.views['content'].view_name}"


if __name__ == "__main__":
    htmldesk.set_dev(True)
    Demo()
    htmldesk.run()
