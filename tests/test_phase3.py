"""Phase 3: the element API (tree, class_list, inline style), the Style class, and sound.

Headless: no window is shown and no sound is heard (the audio engine runs on its silent
test device, ``HTMLDESK_AUDIO=null``).
"""

import asyncio
import os

os.environ["HTMLDESK_AUDIO"] = "null"  # before the first sound is played

import math
import struct
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

import htmldesk
from htmldesk import Dialog, Sound, SoundError, SystemSound, Window
from htmldesk import style
from htmldesk.style import Quantity, Style


def make_page(**kw):
    html = """
    <div id="box" style="width:200px">
      <ul id="list"><li id="a">A</li><li id="b">B</li><li id="c">C</li></ul>
      <input id="in1" type="text"><input id="in2" type="text">
      <button id="btn">Go</button>
    </div>
    <p id="other">x</p>
    """
    return Window(html=html, show=False, **kw)


def write_wav(path, seconds=0.3, rate=8000):
    frames = b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
        for i in range(int(rate * seconds))
    )
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)


# ---------------------------------------------------------------------------------------------
# Style class
# ---------------------------------------------------------------------------------------------


class UnitTest(unittest.TestCase):
    def test_text(self):
        self.assertEqual(str(style.pixel(5.3)), "5.3px")
        self.assertEqual(str(style.pixel(8)), "8px")
        self.assertEqual(str(style.percent(50)), "50%")
        self.assertEqual(str(style.rem(0.5)), "0.5rem")
        self.assertEqual(str(style.deg(90)), "90deg")
        self.assertEqual(str(style.turn(0.25)), "0.25turn")
        self.assertEqual(str(style.seconds(0.3)), "0.3s")
        self.assertEqual(str(style.ms(200)), "200ms")
        self.assertEqual(str(style.em(1.5)), "1.5em")
        self.assertEqual(str(style.vw(100)), "100vw")
        self.assertEqual(str(style.vh(50)), "50vh")

    def test_same_unit_folds(self):
        self.assertEqual(str(style.pixel(5) + style.pixel(3)), "8px")
        self.assertEqual(str(style.pixel(5) - style.pixel(8)), "-3px")
        self.assertEqual(str(style.pixel(5) - style.pixel(5)), "0px")
        self.assertEqual(str(-style.pixel(4)), "-4px")

    def test_mixed_units_make_calc(self):
        self.assertEqual(str(style.percent(5) + style.pixel(5)), "calc(5% + 5px)")
        self.assertEqual(str(style.percent(50) - style.pixel(10)), "calc(50% - 10px)")
        self.assertEqual(str(style.pixel(10) - style.percent(5)), "calc(10px - 5%)")
        self.assertEqual(str(-style.percent(5) + style.pixel(5)), "calc(-5% + 5px)")
        self.assertEqual(str(style.percent(5) + style.pixel(5) - style.pixel(5)), "5%")

    def test_scaling(self):
        self.assertEqual(str(style.pixel(4) * 2), "8px")
        self.assertEqual(str(2 * style.pixel(4)), "8px")
        self.assertEqual(str(style.pixel(9) / 2), "4.5px")
        self.assertEqual(str((style.percent(100) - style.pixel(20)) / 2), "calc(50% - 10px)")
        with self.assertRaises(ZeroDivisionError):
            style.pixel(1) / 0

    def test_kinds_do_not_mix(self):
        with self.assertRaises(TypeError):
            style.pixel(1) + style.deg(1)
        with self.assertRaises(TypeError):
            style.pixel(1) * style.pixel(2)
        with self.assertRaises(TypeError):
            style.pixel(1) + 5
        with self.assertRaises(TypeError):
            style.pixel("5")
        with self.assertRaises(TypeError):
            style.pixel(True)
        with self.assertRaises(TypeError):
            style.pixel(float("nan"))
        self.assertEqual(str(sum([style.pixel(1), style.pixel(2)])), "3px")  # sum() starts at 0

    def test_values_compare_and_cannot_change(self):
        self.assertEqual(style.pixel(5) + style.percent(1), style.percent(1) + style.pixel(5))
        self.assertEqual(hash(style.pixel(2) * 2), hash(style.pixel(4)))
        self.assertNotEqual(style.pixel(1), style.percent(1))
        with self.assertRaises(AttributeError):
            style.pixel(1)._terms = ()


