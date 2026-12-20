"""The app that tests/gui/phase3_driver.py drives: Phase 3 in a real window."""

import math
import os
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path

os.environ.setdefault("HTMLDESK_AUDIO", "null")

import htmldesk
from htmldesk import Dialog, EventType, Sound, SystemSound, Window, on, style
from htmldesk.style import Style


def out(*parts):
    print(*parts, flush=True)


folder = Path(tempfile.mkdtemp())
with wave.open(str(folder / "beep.wav"), "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(8000)
    w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(i / 9))) for i in range(4000)))
htmldesk.set_app_dir(folder)

PAGE = """<!DOCTYPE html><html><head><style>
  body { margin: 0; font-family: sans-serif; }
  button, input { position: absolute; font-size: 16px; }
  #fb  { left: 20px;  top: 20px;  width: 120px; height: 40px; }
  #bb  { left: 20px;  top: 70px;  width: 120px; height: 40px; }
  #in1 { left: 200px; top: 20px;  width: 180px; height: 30px; }
  #in2 { left: 200px; top: 70px;  width: 180px; height: 30px; }
  #tg  { left: 20px;  top: 130px; width: 120px; height: 40px; }
  #tgl { left: 150px; top: 130px; width: 120px; height: 40px; }
  #box { position: absolute; left: 20px; top: 200px; width: 200px; height: 60px; background: #ddd; }
  #grow { left: 300px; top: 200px; width: 120px; height: 40px; }
  #restyle { left: 300px; top: 250px; width: 120px; height: 40px; }
  #sw  { left: 20px;  top: 290px; width: 120px; height: 40px; }
  #dl  { left: 150px; top: 290px; width: 120px; height: 40px; }
  #many { left: 280px; top: 290px; width: 120px; height: 40px; }
  #cls { left: 410px; top: 290px; width: 120px; height: 40px; }
</style></head><body>
  <button id="fb">focus</button>
  <button id="bb">blur</button>
  <input id="in1" type="text"><input id="in2" type="text">
  <button id="tg">target</button><button id="tgl">toggle</button>
  <div id="box"></div>
  <button id="grow">grow</button><button id="restyle">restyle</button>
  <button id="sw">sound</button><button id="dl">dialog</button>
  <button id="many">many</button><button id="cls">classes</button>
</body></html>"""


class App(Window):
    def __init__(self):
        super().__init__(html=PAGE, title="main3", width=640, height=420)
        self.kid = None

    @on(EventType.CLICK, "fb")
    def focus_it(self, e):
        self["in1"].focus()
        out("ACTIVE", self.active_element.id)

    @on(EventType.CLICK, "bb")
    def blur_it(self, e):
        # pressing this button already moved the focus here, as in a browser: take it back
        # to the field first, then let go of it
        self["in1"].focus()
        out("ACTIVE", self.active_element.id)
        self["in1"].blur()
        out("ACTIVE", self.active_element.id if self.active_element else "none")

    # FOCUS and BLUR do not bubble, so they are listened for on the element itself
    @on([EventType.FOCUS, EventType.BLUR], "in1")
    def focus_events(self, e):
        out(e.type.name, e.target.id)

    @on(EventType.INPUT, "in1")
    def typed(self, e):
        out("INPUT", e.target.value)

    @on(EventType.CLICK, "tg")
    def target(self, e):
        out("TARGET")

    @on(EventType.CLICK, "tgl")
    def toggle(self, e):
        t = self["tg"]
        t.disabled = not t.disabled
        out("DISABLED", t.disabled)

    @on(EventType.CLICK, "grow")
    def grow(self, e):
        self.kid = self.create_element("div")
        self.kid.class_list.add("kid")
        self.kid.style = Style().display("block").height(style.pixel(40)).background_color("#c33").width(
            style.percent(5) + style.pixel(5)
        )
        self["box"].append_child(self.kid)
        out("KIDWIDTH", f"{self.kid.get_bounding_client_rect().width:.0f}")

    @on(EventType.CLICK, "restyle")
    def restyle(self, e):
        self.kid.style = self.kid.style.width(style.percent(50) - style.pixel(10))
        out("KIDWIDTH", f"{self.kid.get_bounding_client_rect().width:.0f}")

    @on(EventType.CLICK, selector=".kid")
    def kid_clicked(self, e):
        out("KID")

    @on(EventType.CLICK, "sw")
    async def sound(self, e):
        s = Sound("beep.wav")
        start = time.perf_counter()
        s.play()
        await s.finished
        out("SOUND", f"{time.perf_counter() - start:.2f}", f"{s.duration:.2f}")

    @on(EventType.CLICK, "dl")
    async def dialog(self, e):
        answer = await Dialog("Sure?", parent=self, title="dlg3", sound=SystemSound.WARNING).show()
        out("DIALOG3", answer)

    @on(EventType.CLICK, "many")
    def many(self, e):
        start = time.perf_counter()
        for i in range(1000):
            self["in2"].set_attribute("placeholder", str(i))
            self["tg"].class_list.toggle("x")
            self["box"].style = Style().opacity(1 - (i % 2) * 0.5)
        out("MANY", f"{time.perf_counter() - start:.3f}")

    @on(EventType.CLICK, "cls")
    def classes(self, e):
        c = self["cls"].class_list
        c.add("a", "b")
        c.toggle("a")
        c.replace("b", "c")
        out("CLASSES", c.value)


App()
htmldesk.run()
out("RUN RETURNED")
