"""One page, one log: headless_driver.py compares a real window with htmldesk.testing."""

import htmldesk
from htmldesk import EventType, Window

PAGE = """<!DOCTYPE html><html><head><style>
  * { box-sizing: border-box; }
  body { margin: 0; }
  button, input, #box { position: absolute; }
  #b    { left: 20px; top: 20px; width: 100px; height: 40px; }
  #text { left: 20px; top: 80px; width: 200px; height: 30px; }
  #check { left: 20px; top: 130px; }
  #box  { left: 20px; top: 170px; width: 200px; height: 100px; overflow-y: scroll; }
  #box div { height: 40px; }
  #form input { left: 300px; top: 20px; width: 150px; height: 30px; }
</style></head><body>
  <button id="b">press</button><input id="text" type="text"><input id="check" type="checkbox">
  <div id="box"><div>1</div><div>2</div><div>3</div><div>4</div><div>5</div><div>6</div></div>
  <form id="form"><input id="name" name="name" type="text"></form>
</body></html>"""

TYPES = [
    EventType.CLICK, EventType.DOUBLE_CLICK, EventType.CONTEXT_MENU, EventType.MOUSE_DOWN, EventType.MOUSE_UP,
    EventType.KEY_DOWN, EventType.KEY_UP, EventType.INPUT, EventType.CHANGE, EventType.SUBMIT, EventType.WHEEL,
    EventType.FOCUS, EventType.BLUR,
]


def describe(win, event):
    extra = {
        "KEY_DOWN": lambda: (event.key, event.code), "KEY_UP": lambda: (event.key, event.code),
        "INPUT": lambda: (event.value,), "CHANGE": lambda: (event.value,), "SUBMIT": lambda: (event.form_data,),
        "WHEEL": lambda: (event.delta_x, event.delta_y, win["box"].scroll_top),
        "CLICK": lambda: (event.button,), "CONTEXT_MENU": lambda: (event.button,),
    }.get(event.type.name, lambda: ())()
    return " ".join([event.type.name, str(event.target.id), *map(str, extra)])


def build(emit):
    win = Window(html=PAGE, title="headless-compare", width=600, height=400)
    win.add_event_listener(TYPES, lambda event: emit(describe(win, event)))
    return win


if __name__ == "__main__":
    win = build(lambda line: print("EVENT", line, flush=True))
    print("READY", flush=True)
    htmldesk.run()
    print("RUN RETURNED", flush=True)