class StyleTest(unittest.TestCase):
    def test_setters_return_new_styles(self):
        base = Style().color("red")
        more = base.background_color("#fff")
        self.assertEqual(str(base), "color: red")
        self.assertEqual(str(more), "color: red; background-color: #fff")
        self.assertIsNot(base, more)

    def test_same_property_again_replaces_in_place(self):
        s = Style().color("red").width(style.pixel(5)).color("blue")
        self.assertEqual(str(s), "color: blue; width: 5px")

    def test_values(self):
        s = Style().padding(style.pixel(8), style.pixel(12)).opacity(0.5).z_index(3)
        self.assertEqual(str(s), "padding: 8px 12px; opacity: 0.5; z-index: 3")
        s = Style().width(style.percent(50) - style.pixel(10)).margin(0)
        self.assertEqual(str(s), "width: calc(50% - 10px); margin: 0")

    def test_keyword_construction_and_set(self):
        self.assertEqual(str(Style(color="red", opacity=1)), "color: red; opacity: 1")
        self.assertEqual(str(Style().set("--accent", "#08f")), "--accent: #08f")
        self.assertEqual(str(Style().set("background-color", "red")), "background-color: red")
        self.assertEqual(str(Style().set("margin", "1px", "2px")), "margin: 1px 2px")

    def test_unknown_property_names_fail_early(self):
        with self.assertRaises(AttributeError):
            Style().colour("red")
        with self.assertRaises(AttributeError):
            Style().set("no-such-thing", "1")
        with self.assertRaises(AttributeError):
            Style(colour="red")

    def test_bad_value_types_and_injection(self):
        with self.assertRaises(TypeError):
            Style().color()
        with self.assertRaises(TypeError):
            Style().color(object())
        with self.assertRaises(TypeError):
            Style().color(True)
        with self.assertRaises(ValueError):
            Style().color("red; background: blue")
        with self.assertRaises(ValueError):
            Style().color("")
        # a ';' inside brackets or quotes is not a second declaration
        s = Style().background_image("url(data:image/png;base64,AAAA)")
        self.assertIn("base64", str(s))

    def test_remove_and_merge(self):
        s = Style().color("red").width(style.pixel(5)).height(style.pixel(6))
        self.assertEqual(str(s.remove("width", "nothing")), "color: red; height: 6px")
        merged = s | Style().color("blue").opacity(1)
        self.assertEqual(str(merged), "color: blue; width: 5px; height: 6px; opacity: 1")
        self.assertEqual(str(s), "color: red; width: 5px; height: 6px")  # unchanged

    def test_reading(self):
        s = Style().color("red").font_size(style.rem(2))
        self.assertEqual(s["color"], "red")
        self.assertEqual(s.get("font_size"), "2rem")
        self.assertEqual(s.get("font-size"), "2rem")
        self.assertIsNone(s.get("width"))
        self.assertIn("color", s)
        self.assertEqual(list(s), ["color", "font-size"])
        self.assertEqual(len(s), 2)
        self.assertTrue(s)
        self.assertFalse(Style())
        with self.assertRaises(KeyError):
            s["width"]

    def test_equality_and_hash(self):
        a = Style().color("red").width(style.pixel(1))
        b = Style().width(style.pixel(1)).color("red")
        self.assertEqual(a, b)
        self.assertEqual(hash(a), hash(b))
        self.assertNotEqual(a, Style().color("red"))
        self.assertEqual(len({a, b}), 1)

    def test_cannot_change(self):
        with self.assertRaises(AttributeError):
            Style().color = "red"
        with self.assertRaises(AttributeError):
            Style()._items = ()

    def test_parse(self):
        s = Style.parse("color: red; width : 10px ;; background: url('a;b.png') ; BAD")
        self.assertEqual(s["color"], "red")
        self.assertEqual(s["width"], "10px")
        self.assertEqual(s["background"], "url('a;b.png')")
        self.assertEqual(len(s), 3)
        with self.assertRaises(ValueError):
            Style.parse("color: red; BAD", strict=True)
        self.assertEqual(str(Style.parse("")), "")
        self.assertEqual(Style.parse("--x: 1; --X: 2").items(), [("--x", "1"), ("--X", "2")])

    def test_validate(self):
        self.assertIsNotNone(Style().color("red").width(style.pixel(5)).validate())
        with self.assertRaises(ValueError):
            Style().color("notacolour").validate()
        with self.assertRaises(ValueError):
            Style().width(style.deg(5)).validate()  # an angle is not a width
        Style().color("red !important").validate()
        Style().set("--anything", "whatever 1 2").validate()


