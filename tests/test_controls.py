"""The controls htmldesk draws itself: progress, meter, slider, select, tooltips and the fields
that take one format."""

import base64
import tempfile
import unittest

from PIL import Image

import htmldesk
from htmldesk import EventType, Window
from htmldesk.testing import AppTestCase

SELECT = """<select id=s name=fruit><option value=a>Apple</option><option value=b disabled>Banana</option>
<optgroup label=Berries><option value=c>Cherry</option><option value=d>Cranberry</option></optgroup></select>"""


class ControlTest(AppTestCase):
    size = (400, 300)

    def open(self, body, style=""):
        window = Window(html=f"<!DOCTYPE html><html><head><style>{style}</style></head><body>{body}</body></html>")
        self.settle()
        return window

    def record(self, element):
        events = []
        for kind in (EventType.INPUT, EventType.CHANGE):
            element.add_event_listener(kind, lambda e: events.append((e.type.value, e.value)))
        return events

    def picture(self, body, style=""):
        window = self.open(body, style)
        data = self.screenshot(window)
        window.close()
        self.settle()
        return data

    def assert_looks_differ(self, *bodies):
        self.assertEqual(len({self.picture(body) for body in bodies}), len(bodies))


class BarTest(ControlTest):
    def test_progress_shows_its_value(self):
        self.assert_looks_differ("<progress value=.2></progress>", "<progress value=.8></progress>",
                                 "<progress></progress>")

    def test_meter_colour_tells_how_good_the_value_is(self):
        meter = "<meter min=0 max=100 low=30 high=70 optimum=90 value={}></meter>"
        win = self.open("".join(meter.format(v) for v in (80, 50, 10)))
        for zone in ("optimum", "sub-optimum", "sub-sub-optimum"):
            self.assertEqual(len(win.query_selector_all(f"meter:-moz-meter-{zone}")), 1, zone)


class RangeTest(ControlTest):
    def test_value_is_snapped_and_has_a_default(self):
        win = self.open("<input id=a type=range><input id=b type=range min=0 max=1 step=0.3 value=1>")
        self.assertEqual((win["a"].value, win["b"].value), ("50", "0.9"))

    def test_keys(self):
        win = self.open("<input id=a type=range value=50 step=5>")
        events = self.record(win["a"])
        win["a"].focus()
        self.press("ArrowRight")
        self.assertEqual(events, [("input", "55"), ("change", "55")])
        self.press("End")
        self.assertEqual(win["a"].value, "100")
        self.press("Home")
        self.assertEqual(win["a"].value, "0")

    def test_dragging_sends_input_and_one_change(self):
        win = self.open("<input id=a type=range value=0>")
        events = self.record(win["a"])
        self.drag(win["a"], (399, 10))
        self.assertEqual(win["a"].value, "100")
        self.assertEqual([kind for kind, _ in events].count("change"), 1)
        self.assertEqual(events[-1], ("change", "100"))

    def test_disabled(self):
        win = self.open("<input id=a type=range disabled>")
        self.click(win["a"], force=True)
        self.assertEqual(win["a"].value, "50")

    def test_form_data_is_a_number(self):
        win = self.open("<form id=f><input type=range name=r value=30><button id=go>go</button></form>")
        sent = []
        win["f"].add_event_listener(EventType.SUBMIT, lambda e: sent.append(e.form_data))
        self.click(win["go"])
        self.assertEqual(sent, [{"r": 30.0}])


