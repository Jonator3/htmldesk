"""The first program from docs/first-program.md.

    python examples/first_app/app.py
"""

from pathlib import Path

import htmldesk
from htmldesk import Dialog, EventType, Window, on

HERE = Path(__file__).parent


class Tasks(Window):
    def __init__(self):
        super().__init__(HERE / "views", "index.html", title="Tasks",
                         data={"title": "My tasks", "tasks": ["Try htmldesk"]})

    def update_status(self):
        count = len(self.query_selector_all("#tasks li"))
        self["status"].inner_text = f"{count} tasks"

    @on(EventType.SUBMIT, "add-form")
    def add(self, e):
        text = e.form_data["text"].strip()
        if text:
            item = self.create_element("li")
            item.inner_text = text
            self["tasks"].append_child(item)
            self["text"].value = ""
            self.update_status()

    @on(EventType.CLICK, selector="#tasks li")
    def toggle(self, e):
        e.current_target.class_list.toggle("done")

    @on(EventType.CLICK, "quit")
    async def quit(self, e):
        if await Dialog("Quit?", parent=self).show():
            htmldesk.quit()


if __name__ == "__main__":
    Tasks()
    htmldesk.run()