# ---------------------------------------------------------------------------------------------
# Element API
# ---------------------------------------------------------------------------------------------


class ClassListTest(unittest.TestCase):
    def setUp(self):
        self.w = make_page()
        self.el = self.w["btn"]

    def test_add_remove(self):
        cl = self.el.class_list
        cl.add("a", "b")
        cl.add("a")
        self.assertEqual(self.el.class_name, "a b")
        cl.remove("a")
        self.assertEqual(list(cl), ["b"])
        cl.remove("b")
        self.assertFalse(self.el.has_attribute("class"))  # empty -> attribute gone

    def test_toggle_contains_replace(self):
        cl = self.el.class_list
        self.assertTrue(cl.toggle("on"))
        self.assertTrue(cl.contains("on"))
        self.assertIn("on", cl)
        self.assertFalse(cl.toggle("on"))
        self.assertFalse(cl.toggle("on", False))
        self.assertTrue(cl.toggle("on", True))
        self.assertTrue(cl.toggle("on", True))  # force keeps it
        self.assertTrue(cl.replace("on", "off"))
        self.assertFalse(cl.replace("on", "off"))
        self.assertEqual(cl.value, "off")
        cl.add("x")
        cl.replace("x", "off")  # becomes a duplicate: kept once
        self.assertEqual(list(cl), ["off"])

    def test_live_view_and_misc(self):
        cl = self.el.class_list
        self.el.class_name = "p q r"
        self.assertEqual(len(cl), 3)
        self.assertEqual(cl.item(1), "q")
        self.assertIsNone(cl.item(7))
        self.assertEqual(self.el.class_list, cl)

    def test_errors(self):
        cl = self.el.class_list
        for bad in ("", "a b"):
            with self.assertRaises(ValueError):
                cl.add(bad)
        with self.assertRaises(TypeError):
            cl.add(5)

    def test_selectors_follow_classes(self):
        self.el.class_list.add("hot")
        self.assertEqual(self.w.query_selector(".hot").id, "btn")
        self.el.class_list.remove("hot")
        self.assertIsNone(self.w.query_selector(".hot"))


class InlineStyleTest(unittest.TestCase):
    def setUp(self):
        self.w = make_page()
        self.el = self.w["other"]

    def test_set_and_get(self):
        self.el.style = Style().color("red").width(style.pixel(10))
        self.assertEqual(self.el.get_attribute("style"), "color: red; width: 10px")
        self.assertEqual(self.el.style["color"], "red")
        self.assertIsInstance(self.el.style, Style)

    def test_read_modify_write(self):
        self.el.style = Style().color("red")
        self.el.style = self.el.style.width(style.pixel(3))
        self.assertEqual(str(self.el.style), "color: red; width: 3px")

    def test_set_text_and_clear(self):
        self.el.style = "color: blue; opacity: .5"
        self.assertEqual(self.el.style["opacity"], ".5")
        self.el.style = None
        self.assertFalse(self.el.has_attribute("style"))
        self.el.style = Style()  # empty -> no attribute either
        self.assertFalse(self.el.has_attribute("style"))

    def test_existing_markup_is_read(self):
        self.assertEqual(str(self.w["box"].style), "width: 200px")

    def test_invalid_is_rejected_and_nothing_changes(self):
        self.el.style = Style().color("red")
        with self.assertRaises(ValueError):
            self.el.style = Style().color("notacolour")
        with self.assertRaises(ValueError):
            self.el.style = "color: red; nonsense"
        with self.assertRaises(TypeError):
            self.el.style = 42
        self.assertEqual(str(self.el.style), "color: red")

    def test_calc_lays_out(self):
        box = self.w["box"]  # 200px wide
        child = self.w.create_element("div")
        box.append_child(child)
        child.style = Style().display("block").width(style.percent(5) + style.pixel(5))
        self.assertAlmostEqual(child.get_bounding_client_rect().width, 15.0, delta=0.6)
        child.style = child.style.width(style.percent(50) - style.pixel(10))
        self.assertAlmostEqual(child.get_bounding_client_rect().width, 90.0, delta=0.6)
        child.style = child.style.width((style.percent(100) - style.pixel(20)) / 2)
        self.assertAlmostEqual(child.get_bounding_client_rect().width, 90.0, delta=0.6)
        self.assertAlmostEqual(box.get_bounding_client_rect().width, 200.0, delta=0.6)