class SelectTest(ControlTest):
    def test_first_option_is_chosen(self):
        win = self.open(SELECT)
        self.assertEqual((win["s"].value, win["s"].selected_index), ("a", 0))

    def test_selected_attribute_and_setters(self):
        win = self.open("<select id=s><option>one<option selected>two<option>three</select>")
        self.assertEqual(win["s"].value, "two")
        win["s"].value = "three"
        self.assertEqual(win["s"].selected_index, 2)
        win["s"].selected_index = 0
        self.assertEqual(win["s"].value, "one")

    def test_closed_select_changes_with_arrows_and_letters(self):
        win = self.open(SELECT)
        events = self.record(win["s"])
        win["s"].focus()
        self.press("ArrowDown")   # skips the disabled one
        self.assertEqual(events, [("input", "c"), ("change", "c")])
        self.press("c")
        self.press("c")
        self.assertIn(win["s"].value, ("c", "d"))
        self.press("Home")
        self.assertEqual(win["s"].value, "a")

    def test_list_is_used_with_the_keyboard(self):
        win = self.open(SELECT)
        events = self.record(win["s"])
        closed = self.screenshot(win)
        self.click(win["s"])
        self.assertNotEqual(self.screenshot(win), closed)
        self.press("ArrowDown")
        self.assertEqual(events, [])
        self.press("Enter")
        self.assertEqual(events, [("input", "c"), ("change", "c")])

    def test_escape_keeps_the_old_choice(self):
        win = self.open(SELECT)
        self.click(win["s"])
        self.press("End")
        self.press("Escape")
        self.press("Tab")
        self.assertEqual(win["s"].value, "a")

    def test_the_mouse_chooses_from_the_list(self):
        win = self.open(SELECT + "<button id=under style='display:block;width:160px;height:200px'>x</button>")
        clicks = []
        win["under"].add_event_listener(EventType.CLICK, clicks.append)
        box = win["s"].get_bounding_client_rect()
        self.click(win["s"])
        self.click((box.x + 20, box.y + box.height + 10))
        self.assertEqual((win["s"].value, clicks), ("a", []))
        self.click(win["s"])
        self.click((390, 290))   # outside: only closes
        self.click(win["under"])
        self.assertEqual(len(clicks), 1)

    def test_form_data_and_required(self):
        win = self.open(f"<form id=f>{SELECT}<select name=many multiple><option selected>x</option></select>"
                        "<select name=none multiple><option>y</option></select>"
                        "<select id=r required><option value=''>pick</option></select><button id=go>go</button></form>")
        sent, failed = [], []
        win["f"].add_event_listener(EventType.SUBMIT, lambda e: sent.append(e.form_data))
        win["r"].add_event_listener(EventType.INVALID, lambda e: failed.append(e.reason))
        self.click(win["go"])
        self.assertEqual((sent, failed), ([], ["required"]))
        win["r"].remove_attribute("required")
        self.click(win["go"])
        self.assertEqual(sent, [{"fruit": "a", "many": ["x"], "none": []}])

    def test_multiple(self):
        win = self.open("<select id=s multiple><option id=a>a</option><option id=b>b</option></select>")
        events = self.record(win["s"])
        self.click(win["a"])
        self.click(win["b"], ctrl=True)
        self.assertEqual(win["s"].selected_values, ["a", "b"])
        self.click(win["b"])
        self.assertEqual(win["s"].selected_values, ["b"])
        self.assertEqual(len(events), 6)

    def test_disabled_does_not_open(self):
        win = self.open(SELECT.replace("<select", "<select disabled"))
        closed = self.screenshot(win)
        self.click(win["s"], force=True)
        self.assertEqual(self.screenshot(win), closed)

    def test_scrolling_the_page_closes_the_list(self):
        win = self.open(f"<div id=box style='height:80px;overflow:auto'>{SELECT}<div style='height:300px'></div></div>")
        self.click(win["s"])
        win["box"].scroll_top = 5
        self.settle()
        self.press("End")
        self.assertEqual(win["s"].value, "d")   # the closed select took the key itself


class TooltipTest(ControlTest):
    def test_appears_after_a_rest_and_leaves_with_the_pointer(self):
        win = self.open("<button id=a title='Saves the file'>Save</button><p id=b style='margin-top:100px'>x</p>")
        self.mouse_move(win["a"])
        plain = self.screenshot(win)
        self.advance(0.6)
        self.assertNotEqual(self.screenshot(win), plain)
        self.mouse_move(win["b"])
        self.settle()
        gone = self.screenshot(win)
        self.advance(0.6)
        self.assertEqual(self.screenshot(win), gone)


