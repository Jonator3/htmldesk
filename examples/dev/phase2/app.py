"""Phase 2 demo: @on handlers (id and selector), async handlers, forms, dialogs, several windows.

    python examples/dev/phase2/app.py [--renderer auto|vulkan|cpu]
"""

import argparse
import asyncio
from pathlib import Path

import htmldesk
from htmldesk import Dialog, EventType, Window, on

parser = argparse.ArgumentParser()
parser.add_argument("--renderer", default="auto", choices=["auto", "vulkan", "cpu"])
args = parser.parse_args()


class Main(Window):
    def __init__(self):
        super().__init__(
            Path(__file__).parent / "views",
            "main.html",
            data={"title": "Phase 2: events, forms, dialogs, async", "todos": ["buy milk", "write plan", "ship Phase 2"]},
            title="htmldesk phase 2",
            width=640,
            height=720,
        )
        self.opened = 0
        self.add_event_listener(EventType.CLOSE_REQUESTED, self.confirm_close)
        self.add_event_listener(EventType.THEME_CHANGED, self.theme_changed)

    # Theme button: cycles light -> dark -> system. The page restyles live.
    @on(EventType.CLICK, "theme")
    def cycle_theme(self, e):
        order = ["light", "dark", "system"]
        htmldesk.set_theme(order[(order.index(htmldesk.get_theme()) + 1) % 3])

    def theme_changed(self, e):
        self["theme"].inner_text = f"Theme: {htmldesk.get_theme()} ({e.theme})"

    # More events
    @on(EventType.DOUBLE_CLICK, "dbl")
    def dbl(self, e):
        self.log("double click")

    @on([EventType.FOCUS, EventType.BLUR], "f1")
    def focus_blur(self, e):
        self.log(f"f1 {e.type.name.lower()}")

    @on(EventType.CHANGE, "chg")
    def changed(self, e):
        self.log(f"change: {self['chg'].value!r}")

    @on(EventType.SCROLL, "scroller")
    def scrolled(self, e):
        self.log("scrolled")

    def log(self, text):
        self["log"].inner_text = text

    # An async handler: the window stays responsive while it waits.
    @on(EventType.CLICK, "slow")
    async def slow(self, e):
        for step in range(1, 4):
            self.log(f"working... {step}/3")
            await asyncio.sleep(0.7)
        self.log("done")

    # `await dialog.show()` gives the value of the pressed button.
    @on(EventType.CLICK, "ask")
    async def ask(self, e):
        answer = await Dialog("Do you like it so far?", {"Yes": "yes", "Not yet": "no", "Cancel": None}, parent=self).show()
        self.log(f"dialog answered: {answer!r}")

    @on(EventType.CLICK, "open")
    def open_window(self, e):
        self.opened += 1
        extra = Window(
            html=f"<body style='font-family:sans-serif;margin:20px'><p>Window {self.opened}</p><button id='b'>close me</button></body>",
            title=f"extra {self.opened}",
            width=260,
            height=140,
        )
        extra["b"].add_event_listener(EventType.CLICK, lambda ev: extra.close())

    # Forms: SUBMIT never navigates; e.form_data has typed values.
    @on(EventType.SUBMIT, "form")
    def submit(self, e):
        self.log(f"form: {e.form_data}")

    # One handler for every present and future `.todo`, found through the clicked element.
    @on(EventType.CLICK, selector=".todo")
    def todo(self, e):
        e.current_target.class_name = "todo" if e.current_target.class_name == "todo done" else "todo done"
        self.log(f"toggled todo {e.current_target.get_attribute('data-id')} (ctrl={e.ctrl_key}, shift={e.shift_key})")

    # The close button can be vetoed.
    async def _confirm(self):
        if await Dialog("Quit the demo?", parent=self).show():
            htmldesk.quit()

    def confirm_close(self, e):
        e.prevent_default()
        htmldesk.create_task(self._confirm())


htmldesk.set_app_id("htmldesk.phase2demo")
htmldesk.settings.define("remember", default=False)
main = Main()
main["remember"].bind_setting("remember")  # the checkbox and the saved setting follow each other
htmldesk.run(renderer=args.renderer)