class TreeTest(unittest.TestCase):
    def setUp(self):
        self.w = make_page()
        self.ul = self.w["list"]

    def ids(self):
        return [e.id for e in self.ul.children]

    def test_navigation(self):
        self.assertEqual(self.ids(), ["a", "b", "c"])
        self.assertEqual(self.ul.first_element_child.id, "a")
        self.assertEqual(self.ul.last_element_child.id, "c")
        b = self.w["b"]
        self.assertEqual(b.next_element_sibling.id, "c")
        self.assertEqual(b.previous_element_sibling.id, "a")
        self.assertIsNone(self.w["a"].previous_element_sibling)
        self.assertIsNone(self.w["c"].next_element_sibling)
        self.assertEqual(b.parent_element.id, "list")
        self.assertEqual(self.w["other"].children, [])
        self.assertIsNone(self.w["other"].first_element_child)

    def test_parent_of_root_is_none(self):
        html = self.w.query_selector("html")
        self.assertIsNone(html.parent_element)

    def test_create_and_append(self):
        li = self.w.create_element("li")
        li.set_attribute("id", "d")
        li.inner_text = "D"
        self.assertIs(self.ul.append_child(li), li)
        self.assertEqual(self.ids(), ["a", "b", "c", "d"])
        self.assertIn("<li id=\"d\">D</li>", self.ul.inner_html)
        self.assertEqual(self.w["d"].parent_element, self.ul)  # found by id once attached

    def test_create_element_checks_the_name(self):
        for bad in ("", "1a", "a b", "<x>", "a/b"):
            with self.assertRaises(ValueError):
                self.w.create_element(bad)
        self.assertEqual(self.w.create_element("LI").tag_name, "LI")
        self.assertEqual(self.w.create_element("my-tag").tag_name, "MY-TAG")

    def test_insert_before(self):
        x = self.w.create_element("li")
        x.set_attribute("id", "x")
        self.ul.insert_before(x, self.w["b"])
        self.assertEqual(self.ids(), ["a", "x", "b", "c"])
        y = self.w.create_element("li")
        y.set_attribute("id", "y")
        self.ul.insert_before(y)  # no reference: at the end
        self.assertEqual(self.ids(), ["a", "x", "b", "c", "y"])
        self.ul.insert_before(self.w["b"], self.w["b"])  # before itself: nothing happens
        self.assertEqual(self.ids(), ["a", "x", "b", "c", "y"])

    def test_moving_an_element(self):
        self.ul.append_child(self.w["a"])  # already inside: it moves to the end
        self.assertEqual(self.ids(), ["b", "c", "a"])
        self.w["other"].append_child(self.w["b"])  # to another parent
        self.assertEqual(self.ids(), ["c", "a"])
        self.assertEqual([e.id for e in self.w["other"].children], ["b"])

    def test_remove_keeps_the_element_usable(self):
        b = self.w["b"]
        b.remove()
        self.assertEqual(self.ids(), ["a", "c"])
        self.assertIsNone(b.parent_element)
        self.assertEqual(b.inner_text, "B")
        self.ul.append_child(b)  # comes back
        self.assertEqual(self.ids(), ["a", "c", "b"])

    def test_remove_destroy(self):
        b = self.w["b"]
        b.remove(destroy=True)
        self.assertEqual(self.ids(), ["a", "c"])
        with self.assertRaises(RuntimeError):
            b.inner_text

    def test_remove_child(self):
        b = self.w["b"]
        self.assertIs(self.ul.remove_child(b), b)
        self.assertEqual(self.ids(), ["a", "c"])
        with self.assertRaises(ValueError):
            self.ul.remove_child(b)  # no longer a child
        with self.assertRaises(ValueError):
            self.ul.remove_child(self.w["other"])

    def test_replace_with(self):
        n = self.w.create_element("li")
        n.set_attribute("id", "n")
        b = self.w["b"]
        b.replace_with(n)
        self.assertEqual(self.ids(), ["a", "n", "c"])
        self.assertIsNone(b.parent_element)  # taken out, not destroyed
        self.assertEqual(b.inner_text, "B")
        self.w["a"].replace_with(self.w["c"])  # an element that is already in the tree moves
        self.assertEqual(self.ids(), ["c", "n"])

    def test_contains(self):
        box = self.w["box"]
        self.assertTrue(box.contains(self.w["b"]))
        self.assertTrue(box.contains(box))
        self.assertFalse(self.w["other"].contains(self.w["b"]))

    def test_cycles_are_refused(self):
        with self.assertRaises(ValueError):
            self.ul.append_child(self.ul)
        with self.assertRaises(ValueError):
            self.w["b"].append_child(self.w["box"])
        with self.assertRaises(ValueError):
            self.w["b"].replace_with(self.w["box"])

    def test_reference_must_be_a_child(self):
        with self.assertRaises(ValueError):
            self.ul.insert_before(self.w.create_element("li"), self.w["other"])

    def test_other_window_is_refused(self):
        other = make_page()
        with self.assertRaises(ValueError):
            self.ul.append_child(other["a"])
        with self.assertRaises(ValueError):
            self.ul.contains(other["a"])

    def test_clone(self):
        deep = self.ul.clone_node()
        self.assertIsNone(deep.parent_element)
        self.assertEqual([e.tag_name for e in deep.children], ["LI", "LI", "LI"])
        shallow = self.ul.clone_node(deep=False)
        self.assertEqual(shallow.children, [])
        self.assertEqual(shallow.get_attribute("id"), "list")
        self.assertEqual(self.ids(), ["a", "b", "c"])  # original untouched

    def test_equality(self):
        self.assertEqual(self.w["a"], self.w["a"])
        self.assertNotEqual(self.w["a"], self.w["b"])
        self.assertEqual(len({self.w["a"], self.w["a"], self.w["b"]}), 2)
        self.assertNotEqual(self.w["a"], "a")
        self.assertNotEqual(self.w["a"], make_page()["a"])

    def test_bounding_rect(self):
        rect = self.w["box"].get_bounding_client_rect()
        self.assertAlmostEqual(rect.width, 200.0, delta=0.6)
        self.assertGreater(rect.height, 10)
        self.assertEqual(rect.right, rect.x + rect.width)
        x, y, w, h = rect  # a tuple too
        self.assertEqual(w, rect.width)
        # a created element only gets a size once it is in the page
        n = self.w.create_element("div")
        n.style = Style().height(style.pixel(30))
        self.w["box"].append_child(n)
        self.assertAlmostEqual(n.get_bounding_client_rect().height, 30.0, delta=0.6)
        self.assertAlmostEqual(n.get_bounding_client_rect().width, 200.0, delta=0.6)

    def test_many_changes_are_cheap(self):
        # Style and layout are worked out once per frame, not once per change.
        start = time.perf_counter()
        for i in range(2000):
            self.w["a"].inner_text = str(i)
            self.w["b"].class_list.toggle("t")
            self.w["c"].style = Style().opacity(i % 2)
        self.assertLess(time.perf_counter() - start, 3.0)