class FormatTest(ControlTest):
    def test_only_fitting_characters_and_a_check_on_submit(self):
        win = self.open("<form id=f><input id=d type=date><input id=t type=time><input id=c type=color>"
                        "<button id=go>go</button></form>")
        failed = []
        for name, text in (("d", "2026-02x-30"), ("t", "24:00"), ("c", "#12fg3456")):
            win[name].add_event_listener(EventType.INVALID, lambda e: failed.append((e.target.id, e.reason)))
            self.click(win[name])
            self.type(text)
        self.assertEqual((win["d"].value, win["c"].value), ("2026-02-30", "#12f345"))
        self.click(win["go"])
        self.assertEqual(failed, [("d", "format"), ("t", "format")])


class StackingTest(ControlTest):
    def test_a_z_index_child_stays_inside_its_scroll_box(self):
        def body(display):
            return ("<div style='height:40px;overflow:auto'><div style='height:100px'></div>"
                    f"<div id=a style='position:relative;z-index:1;background:red;height:20px;display:{display}'></div></div>")

        self.assertEqual(self.picture(body("block")), self.picture(body("none")))
        win = self.open(body("block") + "<button id=b style='display:block;height:100px'>b</button>")
        hit = []
        win["a"].add_event_listener(EventType.CLICK, hit.append)
        self.click((20, 110))
        self.assertEqual(hit, [])


class CaptionTest(ControlTest):
    def test_caption_lies_above_or_below_without_widening_the_table(self):
        win = self.open("<table><caption id=c>A long caption for a narrow table of two cells</caption>"
                        "<tr><td id=a>a<td>b</table>", "table{border-collapse:collapse} td{border:1px solid}")
        rect = lambda ident: win[ident].get_bounding_client_rect()
        self.assertGreater(rect("c").height, 20)
        self.assertLess(rect("c").width, 100)
        self.assertLessEqual(rect("c").y + rect("c").height, rect("a").y)
        win.close()
        win = self.open("<table><caption id=c style='caption-side:bottom'>below</caption><tr><td id=a>a</table>")
        self.assertGreaterEqual(win["c"].get_bounding_client_rect().y, rect("a").y + rect("a").height)


class GifTest(ControlTest):
    def shown(self, win, t_wait=0.0):
        self.advance(t_wait)
        self.screenshot(win, self.path)
        with Image.open(self.path) as picture:
            box = win.query_selector("img").get_bounding_client_rect()
            return picture.convert("RGB").getpixel((int(box.x) + 5, int(box.y) + 5))

    def test_a_gif_moves_with_the_clock_and_rests_out_of_view(self):
        frames = [Image.new("RGB", (20, 20), colour) for colour in ("red", "blue")]
        with tempfile.TemporaryDirectory() as folder:
            frames[0].save(f"{folder}/a.gif", save_all=True, append_images=frames[1:],
                           duration=100, loop=0)
            with open(f"{folder}/a.gif", "rb") as file:
                data = base64.b64encode(file.read()).decode()
            self.path = f"{folder}/shot.png"
            win = self.open(f"<img src='data:image/gif;base64,{data}'>")
            first = self.shown(win)
            self.assertNotEqual(self.shown(win, 0.1), first)
            self.assertEqual(self.shown(win, 0.1), first)
            win.query_selector("img").set_attribute("style", "margin-top:900px")
            self.settle()
            self.assertEqual(win.query_selector("img").get_bounding_client_rect().width, 20)


class BindingTest(ControlTest):
    def test_a_select_and_a_slider_follow_their_settings(self):
        htmldesk.settings.define("t_fruit", default="c", choices=["a", "c", "d"])
        htmldesk.settings.define("t_level", default=20)
        win = self.open(SELECT + "<input id=r type=range>")
        win["s"].bind_setting("t_fruit")
        win["r"].bind_setting("t_level")
        self.assertEqual((win["s"].value, win["r"].value), ("c", "20"))
        win["r"].focus()
        self.press("ArrowRight")
        self.assertEqual(htmldesk.settings["t_level"], 21)
        htmldesk.settings["t_fruit"] = "d"
        self.settle()
        self.assertEqual(win["s"].value, "d")


if __name__ == "__main__":
    unittest.main()
