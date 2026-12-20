"""Phase 6: animations (headless; the engine is stepped by hand with a fake clock)."""

import asyncio
import math
import unittest

import htmldesk
from htmldesk import Window, _native, animation as an
from htmldesk.style import pixel


def page():
    return Window(
        html='<div id="a" style="opacity:0.5">A</div><div id="b">B</div><div id="c" style="left:10px">C</div>',
        show=False,
    )


class Clock:
    """Steps the engine in fake time: ``clock.at(0.5)`` is half a second after play()."""

    def __init__(self):
        self.now = 100.0
        self._start = self.now
        _native._anim_set_clock(self.now)

    def _step(self):
        _native._anim_set_clock(self.now)
        _native._anim_step()
        an._poll()

    def at(self, seconds):
        self.now = self._start + seconds + 1e-9  # (float rounding must not stop short of the end)
        self._step()

    def advance(self, seconds):
        self.now += seconds
        self._step()

    def play(self, node):
        self._start = self.now
        _native._anim_set_clock(self.now)
        node.play()
        return node

    def close(self):
        _native._anim_set_clock(None)
        an._clear()


class Base(unittest.TestCase):
    def run_quietly(self, action):
        """Run ``action`` and return what it printed to stderr."""
        import contextlib
        import io

        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            action()
        return buffer.getvalue()

    def setUp(self):
        self.clock = Clock()
        self.w = page()
        self.addCleanup(self.clock.close)

    def val(self, id, prop):
        return self.w[id].style.get(prop)


class EasingTest(unittest.TestCase):
    def test_endpoints(self):
        for name, f in an.EASINGS.items():
            self.assertAlmostEqual(f(0), 0, places=6, msg=name)
            self.assertAlmostEqual(f(1), 1, places=6, msg=name)

    def test_css_curves(self):
        self.assertAlmostEqual(an.EASINGS["ease"](0.5), 0.8024, places=3)
        self.assertAlmostEqual(an.EASINGS["ease_in_out"](0.5), 0.5, places=3)
        self.assertLess(an.EASINGS["ease_in"](0.5), 0.5)
        self.assertGreater(an.EASINGS["ease_out"](0.5), 0.5)

    def test_cubic_bezier_checks_x(self):
        with self.assertRaises(ValueError):
            an.cubic_bezier(2, 0, 0, 1)
        self.assertAlmostEqual(an.cubic_bezier(0, 0, 1, 1)(0.3), 0.3, places=3)

    def test_overshoot(self):
        self.assertGreater(max(an.EASINGS["ease_out_back"](i / 100) for i in range(101)), 1.05)
        self.assertGreater(max(an.EASINGS["spring"](i / 100) for i in range(101)), 1.0)

    def test_steps(self):
        s = an.steps(4)
        self.assertEqual([s(0), s(0.24), s(0.25), s(0.99), s(1)], [0, 0, 0.25, 0.75, 1])
        self.assertEqual(an.steps(2, "start")(0.1), 0.5)
        with self.assertRaises(ValueError):
            an.steps(0)

    def test_lookup(self):
        self.assertIs(an._easing("ease-in-out"), an.EASINGS["ease_in_out"])
        self.assertEqual(an._easing((0, 0, 1, 1))(0.5), an.cubic_bezier(0, 0, 1, 1)(0.5))
        self.assertEqual(an._easing(lambda t: t * t)(0.5), 0.25)
        with self.assertRaises(ValueError):
            an._easing("bouncy")
        with self.assertRaises(TypeError):
            an._easing(3)