class FormStateTest(unittest.TestCase):
    def setUp(self):
        self.w = make_page()

    def test_disabled(self):
        btn = self.w["btn"]
        self.assertFalse(btn.disabled)
        btn.disabled = True
        self.assertTrue(btn.disabled)
        self.assertTrue(btn.has_attribute("disabled"))
        btn.disabled = False
        self.assertFalse(btn.has_attribute("disabled"))

    def test_focus_and_blur(self):
        self.assertIsNone(self.w.active_element)
        a, b = self.w["in1"], self.w["in2"]
        a.focus()
        self.assertTrue(a.focused)
        self.assertEqual(self.w.active_element, a)
        b.focus()
        self.assertFalse(a.focused)
        self.assertEqual(self.w.active_element, b)
        a.blur()  # not focused: nothing happens
        self.assertEqual(self.w.active_element, b)
        b.blur()
        self.assertIsNone(self.w.active_element)


# ---------------------------------------------------------------------------------------------
# Sound
# ---------------------------------------------------------------------------------------------


class SoundTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.root = Path(cls.dir.name).resolve()
        write_wav(cls.root / "beep.wav", 0.3)
        write_wav(cls.root / "long.wav", 5.0)
        (cls.root / "bad.wav").write_bytes(b"this is not audio at all" * 20)
        cls.outside = tempfile.TemporaryDirectory()
        write_wav(Path(cls.outside.name) / "far.wav", 0.2)
        htmldesk.set_app_dir(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()
        cls.outside.cleanup()

    def setUp(self):
        htmldesk.set_volume(1.0)

    def wait(self, condition, seconds=3.0):
        end = time.time() + seconds
        while time.time() < end:
            if condition():
                return True
            time.sleep(0.01)
        return condition()

    def test_audio_runs_on_the_test_device(self):
        self.assertEqual(htmldesk.audio_info(), "null")

    def test_play_to_the_end(self):
        s = Sound("beep.wav")
        self.assertTrue(s.is_finished)  # not started
        self.assertAlmostEqual(s.duration, 0.3, delta=0.02)
        s.play()
        self.assertTrue(s.playing)
        self.assertFalse(s.is_finished)
        self.assertTrue(self.wait(lambda: s.is_finished))
        self.assertFalse(s.playing)
        s.play()  # again from the start
        self.assertTrue(s.playing)

    def test_pause_resume_stop(self):
        s = Sound("long.wav")
        s.play()
        time.sleep(0.15)
        s.pause()
        self.assertTrue(s.paused)
        self.assertFalse(s.playing)
        self.assertFalse(s.is_finished)  # paused is not finished
        held = s.position
        time.sleep(0.2)
        self.assertAlmostEqual(s.position, held, delta=0.06)
        s.play()
        self.assertTrue(s.playing)
        self.assertTrue(self.wait(lambda: s.position > held + 0.1))
        s.stop()
        self.assertTrue(s.is_finished)
        self.assertFalse(s.playing)
        s.play()  # after stop: from the beginning
        self.assertLess(s.position, 0.3)
        s.stop()

    def test_play_twice_does_not_restart(self):
        s = Sound("long.wav")
        s.play()
        time.sleep(0.25)
        s.play()
        self.assertGreater(s.position, 0.15)
        s.stop()

    def test_loop(self):
        s = Sound("beep.wav", loop=True)
        self.assertTrue(s.looping)
        s.play()
        time.sleep(0.7)  # more than twice its length
        self.assertTrue(s.playing)
        s.stop()
        self.assertFalse(s.playing)

    def test_volume(self):
        s = Sound("beep.wav", volume=0.25)
        self.assertEqual(s.volume, 0.25)
        s.play()
        s.volume = 0.75
        self.assertEqual(s.volume, 0.75)
        for bad in (-0.1, 1.5):
            with self.assertRaises(ValueError):
                s.volume = bad
        for bad in ("loud", None, True):
            with self.assertRaises(TypeError):
                s.volume = bad
        with self.assertRaises(ValueError):
            Sound("beep.wav", volume=2)
        s.stop()

    def test_master_volume(self):
        self.assertEqual(htmldesk.get_volume(), 1.0)
        s = Sound("long.wav")
        s.play()
        htmldesk.set_volume(0.5)
        self.assertEqual(htmldesk.get_volume(), 0.5)
        self.assertEqual(s.volume, 1.0)  # the sound's own volume is not touched
        htmldesk.set_volume(0.0)
        with self.assertRaises(ValueError):
            htmldesk.set_volume(1.1)
        with self.assertRaises(TypeError):
            htmldesk.set_volume("x")
        s.stop()

    def test_play_sound_returns_the_sound(self):
        s = htmldesk.play_sound("beep.wav", volume=0.5)
        self.assertIsInstance(s, Sound)
        self.assertTrue(s.playing)
        s.stop()
        looped = htmldesk.play_sound("beep.wav", loop=True)
        self.assertTrue(looped.looping)
        looped.stop()

    def test_forgotten_sound_still_finishes(self):
        htmldesk.play_sound("beep.wav")  # nobody keeps it: it must not crash or hang
        time.sleep(0.05)

    def test_await_finished(self):
        s = Sound("beep.wav")
        s.play()

        async def run():
            start = time.perf_counter()
            await s.finished
            return time.perf_counter() - start

        waited = asyncio.run(run())
        self.assertGreater(waited, 0.1)
        self.assertLess(waited, 1.0)
        self.assertTrue(s.is_finished)

    def test_await_finished_ends_on_stop(self):
        s = Sound("long.wav")
        s.play()

        async def run():
            asyncio.get_running_loop().call_later(0.1, s.stop)
            await asyncio.wait_for(s.finished, 2)

        asyncio.run(run())

    def test_paths(self):
        with self.assertRaises(FileNotFoundError):
            Sound("missing.wav")
        far = Path(self.outside.name) / "far.wav"
        with self.assertRaises(ValueError):
            Sound(far)  # outside the app folder
        with self.assertRaises(ValueError):
            Sound("../far.wav")
        with self.assertRaises(TypeError):
            Sound(5)
        self.assertEqual(Sound(far, anywhere=True).path, far.resolve())
        self.assertEqual(Sound(self.root / "beep.wav").path, self.root / "beep.wav")

    def test_symlink_out_of_the_folder_is_refused(self):
        link = self.root / "link.wav"
        if not link.exists():
            link.symlink_to(Path(self.outside.name) / "far.wav")
        with self.assertRaises(ValueError):
            Sound("link.wav")

    def test_bad_file(self):
        with self.assertRaises(SoundError):
            Sound("bad.wav")
        self.assertTrue(issubclass(SoundError, RuntimeError))

    def test_app_dir(self):
        with self.assertRaises(NotADirectoryError):
            htmldesk.set_app_dir(self.root / "nope")
        self.assertEqual(htmldesk.app_dir(), self.root)


class SystemSoundTest(unittest.TestCase):
    """A made-up sound theme: ``mine`` inherits from ``base``, which inherits from nothing."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.sounds = Path(cls.dir.name).resolve() / "sounds"
        for theme, inherits, subdirs in (("mine", "base", "stereo"), ("base", "", "stereo,mono")):
            folder = cls.sounds / theme
            folder.mkdir(parents=True)
            text = f"[Sound Theme]\nName={theme}\nDirectories={subdirs}\n"
            if inherits:
                text += f"Inherits={inherits}\n"
            (folder / "index.theme").write_text(text)
        (cls.sounds / "mine" / "stereo").mkdir()
        (cls.sounds / "base" / "stereo").mkdir()
        (cls.sounds / "base" / "mono").mkdir()
        (cls.sounds / "freedesktop" / "stereo").mkdir(parents=True)
        write_wav(cls.sounds / "mine" / "stereo" / "bell.wav", 0.1)
        write_wav(cls.sounds / "base" / "stereo" / "dialog-warning.wav", 0.1)
        write_wav(cls.sounds / "base" / "mono" / "complete.wav", 0.1)
        write_wav(cls.sounds / "freedesktop" / "stereo" / "dialog-error.wav", 0.1)
        write_wav(cls.sounds / "mine" / "stereo" / "message-new.wav", 0.1)
        (cls.sounds / "mine" / "stereo" / "trash-empty.disabled").write_bytes(b"x")

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def setUp(self):
        patcher = mock.patch.dict(
            os.environ,
            {
                "HTMLDESK_SOUND_DIRS": str(self.sounds),
                "HTMLDESK_SOUND_THEME": "mine",
                "HTMLDESK_SOUND_EVENTS": "1",
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_names(self):
        self.assertEqual(str(SystemSound.WARNING), "dialog-warning")
        self.assertEqual(SystemSound.BELL, "bell")
        self.assertEqual(SystemSound.MESSAGE_NEW.value, "message-new-instant")

    def test_theme(self):
        self.assertEqual(htmldesk.system_sound_theme(), "mine")

    def test_found_in_the_theme(self):
        self.assertEqual(htmldesk.find_system_sound(SystemSound.BELL), self.sounds / "mine/stereo/bell.wav")
        self.assertEqual(htmldesk.find_system_sound("bell"), self.sounds / "mine/stereo/bell.wav")

    def test_found_in_an_inherited_theme_and_other_directories(self):
        self.assertEqual(
            htmldesk.find_system_sound(SystemSound.WARNING), self.sounds / "base/stereo/dialog-warning.wav"
        )
        self.assertEqual(
            htmldesk.find_system_sound(SystemSound.COMPLETE), self.sounds / "base/mono/complete.wav"
        )

    def test_freedesktop_is_the_last_resort(self):
        self.assertEqual(
            htmldesk.find_system_sound(SystemSound.ERROR), self.sounds / "freedesktop/stereo/dialog-error.wav"
        )

    def test_shortened_names(self):
        # message-new-instant is not there, message-new is
        self.assertEqual(
            htmldesk.find_system_sound(SystemSound.MESSAGE_NEW), self.sounds / "mine/stereo/message-new.wav"
        )

    def test_missing_and_disabled(self):
        self.assertIsNone(htmldesk.find_system_sound(SystemSound.ALARM))
        self.assertIsNone(htmldesk.find_system_sound("trash-empty"))  # .disabled files do not count

    def test_bad_names(self):
        for bad in ("", "../x", "a.b", 5, None):
            with self.assertRaises(TypeError):
                htmldesk.find_system_sound(bad)

    def test_play(self):
        self.assertTrue(htmldesk.play_system_sound(SystemSound.BELL))
        self.assertTrue(htmldesk.play_system_sound("dialog-warning", volume=0.5))

    def test_play_what_is_missing_is_quiet(self):
        self.assertFalse(htmldesk.play_system_sound(SystemSound.ALARM))

    def test_events_off(self):
        with mock.patch.dict(os.environ, {"HTMLDESK_SOUND_EVENTS": "0"}):
            self.assertFalse(htmldesk.system_sounds_enabled())
            self.assertFalse(htmldesk.play_system_sound(SystemSound.BELL))
        self.assertTrue(htmldesk.system_sounds_enabled())

    def test_no_audio_device_is_quiet(self):
        with mock.patch("htmldesk._system_sounds._native._Sound", side_effect=SoundError("no audio")):
            self.assertFalse(htmldesk.play_system_sound(SystemSound.BELL))

    def test_settings_files(self):
        from htmldesk import _system_sounds as ss

        with tempfile.TemporaryDirectory() as home:
            gtk = Path(home) / "gtk-3.0"
            gtk.mkdir()
            (gtk / "settings.ini").write_text(
                "[Settings]\ngtk-sound-theme-name=fancy\ngtk-enable-event-sounds=0\n"
            )
            env = {"XDG_CONFIG_HOME": home, "XDG_CURRENT_DESKTOP": "XFCE"}
            with mock.patch.dict(os.environ, env), mock.patch.object(ss, "_cache", {}):
                with mock.patch.dict(os.environ):
                    os.environ.pop("HTMLDESK_SOUND_THEME", None)
                    os.environ.pop("HTMLDESK_SOUND_EVENTS", None)
                    with mock.patch.object(ss, "_gsettings", return_value=None):
                        self.assertEqual(htmldesk.system_sound_theme(), "fancy")
                        self.assertFalse(htmldesk.system_sounds_enabled())

    def test_kde_settings(self):
        from htmldesk import _system_sounds as ss

        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "kdeglobals").write_text("[General]\nx=1\n[Sounds]\nTheme=ocean\n")
            env = {"XDG_CONFIG_HOME": home, "XDG_CURRENT_DESKTOP": "KDE"}
            with mock.patch.dict(os.environ, env), mock.patch.object(ss, "_cache", {}):
                os.environ.pop("HTMLDESK_SOUND_THEME", None)
                os.environ.pop("HTMLDESK_SOUND_EVENTS", None)
                with mock.patch.object(ss, "_gsettings", return_value=None):
                    self.assertEqual(htmldesk.system_sound_theme(), "ocean")
                    self.assertTrue(htmldesk.system_sounds_enabled())


class DialogSoundTest(unittest.TestCase):
    def test_default_is_the_question_sound(self):
        with mock.patch("htmldesk.dialog.play_system_sound") as play:
            d = Dialog("Sure?")
            self.assertEqual(play.call_count, 0)  # not before it is shown
            d.show(callback=lambda v: None)
            play.assert_called_once_with(SystemSound.QUESTION)
            d.close()

    def test_choose_or_silence(self):
        with mock.patch("htmldesk.dialog.play_system_sound") as play:
            d = Dialog("Oops", sound=SystemSound.ERROR)
            d.show(callback=lambda v: None)
            play.assert_called_once_with(SystemSound.ERROR)
            d.close()
        with mock.patch("htmldesk.dialog.play_system_sound") as play:
            for quiet in (False, None):
                d = Dialog("Shh", sound=quiet)
                d.show(callback=lambda v: None)
                d.close()
            self.assertEqual(play.call_count, 0)

    def test_by_name_and_bad_values(self):
        with mock.patch("htmldesk.dialog.play_system_sound") as play:
            d = Dialog("x", sound="bell")
            d.show(callback=lambda v: None)
            play.assert_called_once_with("bell")
            d.close()
        with self.assertRaises(TypeError):
            Dialog("x", sound=3)


if __name__ == "__main__":
    unittest.main()
