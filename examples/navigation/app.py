"""Links, <iframe> and navigation from Python.

    python examples/navigation/app.py

Left: a menu frame whose links use target="content", no target and "_top".
Buttons: window.navigate(), set src, back(), forward(). Bottom: a log of the NAVIGATED events.
Guide: docs/frames.md
"""

from itertools import cycle
from pathlib import Path

import htmldesk
from htmldesk import EventType, Frame, Window, on

HERE = Path(__file__).parent
NAMES = ["Ada", "Grace", "Linus", "Margaret"]


class Greeting(Frame):
    """Controller of greeting.html (chosen by view file below)."""

    @on(EventType.CLICK, "next")
    def next_person(self, e):
        # a frame can navigate itself; its data tells where it is
        count = self.data["count"] + 1
        self.navigate("greeting.html", {"name": NAMES[count % len(NAMES)], "count": count})


class Browser(Window):
    controllers = {"greeting.html": Greeting}

    def __init__(self):
        super().__init__(HERE / "views", "index.html", title="Navigation example", width=900, height=560)
        self.names = cycle(NAMES)
        self.add_event_listener(EventType.NAVIGATED, self.navigated)
        self.update_toolbar()

    # --- back / forward: each frame has its own history ---------------------------------------
    @on(EventType.CLICK, "back")
    def back_clicked(self, e):
        self.back("content")

    @on(EventType.CLICK, "forward")
    def forward_clicked(self, e):
        self.forward("content")

    # --- three ways to navigate from Python ---------------------------------------------------
    @on(EventType.CLICK, "go-data")
    def go_data(self, e):
        """navigate(view, data, target): the data fills the template's {{ ... }}."""
        self.navigate("greeting.html", {"name": next(self.names), "count": 1}, target="content")

    @on(EventType.CLICK, "go-src")
    def go_src(self, e):
        """Setting `src` on the frame element is the same as a link (nothing happens if it already shows that view)."""
        self.views["content"].element.set_attribute("src", "about.html")

    @on(EventType.CLICK, "go-top")
    def go_top(self, e):
        """target=None replaces the whole window (the frames are made again)."""
        self.navigate("fullpage.html")

    # fullpage.html has no such button inside the window's own page when the frames are shown
    @on(EventType.CLICK, "py-back", optional=True)
    def full_back(self, e):
        self.back()

    # --- reacting to navigation -----------------------------------------------------------------
    def navigated(self, e):
        where = "window" if e.target is None else f"frame {e.target!r}"
        line = self.create_element("div")
        line.inner_text = f"{e.kind:<8} {where}: {e.view}"
        log = self.get("log")
        if log is not None:  # the full page has no log
            log.append_child(line)
        if "content" in self.views:
            self.update_toolbar()

    def update_toolbar(self):
        if "back" in self:
            self["back"].disabled = not self.can_go_back("content")
            self["forward"].disabled = not self.can_go_forward("content")
            self["crumb"].inner_text = self.views["content"].view_name


if __name__ == "__main__":
    Browser()
    htmldesk.run()
