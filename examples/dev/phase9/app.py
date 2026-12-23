"""Phase 9: desktop notifications with buttons answered in Python, updates and a fallback.

    python examples/dev/phase9/app.py
"""

import asyncio
from pathlib import Path

import htmldesk
from htmldesk import EventType, Notification, Urgency, Window, on

VIEWS = Path(__file__).parent / "views"


class Main(Window):
    def __init__(self):
        server = htmldesk.notification_server()
        super().__init__(VIEWS, "index.html", title="Notifications", width=520, height=460,
                         data={"server": "none" if server is None else f"{server.name} {server.version}"})
        self.copy = None

    def log(self, text):
        item = self.view.create_element("li")
        item.inner_text = text
        self["log"].append_child(item)

    @on(EventType.CLICK, "simple")
    def simple(self, e):
        htmldesk.notify("Export finished", "notes.pdf was saved.", icon="success")
        self.log("notified")

    @on(EventType.CLICK, "ask")
    async def ask(self, e):
        note = Notification(
            "New message from Ada",
            "Are we still on for tomorrow?",
            icon="mail",
            actions={"Reply": "reply", "Mark read": "read"},
            default="open",
        )
        choice = await note.show()      # the window stays usable meanwhile
        self.log(f"answer: {choice}")

    @on(EventType.CLICK, "progress")
    def progress(self, e):
        if self.copy is not None and self.copy.shown:
            return
        self.copy = Notification("Copying files", "0%", icon="copy", timeout=0, sound=False)
        self.copy.on_close(lambda reason: self.log(f"copy closed: {reason}"))
        self.copy.show(callback=lambda value: None)
        htmldesk.create_task(self.count())

    async def count(self):
        note = self.copy
        for percent in range(20, 101, 20):
            await asyncio.sleep(0.6)
            if not note.shown:          # the user closed it
                return
            note.update(body=f"{percent}%")
        note.update(title="Files copied")
        self.log("copy done")

    @on(EventType.CLICK, "critical")
    def critical(self, e):
        note = Notification("Disk almost full", "Less than 1 GB left.", icon="warning",
                            urgency=Urgency.CRITICAL, sound=htmldesk.SystemSound.WARNING)
        note.show(callback=lambda value: self.log("warning closed"))

    @on(EventType.CLICK, "close")
    def close_all(self, e):
        if self.copy is not None:
            self.copy.close()
        self.log("closed")


def main():
    Main()
    htmldesk.run()


if __name__ == "__main__":
    main()