class ValueTest(Base):
    def test_numbers_and_units(self):
        t = self.clock.play(htmldesk.tween(self.w["b"], width=(0, 100), height=("10%", "50%"), duration=1, easing="linear"))
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "width"), "50px")  # plain number on a length property = px
        self.assertEqual(self.val("b", "height"), "30%")

    def test_quantity_and_mixed_zero(self):
        self.clock.play(htmldesk.tween(self.w["b"], left=("0", pixel(40)), duration=1, easing="linear"))
        self.clock.at(0.25)
        self.assertEqual(self.val("b", "left"), "10px")

    def test_unit_mismatch(self):
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["b"], width=("10px", "50%"), duration=1)
        # a mismatch with the start value read from the element is found when the animation begins
        self.w["b"].set_attribute("style", "width: 10px")
        t = self.clock.play(htmldesk.tween(self.w["b"], width="50%", duration=1))
        err = self.run_quietly(lambda: self.clock.at(0.1))
        self.assertIn("cannot blend px with %", err)
        self.assertFalse(t.playing)

    def test_unitless(self):
        self.clock.play(htmldesk.tween(self.w["b"], opacity=(0, 1), duration=1, easing="linear"))
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "opacity"), "0.5")

    def test_colors(self):
        self.clock.play(htmldesk.tween(self.w["b"], background_color=("#ff0000", "rgb(0, 0, 255)"), color=("#fff", "#000"), duration=1, easing="linear"))
        self.clock.at(0.25)
        self.assertEqual(self.val("b", "background-color"), "rgb(191, 0, 64)")
        self.assertEqual(self.val("b", "color"), "rgb(191, 191, 191)")

    def test_alpha(self):
        self.clock.play(htmldesk.tween(self.w["b"], background_color=("rgba(0,0,0,0)", "#000000ff"), duration=1, easing="linear"))
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "background-color"), "rgba(0, 0, 0, 0.5)")

    def test_color_parse(self):
        self.assertEqual(an._parse_color("#abc"), (170, 187, 204, 1.0))
        self.assertEqual(an._parse_color("rgb(10 20 30 / 50%)"), (10, 20, 30, 0.5))
        self.assertIsNone(an._parse_color("#12"))
        self.assertIsNone(an._parse_color("var(--x)"))

    def test_bad_values(self):
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["a"], opacity=("var(--x)", 1))
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["a"], not_a_property=(0, 1))
        with self.assertRaises(TypeError):
            htmldesk.tween(self.w["a"], opacity=(True, 1))
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["a"], opacity=(0, 1, 2))
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["a"])
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["a"], transform=("none", "none"))
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["a"], translate_x=("10%", 0))

    def test_color_with_number(self):
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["a"], color=(1, "#fff"))


class StartValueTest(Base):
    def test_single_target_uses_inline(self):
        self.clock.play(htmldesk.tween(self.w["a"], opacity=1, duration=1, easing="linear"))
        self.clock.at(0.5)
        self.assertEqual(self.val("a", "opacity"), "0.75")

    def test_opacity_defaults_to_one(self):
        self.clock.play(htmldesk.tween(self.w["b"], opacity=0, duration=1, easing="linear"))
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "opacity"), "0.5")

    def test_no_inline_value(self):
        t = self.clock.play(htmldesk.tween(self.w["b"], width=100, duration=1))
        err = self.run_quietly(lambda: self.clock.at(0.1))
        self.assertIn("give (from, to)", err)
        self.assertFalse(t.playing)

    def test_other_properties_kept(self):
        self.clock.play(htmldesk.tween(self.w["c"], opacity=(0, 1), duration=1, easing="linear"))
        self.clock.at(0.5)
        self.assertEqual(self.val("c", "left"), "10px")


