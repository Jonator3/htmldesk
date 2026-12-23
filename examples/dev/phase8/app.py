"""Phase 8 demo: the system tray.

    python examples/dev/phase8/app.py

Closing the window leaves the app in the tray; "Quit" in the tray menu (or the button) ends it.
On GNOME the icon needs the AppIndicator extension; without a tray, closing the window quits.
"""

from pathlib import Path

import htmldesk
from htmldesk import EventType, Tray, Window, on

VIEWS = Path(__file__).parent / "views"
STATES = {"Online": "check", "Busy": "clock", "Away": "dark"}


class Main(Window):
    def __init__(self):
        super().__init__(VIEWS, "index.html", title="htmldesk tray demo", width=520, height=420,
                         data={"states": list(STATES)})
        self.volume = 50
        self.status = "Online"
        self.tray = tray = Tray("home", "Tray demo: Online", title="Tray demo")

        self.toggle = tray.menu.add("Hide window", icon="hide", on_click=lambda e: self.toggle_window())
        self.mute = tray.menu.add("Mute", checked=False, on_click=lambda e: self.log(f"mute: {e.checked}"))
        status = tray.menu.submenu("Status", icon="info")
        self.states = {name: status.add(name, checked=name == self.status, on_click=self.choose_status)
                       for name in STATES}
        tray.menu.separator()
        tray.menu.add("Quit", icon="close", on_click=lambda e: htmldesk.quit())

        tray.add_event_listener(EventType.CLICK, self.tray_clicked)
        tray.add_event_listener(EventType.DOUBLE_CLICK, lambda e: self.log("double click"))
        tray.add_event_listener(EventType.CONTEXT_MENU, lambda e: self.log("menu opened"))
        tray.add_event_listener(EventType.WHEEL, self.wheel)
        self.add_event_listener(EventType.CLOSE_REQUESTED, self.close_requested)
        tray.show()

    visible = True

    def log(self, text):
        item = self.create_element("li")
        item.inner_text = text
        self["log"].append_child(item)

    def toggle_window(self, show=None):
        show = not self.visible if show is None else show
        self.visible = show
        if show:
            self.show()
        else:
            self.hide()
        self.toggle.label = "Hide window" if show else "Show window"

    def tray_clicked(self, e):
        if e.button == 0:
            self.toggle_window()
        self.log(f"click (button {e.button})")

    def wheel(self, e):
        self.volume = max(0, min(100, self.volume - (5 if e.delta_y > 0 else -5)))
        self["volume"].inner_text = f"{self.volume}%"

    def choose_status(self, e):
        self.set_status(e.item.label)

    def set_status(self, name):
        self.status = name
        for state, item in self.states.items():  # the three entries act as a radio group
            item.checked = state == name
        self.tray.icon = STATES[name] if name != "Online" else "home"
        self.tray.tooltip = f"Tray demo: {name}"
        self["status"].inner_text = name
        self.log(f"status: {name}")

    @on(EventType.CLICK, selector="button[data-state]")
    def status_button(self, e):
        self.set_status(e.current_target.get_attribute("data-state"))

    @on(EventType.CLICK, "quit")
    def quit_button(self, e):
        htmldesk.quit()

    def close_requested(self, e):
        if self.tray.available:  # without a tray there would be no way back
            e.prevent_default()
            self.toggle_window(False)


if __name__ == "__main__":
    Main()
    htmldesk.run()
