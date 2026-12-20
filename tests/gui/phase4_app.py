"""The app that tests/gui/phase4_driver.py drives: Phase 4 (frames, links, navigation) in a real window."""

import os
from pathlib import Path

os.environ.setdefault("HTMLDESK_AUDIO", "null")

import htmldesk
from htmldesk import EventType, Frame, Window, on


def out(*parts):
    print(*parts, flush=True)


class Home(Frame):
    def setup(self):
        out("SETUP", self.name, self.view_name)

    def teardown(self):
        out("TEARDOWN", self.name, self.view_name)

    @on(EventType.CLICK, "hb")
    def home_button(self, e):
        out("FRAME home hb")

    @on(EventType.CLICK, "hn")
    def leave(self, e):
        # the clicked button is removed by this very call: must not crash the window
        self.navigate("settings.html")

    @on(EventType.CLICK, selector="button")
    def any_button(self, e):
        out("FRAME-ANY", e.current_target.id)


class Side(Frame):
    def setup(self):
        out("SETUP", self.name, self.view_name)


class App(Window):
    controllers = {"home.html": Home, "side": Side}

    @on(EventType.CLICK, "page-btn")
    def page_button(self, e):
        out("PAGE page-btn")

    @on(EventType.CLICK, selector="button")
    def any_button(self, e):
        out("PAGE-ANY", e.current_target.id)

    @on(EventType.CLICK, "nav-btn")
    def nav(self, e):
        self.navigate("settings.html", target="side")

    @on(EventType.CLICK, "back-btn")
    def back_button(self, e):
        out("BACK", self.back("main"))

    @on(EventType.CLICK, "fwd-btn")
    def fwd_button(self, e):
        out("FORWARD", self.forward("main"))

    @on(EventType.CLICK, "src-btn")
    def src(self, e):
        self.views["main"].element.set_attribute("src", "settings.html")

    @on(EventType.CLICK, "ob", optional=True)
    def other_button(self, e):
        out("OTHER ob")


w = App(Path(__file__).with_name("phase4_views"), "main.html", title="main4", width=900, height=640)
w.add_event_listener(EventType.NAVIGATED, lambda e: out("NAV", e.target, e.view, e.kind))
htmldesk.set_dev(True)
htmldesk.run()
out("RUN RETURNED")