class TransformTest(Base):
    def test_parts_combine(self):
        self.clock.play(
            htmldesk.parallel(
                htmldesk.tween(self.w["b"], translate_x=(0, 100), duration=1, easing="linear"),
                htmldesk.tween(self.w["b"], rotate=(0, 90), scale=(1, 2), duration=1, easing="linear"),
            )
        )
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "transform"), "translate(50px, 0px) rotate(45deg) scale(1.5, 1.5)")
        self.clock.at(1)
        self.assertEqual(self.val("b", "transform"), "translate(100px, 0px) rotate(90deg) scale(2, 2)")

    def test_later_animation_keeps_earlier_parts(self):
        self.clock.play(htmldesk.tween(self.w["b"], translate_x=(0, 30), duration=1, easing="linear"))
        self.clock.at(1)
        self.clock.play(htmldesk.tween(self.w["b"], rotate=(0, 10), duration=1, easing="linear"))
        self.clock.at(1)
        self.assertEqual(self.val("b", "transform"), "translate(30px, 0px) rotate(10deg)")

    def test_single_target_from_transform(self):
        self.clock.play(htmldesk.tween(self.w["b"], translate_y=(10, 10), duration=0.1))
        self.clock.at(0.1)
        self.clock.play(htmldesk.tween(self.w["b"], translate_y=30, duration=1, easing="linear"))
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "transform"), "translate(0px, 20px)")

    def test_neutral_is_none(self):
        self.clock.play(htmldesk.tween(self.w["b"], scale=(1, 1), duration=0.1))
        self.clock.at(0.1)
        self.assertEqual(self.val("b", "transform"), "none")

    def test_turn_and_units(self):
        self.clock.play(htmldesk.tween(self.w["b"], rotate=("0deg", "0.5turn"), translate_x=("0px", "20px"), duration=1, easing="linear"))
        self.clock.at(1)
        self.assertEqual(self.val("b", "transform"), "translate(20px, 0px) rotate(180deg)")


