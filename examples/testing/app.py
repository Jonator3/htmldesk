"""A small todo list, the example of docs/testing.md."""

import asyncio

import htmldesk
from htmldesk import Dialog, EventType, Window, on

PAGE = """<!DOCTYPE html>
<html><body>
  <form id="new"><input id="text" name="text" type="text"> <button id="add">Add</button></form>
  <ul id="items"></ul>
  <button id="clear">""" + htmldesk.icon("delete", 16) + """ Clear all</button>
  <p id="status">0 items</p>
</body></html>"""


class Todo(Window):
    def __init__(self):
        super().__init__(html=PAGE, title="Todo")

    def _count(self):
        self["status"].inner_text = f"{len(self.query_selector_all('#items li'))} items"

    @on(EventType.SUBMIT, "new")
    def add(self, event):
        text = event.form_data["text"].strip()
        if not text:
            return
        item = self.create_element("li")
        item.inner_text = text
        self["items"].append_child(item)
        self["text"].value = ""
        self._count()

    @on(EventType.CLICK, "clear")
    async def clear(self, event):
        if await Dialog("Remove every item?", parent=self, icon="warning").show():
            self["items"].inner_html = ""
            self._count()
            self["status"].inner_text += " (cleared)"
            await asyncio.sleep(2)
            self._count()


if __name__ == "__main__":
    Todo()
    htmldesk.run()
