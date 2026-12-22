"""The element API seen through real input: focus, disabled, created elements, layout, sound, dialogs."""

import math
import struct
import tempfile
import time
import unittest
import wave
from pathlib import Path

import htmldesk
from htmldesk import Dialog, EventType, Sound, SystemSound, Window, on, style
from htmldesk.style import Style
from htmldesk.testing import AppTestCase

lines: list[str] = []


def out(*parts):
    lines.append(" ".join(map(str, parts)))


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


class ElementsTest(AppTestCase):
    size = None

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        with wave.open(str(Path(cls.folder.name) / "beep.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(i / 9))) for i in range(4000)))

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        lines.clear()
        saved = htmldesk._sound._app_dir
        self.addCleanup(setattr, htmldesk._sound, "_app_dir", saved)
        htmldesk.set_app_dir(self.folder.name)
        self.win = App()

    def take(self):
        found = list(lines)
        lines.clear()
        return found

    def test_focus_typing_and_blur(self):
        self.click("#fb")
        self.assertEqual(self.take(), ["ACTIVE in1", "FOCUS in1"])
        self.type("hi")
        self.assertEqual(self.take(), ["INPUT h", "INPUT hi"])
        self.click("#bb")
        self.assertEqual([x for x in self.take() if x.startswith("ACTIVE")], ["ACTIVE in1", "ACTIVE none"])
        self.assertNotEqual(self.focused_element, self.win["in1"])

    def test_disabled_button_ignores_clicks(self):
        self.click("#tg")
        self.assertEqual(self.take(), ["TARGET"])
        self.click("#tgl")
        self.click("#tg")
        self.assertEqual(self.take(), ["DISABLED True"])
        self.click("#tgl")
        self.click("#tg")
        self.assertEqual(self.take(), ["DISABLED False", "TARGET"])

    def test_created_element_is_laid_out_and_hit(self):
        self.click("#grow")
        self.assertEqual(self.take(), ["KIDWIDTH 15"])       # 5% of 200px + 5px
        self.click((28, 220))
        self.assertEqual(self.take(), ["KID"])
        self.click((50, 220))
        self.assertEqual(self.take(), [])
        self.click("#restyle")
        self.assertEqual(self.take(), ["KIDWIDTH 90"])       # 50% - 10px
        self.click((100, 220))
        self.assertEqual(self.take(), ["KID"])

    def test_class_list(self):
        self.click("#cls")
        self.assertEqual(self.take(), ["CLASSES c"])

    def test_many_changes_in_one_handler_are_fast(self):
        self.click("#many")
        elapsed = float(self.take()[0].split()[1])
        self.assertLess(elapsed, 10)  # a generous limit: CI runs a debug build

    def test_awaiting_a_sound(self):
        started = time.monotonic()
        self.click("#sw")
        self.wait_for(lambda: lines)
        _, waited, duration = self.take()[0].split()
        self.assertAlmostEqual(float(duration), 0.5, delta=0.05)
        self.assertGreater(time.monotonic() - started, 0.3)  # the sound really plays (silently)
        self.assertEqual(len(self.sounds_played), 1)

    def test_dialog_with_a_system_sound(self):
        self.click("#dl")
        self.assertEqual(len(self.sounds_played), 1)
        self.press("Enter", window=self.dialog())
        self.assertEqual(self.take(), ["DIALOG3 True"])


if __name__ == "__main__":
    unittest.main()