class TimelineTest(Base):
    def test_delay_and_finish(self):
        done = []
        t = self.clock.play(htmldesk.tween(self.w["b"], opacity=(0, 1), duration=1, delay=0.5, easing="linear", on_finish=done.append))
        self.assertEqual(t.duration, 1.5)
        self.clock.at(0.25)
        self.assertIsNone(self.val("b", "opacity"))  # not started yet
        self.clock.at(1.0)
        self.assertEqual(self.val("b", "opacity"), "0.5")
        self.assertTrue(t.playing)
        self.clock.at(1.5)
        self.assertEqual(self.val("b", "opacity"), "1")
        self.assertTrue(t.done and not t.playing)
        self.assertEqual(done, [t])
        self.assertEqual(_native._anim_active(), 0)

    def test_big_step_still_ends_exactly(self):
        t = self.clock.play(htmldesk.tween(self.w["b"], opacity=(0, 1), duration=1, easing="ease_in"))
        self.clock.at(50)
        self.assertEqual(self.val("b", "opacity"), "1")
        self.assertTrue(t.done)

    def test_repeat_and_alternate(self):
        self.clock.play(htmldesk.tween(self.w["b"], left=(0, 100), duration=1, easing="linear", repeat=3))
        self.clock.at(1.5)
        self.assertEqual(self.val("b", "left"), "50px")
        self.clock.at(3)
        self.assertEqual(self.val("b", "left"), "100px")
        t = self.clock.play(htmldesk.tween(self.w["a"], left=(0, 100), duration=1, easing="linear", repeat=2, alternate=True))
        self.clock.at(1.25)
        self.assertEqual(self.val("a", "left"), "75px")
        self.clock.at(2)
        self.assertEqual(self.val("a", "left"), "0px")
        self.assertTrue(t.done)

    def test_forever(self):
        t = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 10), duration=1, easing="linear", repeat=math.inf))
        self.assertEqual(t.duration, math.inf)
        self.clock.at(1000.5)
        self.assertEqual(self.val("b", "left"), "5px")
        self.assertTrue(t.playing)
        with self.assertRaises(RuntimeError):
            t.finish()
        t.cancel()
        self.assertFalse(t.playing)
        self.assertFalse(t.done)

    def test_zero_duration(self):
        t = self.clock.play(htmldesk.tween(self.w["b"], opacity=(0, 1), duration=0))
        self.clock.at(0)
        self.assertEqual(self.val("b", "opacity"), "1")
        self.assertTrue(t.done)

    def test_sequence(self):
        log = []
        seq = htmldesk.sequence(
            htmldesk.tween(self.w["a"], left=(0, 10), duration=1, easing="linear"),
            htmldesk.wait(0.5),
            htmldesk.call(lambda: log.append("called")),
            htmldesk.tween(self.w["b"], left=(0, 20), duration=1, easing="linear"),
        )
        self.assertEqual(seq.duration, 2.5)
        self.clock.play(seq)
        self.clock.at(0.5)
        self.assertEqual(self.val("a", "left"), "5px")
        self.assertIsNone(self.val("b", "left"))
        self.assertEqual(log, [])
        self.clock.at(1.6)
        self.assertEqual(self.val("a", "left"), "10px")
        self.assertEqual(log, ["called"])
        self.assertEqual(self.val("b", "left"), "2px")
        self.clock.at(1.8)
        self.assertEqual(log, ["called"])  # only once
        self.clock.at(2.5)
        self.assertEqual(self.val("b", "left"), "20px")
        self.assertTrue(seq.done)

    def test_sequence_second_starts_where_first_ended(self):
        seq = htmldesk.sequence(
            htmldesk.tween(self.w["b"], left=(0, 100), duration=1, easing="linear"),
            htmldesk.tween(self.w["b"], left=40, duration=1, easing="linear"),
        )
        self.clock.play(seq)
        self.clock.at(1.5)
        self.assertEqual(self.val("b", "left"), "70px")

    def test_parallel(self):
        par = htmldesk.parallel(
            htmldesk.tween(self.w["a"], left=(0, 10), duration=1, easing="linear"),
            htmldesk.tween(self.w["b"], left=(0, 10), duration=2, easing="linear"),
        )
        self.assertEqual(par.duration, 2)
        self.clock.play(par)
        self.clock.at(1)
        self.assertEqual(self.val("a", "left"), "10px")
        self.assertEqual(self.val("b", "left"), "5px")
        self.assertTrue(par.playing)
        self.clock.at(2)
        self.assertTrue(par.done)

    def test_group_repeat(self):
        seq = htmldesk.sequence(
            htmldesk.tween(self.w["b"], left=(0, 10), duration=1, easing="linear"),
            htmldesk.tween(self.w["b"], left=(10, 0), duration=1, easing="linear"),
            repeat=2,
        )
        self.assertEqual(seq.duration, 4)
        self.clock.play(seq)
        self.clock.at(2.5)
        self.assertEqual(self.val("b", "left"), "5px")

    def test_group_rules(self):
        t = htmldesk.tween(self.w["a"], left=(0, 1))
        htmldesk.sequence(t)
        with self.assertRaises(ValueError):
            htmldesk.parallel(t)
        with self.assertRaises(RuntimeError):
            t.play()
        with self.assertRaises(ValueError):
            htmldesk.sequence(htmldesk.tween(self.w["a"], left=(0, 1), repeat=math.inf))
        with self.assertRaises(TypeError):
            htmldesk.sequence("x")

    def test_stagger(self):
        els = [self.w["a"], self.w["b"], self.w["c"]]
        node = htmldesk.tween(els, left=(0, 100), duration=1, easing="linear", stagger=0.5)
        self.assertEqual(node.duration, 2)
        self.clock.play(node)
        self.clock.at(0.9)
        self.assertEqual(self.val("c", "left"), "10px")  # its turn has not come: keeps its own
        self.clock.at(1)
        self.assertEqual(self.val("a", "left"), "100px")
        self.assertEqual(self.val("b", "left"), "50px")

    def test_argument_checks(self):
        for bad in ({"delay": -1}, {"repeat": 0}, {"repeat": 1.5}, {"on_finish": 3}):
            with self.assertRaises((ValueError, TypeError), msg=bad):
                htmldesk.tween(self.w["a"], opacity=1, **bad)
        with self.assertRaises(ValueError):
            htmldesk.tween(self.w["a"], opacity=1, duration=-1)

    def test_replay_restarts(self):
        t = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 100), duration=1, easing="linear"))
        self.clock.at(0.5)
        self.clock.play(t)
        self.clock.at(0.25)
        self.assertEqual(self.val("b", "left"), "25px")
        self.clock.at(1)
        self.assertTrue(t.done)
        self.clock.play(t)
        self.assertFalse(t.done)
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "left"), "50px")


