"""The app of tests/gui/driver.py (real window) and tests/test_ui_window.py (headless).
It reports one line per thing that happens."""

import asyncio
import json
import sys

import htmldesk
from htmldesk import Dialog, EventType, Window, on


def out(*parts):
    print(*parts, flush=True)


QUIT_MODE = sys.argv[1:] == ["quit"]

PAGE = """<!DOCTYPE html><html><head><style>
  body { margin: 0; font-family: sans-serif; }
  button, input { position: absolute; font-size: 16px; }
  #b1 { left: 500px; top: 50px;  width: 120px; height: 40px; }
  #b2 { left: 500px; top: 110px; width: 120px; height: 40px; }
  #b4 { left: 640px; top: 50px;  width: 120px; height: 40px; }
  #b5 { left: 640px; top: 110px; width: 120px; height: 40px; }
  #b6 { left: 640px; top: 170px; width: 120px; height: 40px; }
  #b3 { left: 500px; top: 170px; width: 120px; height: 40px; }
  #field { left: 500px; top: 230px; width: 200px; height: 30px; }
  #list { position: absolute; left: 500px; top: 280px; width: 300px; }
  .item { height: 30px; }
  #who   { left: 500px; top: 400px; width: 150px; height: 28px; }
  #agree { left: 500px; top: 440px; }
  #age   { left: 500px; top: 470px; width: 80px; height: 28px; }
  #send  { left: 500px; top: 520px; width: 80px; height: 36px; }
  #dbl   { left: 20px; top: 20px;  width: 150px; height: 40px; }
  #f1    { left: 20px; top: 80px;  width: 150px; height: 28px; }
  #f2    { left: 20px; top: 120px; width: 150px; height: 28px; }
  #txt   { left: 20px; top: 160px; width: 150px; height: 28px; }
  #chk   { left: 20px; top: 200px; }
  #scroller { position: absolute; left: 20px; top: 240px; width: 200px; height: 100px; overflow-y: scroll; }
  #scroller div { height: 40px; }
</style></head><body>
  <button id="b1">one</button>
  <button id="b2">two</button>
  <button id="b3">three</button>
  <button id="b4">four</button>
  <button id="b5">five</button>
  <button id="b6">six</button>
  <input id="field" type="text">
  <button id="dbl">double me</button>
  <input id="f1" type="text"><input id="f2" type="text">
  <input id="txt" type="text"><input id="chk" type="checkbox">
  <div id="scroller"><div>1</div><div>2</div><div>3</div><div>4</div><div>5</div><div>6</div><div>7</div><div>8</div><div>9</div><div>10</div></div>
  <div id="list"><div class="item" id="i1">a</div></div>
  <form id="f">
    <input id="who" name="who" type="text">
    <input id="agree" name="agree" type="checkbox">
    <input id="age" name="age" type="number" value="3">
    <button id="send" type="submit">send</button>
  </form>
</body></html>"""


class Main(Window):
    def __init__(self):
        super().__init__(html=PAGE, title="main", width=900, height=640)
        self.closes = 0
        self.add_event_listener(EventType.CLOSE_REQUESTED, self.close_requested)

    @on(EventType.CLICK, "b1")
    def b1(self, e):
        out("ON b1", e.ctrl_key, e.shift_key, int(e.client_x), int(e.client_y))
        if "i2" not in self:  # an element that is added later: selector handlers still match it
            self["list"].inner_html = self["list"].inner_html + '<div class="item" id="i2">b</div>'

    @on(EventType.CLICK, selector=".item")
    def item(self, e):
        out("ITEM", e.current_target.id, e.target.id)

    @on(EventType.CLICK, "b2")
    async def b2(self, e):
        out("ASYNC start")
        await asyncio.sleep(0.05)
        self["i1"].inner_text = "async done"
        out("ASYNC end", self["i1"].inner_text)

    @on(EventType.CLICK, "b3")
    async def b3(self, e):
        dialog = Dialog("Sure?", parent=self, title="dlg")
        out("DLGH", f"{dialog._measured_size[0]}x{dialog._measured_size[1]}")
        answer = await dialog.show()
        out("DIALOG", repr(answer))

    @on(EventType.CLICK, "b4")
    def b4(self, e):
        second = Window(
            html='<button id="q" style="margin:20px;padding:20px">quit</button>',
            title="second", width=300, height=200,
        )
        if QUIT_MODE:  # the button ends the whole program
            second["q"].add_event_listener(EventType.CLICK, lambda ev: (out("QUIT"), htmldesk.quit()))
        else:  # the button closes just this window
            second["q"].add_event_listener(EventType.CLICK, lambda ev: (out("SECOND CLOSE"), second.close()))
        out("OPENED second")

    @on(EventType.CLICK, "b5")
    def b5(self, e):
        # hide for a moment, then come back with a new title
        self.hide()
        out("HIDDEN", self.is_open)
        self["i1"].inner_text = "changed while hidden"
        self.title = "renamed"
        htmldesk.call_soon_threadsafe(self.show)
        out("SHOWN again")

    @on(EventType.CLICK, "b6")
    def b6(self, e):
        self.title = "live title"

    @on(EventType.KEY_DOWN, "field")
    def key(self, e):
        out("KEY", e.key, e.ctrl_key)

    @on(EventType.INPUT, "field")
    def typed(self, e):
        out("INPUT", e.value, self["field"].value)

    @on(EventType.SUBMIT, "f")
    def submit(self, e):
        out("SUBMIT", json.dumps(e.form_data, sort_keys=True))

    @on(EventType.DOUBLE_CLICK, "dbl")
    def dbl(self, e):
        out("DBLCLICK")

    @on([EventType.FOCUS, EventType.BLUR], "f1")
    def f1(self, e):
        out("F1", e.type.name)

    @on(EventType.FOCUS, "f2")
    def f2(self, e):
        out("F2 FOCUS")

    @on(EventType.CHANGE, "txt")
    def txt_change(self, e):
        out("CHANGE txt", self["txt"].value)

    @on(EventType.CHANGE, "chk")
    def chk_change(self, e):
        out("CHANGE chk")

    @on(EventType.WHEEL, "scroller")
    def wheeled(self, e):
        out("WHEEL", e.delta_x, e.delta_y, e.client_x is not None, e.shift_key)

    @on(EventType.SCROLL, "scroller")
    def scrolled(self, e):
        out("SCROLL")

    def close_requested(self, e):
        self.closes += 1
        out("CLOSE_REQUESTED", self.closes)
        if self.closes == 1:
            e.prevent_default()  # keep the window open the first time

    def _on_closed(self):
        out("CLOSED")


if __name__ == "__main__":
    Main()
    htmldesk.run(renderer="cpu")
    out("RUN RETURNED")