class ControlTest(Base):
    def test_cancel_keeps_values(self):
        done = []
        t = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 100), duration=1, easing="linear", on_finish=done.append))
        self.clock.at(0.5)
        t.cancel()
        self.clock.advance(5)
        self.assertEqual(self.val("b", "left"), "50px")
        self.assertEqual(done, [])
        self.assertFalse(t.done)

    def test_finish(self):
        done = []
        t = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 100), duration=1, on_finish=done.append))
        t.finish()
        self.assertEqual(self.val("b", "left"), "100px")
        self.assertTrue(t.done)
        self.assertEqual(done, [t])

    def test_take_over(self):
        old = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 100), opacity=(0, 1), duration=2, easing="linear"))
        self.clock.at(1)
        new = self.clock.play(htmldesk.tween(self.w["b"], left=(100, 0), duration=1, easing="linear"))
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "left"), "50px")  # the new one drives `left`
        self.assertEqual(self.val("b", "opacity"), "0.75")  # the old one still drives opacity

    def test_cancel_animations(self):
        a = self.clock.play(htmldesk.tween(self.w["a"], left=(0, 10), duration=5))
        b = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 10), duration=5))
        htmldesk.cancel_animations(self.w["a"])
        self.assertFalse(a.playing)
        self.assertTrue(b.playing)
        htmldesk.cancel_animations()
        self.assertFalse(b.playing)

    def test_cancel_group_by_element(self):
        g = self.clock.play(htmldesk.sequence(htmldesk.tween(self.w["a"], left=(0, 10)), htmldesk.tween(self.w["b"], left=(0, 10))))
        htmldesk.cancel_animations(self.w["b"])
        self.assertFalse(g.playing)

    def test_on_finish_errors_are_printed(self):
        def boom(node):
            raise RuntimeError("callback failed")

        t = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 1), duration=0.1, on_finish=boom))
        with self.assertLogs(level="ERROR") if False else unittest.mock.patch("traceback.print_exc") as pe:
            self.clock.at(0.1)
        self.assertTrue(pe.called)
        self.assertTrue(t.done)

    def test_error_in_a_frame_cancels_only_that_animation(self):
        w2 = page()
        bad = self.clock.play(htmldesk.tween(w2["b"], left=(0, 10), duration=5))
        good = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 10), duration=5, easing="linear"))
        w2["b"].remove(destroy=True)
        err = self.run_quietly(lambda: self.clock.at(1))
        self.assertIn("removed from the page", err)
        self.assertFalse(bad.playing)
        self.assertTrue(good.playing)
        self.assertEqual(self.val("b", "left"), "2px")

    def test_await_needs_play(self):
        t = htmldesk.tween(self.w["b"], left=(0, 1))
        with self.assertRaises(RuntimeError):
            t.__await__()

    def test_await(self):
        async def main():
            t = htmldesk.tween(self.w["b"], left=(0, 10), duration=0.1, easing="linear")
            self.clock.play(t)

            async def run_clock():
                for i in range(1, 5):
                    self.clock.at(i * 0.05)
                    await asyncio.sleep(0)

            asyncio.ensure_future(run_clock(), loop=asyncio.get_running_loop())
            first = await t
            second = await t  # already done
            c = htmldesk.tween(self.w["a"], left=(0, 10), duration=100)
            c.play()
            asyncio.get_running_loop().call_later(0.01, c.cancel)
            return first, second, await c

        from htmldesk import _aio

        self.assertEqual(_aio.loop().run_until_complete(main()), (True, True, False))

    def test_async_on_finish(self):
        seen = []

        async def after(node):
            seen.append("async")

        t = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 1), duration=0.1, on_finish=after))
        with unittest.mock.patch("htmldesk._aio.spawn") as spawn:
            self.clock.at(0.1)
        self.assertTrue(spawn.called)
        spawn.call_args[0][0].close()


class PresetTest(Base):
    def run_to_end(self, node):
        self.clock.play(node)
        self.clock.at(node.duration)
        self.assertTrue(node.done)

    def test_fades(self):
        self.run_to_end(htmldesk.fade_in(self.w["b"], play=False))
        self.assertEqual(self.val("b", "opacity"), "1")
        self.run_to_end(htmldesk.fade_out(self.w["b"], play=False))
        self.assertEqual(self.val("b", "opacity"), "0")

    def test_slide(self):
        node = htmldesk.slide_in(self.w["b"], "up", distance=30, play=False, easing="linear")
        self.clock.play(node)
        self.clock.at(0)
        self.assertEqual(self.val("b", "transform"), "translate(0px, -30px)")
        self.clock.at(node.duration)
        self.assertEqual(self.val("b", "transform"), "none")
        self.assertEqual(self.val("b", "opacity"), "1")
        self.run_to_end(htmldesk.slide_out(self.w["b"], "right", play=False))
        self.assertEqual(self.val("b", "transform"), "translate(40px, 0px)")
        self.assertEqual(self.val("b", "opacity"), "0")
        with self.assertRaises(ValueError):
            htmldesk.slide_in(self.w["b"], "sideways")

    def test_pop(self):
        self.run_to_end(htmldesk.pop(self.w["b"], play=False))
        self.assertEqual(self.val("b", "transform"), "none")
        self.assertEqual(self.val("b", "opacity"), "1")

    def test_shake_returns_home(self):
        node = htmldesk.shake(self.w["b"], play=False)
        self.clock.play(node)
        self.clock.at(node.duration * 0.2)
        self.assertNotEqual(self.val("b", "transform"), "none")
        self.clock.at(node.duration)
        self.assertEqual(self.val("b", "transform"), "none")
        self.assertAlmostEqual(node.duration, 0.4)

    def test_pulse(self):
        node = htmldesk.pulse(self.w["b"], scale=1.5, duration=1, play=False, easing="linear")
        self.assertEqual(node.duration, 1)
        self.clock.play(node)
        self.clock.at(0.5)
        self.assertEqual(self.val("b", "transform"), "scale(1.5, 1.5)")
        self.clock.at(1)
        self.assertEqual(self.val("b", "transform"), "none")

    def test_presets_play_by_default(self):
        node = htmldesk.fade_in(self.w["b"])
        self.assertTrue(node.playing)


class NativeTest(Base):
    """The engine is Rust: its easings must agree with the Python ones, and it runs on its own."""

    def test_easings_agree(self):
        funcs = dict(an.EASINGS)
        funcs["bezier"] = htmldesk.cubic_bezier(0.1, 0.7, 0.3, 1.0)
        funcs["steps"] = htmldesk.steps(4)
        funcs["steps_start"] = htmldesk.steps(3, "start")
        funcs["spring2"] = htmldesk.spring(0.3, 5)
        for name, f in funcs.items():
            for i in range(0, 101):
                t = i / 100
                self.assertAlmostEqual(_native._anim_ease(an._ease_spec(f), t), f(t), places=6, msg=f"{name} at {t}")

    def test_custom_easing_is_sampled(self):
        f = lambda t: t * t  # noqa: E731
        self.assertEqual(an._ease_spec(f)[0], "table")
        for t in (0.0, 0.3, 0.77, 1.0):
            self.assertAlmostEqual(_native._anim_ease(an._ease_spec(f), t), f(t), places=3)
        t = self.clock.play(htmldesk.tween(self.w["b"], left=(0, 100), duration=1, easing=f))
        self.clock.at(0.5)
        self.assertEqual(self.w["b"].style.get("left"), "25px")

    def test_call_runs_once_per_pass(self):
        hits = []
        node = htmldesk.sequence(htmldesk.call(lambda: hits.append(1)), htmldesk.wait(1), repeat=3)
        self.clock.play(node)
        for s in (0.0, 0.4, 0.9, 1.2, 1.9, 2.1, 2.9, 3.5):
            self.clock.at(s)
        self.assertEqual(len(hits), 3)
        self.assertTrue(node.done)

    def test_steps_without_python(self):
        before = _native._anim_steps()
        self.clock.play(htmldesk.tween(self.w["b"], left=(0, 10), duration=1))
        self.clock.at(0.2)
        self.assertEqual(_native._anim_steps(), before + 1)
        self.assertEqual(_native._anim_active(), 1)


class PublicApiTest(unittest.TestCase):
    def test_exports(self):
        for name in ("animate", "tween", "sequence", "parallel", "wait", "call", "fade_in", "fade_out", "slide_in",
                     "slide_out", "pop", "shake", "pulse", "cubic_bezier", "steps", "spring", "cancel_animations", "Animation"):
            self.assertIn(name, htmldesk.__all__)
            self.assertTrue(hasattr(htmldesk, name))


class DemoTest(Base):
    """examples/dev/phase6: every button of the demo runs and finishes."""

    def setUp(self):
        super().setUp()
        import importlib.util
        from pathlib import Path

        path = Path(__file__).resolve().parents[1] / "examples" / "dev" / "phase6" / "app.py"
        spec = importlib.util.spec_from_file_location("phase6_demo", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.demo = module.Demo()
        self.addCleanup(self.demo.close)

    def settle(self, seconds=3.0):
        for _ in range(10):  # a few steps so that sequences pass their callbacks in order
            self.clock.advance(seconds / 10)

    def test_presets(self):
        for button in self.demo.query_selector_all(".preset"):
            self.demo.preset(type("E", (), {"current_target": button})())
            self.settle()
            self.assertEqual(_native._anim_active(), 0, button.get_attribute("data-do"))

    def test_buttons(self):
        d = self.demo
        for handler in (d.morph, d.morph_back, d.colors, d.race, d.sequence_demo, d.stagger):
            handler(None)
            self.settle(6.0)
        self.assertEqual(d["status"].inner_text.startswith("stagger"), True)
        self.assertEqual(d["m-box"].style.get("left"), "24px")

    def test_race_ends_at_the_target(self):
        self.demo.race(None)
        self.settle()
        lefts = {name: self.demo[f"dot-{name}"].style.get("left") for name in ("linear", "ease", "ease_out_bounce", "spring")}
        self.assertEqual(len(set(lefts.values())), 1, lefts)

    def test_sequence_status(self):
        self.demo.sequence_demo(None)
        self.settle()
        self.assertEqual(self.demo["status"].inner_text, "sequence finished")

    def test_spinner_start_stop(self):
        self.demo.spin(None)
        self.assertTrue(self.demo.spinner.playing)
        self.settle(1.0)
        self.assertTrue(self.demo.spinner.playing)  # endless
        self.demo.spin(None)
        self.assertFalse(self.demo.spinner.playing)

    def test_long_cancel_and_finish(self):
        self.demo.long_start(None)
        self.clock._start = self.clock.now
        self.clock.at(2.5)
        self.demo.long_cancel(None)
        mid = self.demo["long"].style.get("left")
        self.assertFalse(self.demo.long.playing)
        self.clock.at(10)
        self.assertEqual(self.demo["long"].style.get("left"), mid)
        self.demo.long_start(None)
        self.demo.long_finish(None)
        self.assertTrue(self.demo.long.done)
        self.assertEqual(self.demo["status"].inner_text, "long animation finished")


import unittest.mock  # noqa: E402  (used above)

if __name__ == "__main__":
    unittest.main()
