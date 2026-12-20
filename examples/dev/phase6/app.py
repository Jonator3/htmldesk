"""Phase 6 demo: animate(), easings, sequences, parallel groups, presets, repeat, cancel.

    python examples/dev/phase6/app.py
"""

import math
from pathlib import Path

import htmldesk
from htmldesk import EventType, Window, on
from htmldesk.style import percent, pixel

HERE = Path(__file__).parent

RACE = ["linear", "ease", "ease_in", "ease_out", "ease_in_out", "ease_out_back", "ease_out_bounce", "spring"]


class Demo(Window):
    def __init__(self):
        super().__init__(HERE / "views", "index.html", title="Animations (phase 6)", width=960, height=820)
        lanes = "".join(
            f'<div class="lane"><span>{name}</span><div class="track"><div class="dot" id="dot-{name}"></div></div></div>'
            for name in RACE
        )
        self["lanes"].inner_html = lanes
        self.spinner = None
        self.long = None

    # --- presets -------------------------------------------------------------------------------
    @on(EventType.CLICK, selector=".preset")
    def preset(self, e):
        box = self["p-box"]
        name = e.current_target.get_attribute("data-do")
        htmldesk.cancel_animations(box)
        box.set_attribute("style", "")  # start from a clean box each time
        if name in ("fade_in", "slide_in", "pop"):
            getattr(htmldesk, name)(box)
        elif name == "fade_out":
            htmldesk.fade_out(box)
        elif name == "slide_out":
            htmldesk.slide_out(box, "right", distance=120)
        else:
            getattr(htmldesk, name)(box)

    # --- several properties --------------------------------------------------------------------
    @on(EventType.CLICK, "morph")
    def morph(self, e):
        htmldesk.animate(
            self["m-box"],
            left=(24, 200),
            width=(48, 120),
            border_radius=(8, 24),
            rotate=(0, 180),
            background_color=("#0969da", "#d1242f"),
            duration=0.8,
            easing="ease_in_out",
        )

    @on(EventType.CLICK, "morph-back")
    def morph_back(self, e):
        # one target value: every property starts from where the box is now
        htmldesk.animate(
            self["m-box"], left=24, width=48, border_radius=8, rotate=0, background_color="#0969da", duration=0.8, easing="ease_in_out"
        )

    @on(EventType.CLICK, "colors")
    def colors(self, e):
        htmldesk.animate(
            self["m-box"],
            background_color=("#1a7f37", "rgba(26, 127, 55, 0.25)"),
            duration=0.6,
            repeat=4,
            alternate=True,
            easing="linear",
        )

    # --- easing race ---------------------------------------------------------------------------
    @on(EventType.CLICK, "race")
    def race(self, e):
        dots = [self[f"dot-{name}"] for name in RACE]
        # stop at 92% of the track so the overshooting easings (back, spring) can be seen going past the target
        track = (self["lanes"].query_selector(".track").get_bounding_client_rect().width - 12) * 0.92
        htmldesk.parallel(
            *[htmldesk.tween(dot, left=(0, track), duration=1.5, easing=name) for dot, name in zip(dots, RACE)]
        ).play()

    # --- sequence, stagger, await --------------------------------------------------------------
    def say(self, text):
        self["status"].inner_text = text

    @on(EventType.CLICK, "seq")
    def sequence_demo(self, e):
        tiles = [self["t1"], self["t2"], self["t3"]]
        for tile in tiles:
            tile.set_attribute("style", "opacity: 0.15")
        htmldesk.sequence(
            htmldesk.call(lambda: self.say("tile 1")),
            htmldesk.tween(tiles[0], opacity=1, duration=0.3),
            htmldesk.wait(0.2),
            htmldesk.call(lambda: self.say("tiles 2 and 3 together")),
            htmldesk.parallel(
                htmldesk.tween(tiles[1], opacity=1, duration=0.3),
                htmldesk.tween(tiles[2], opacity=1, duration=0.6, easing="ease_out"),
            ),
            on_finish=lambda node: self.say("sequence finished"),
        ).play()

    @on(EventType.CLICK, "stagger")
    def stagger(self, e):
        tiles = [self["t1"], self["t2"], self["t3"]]
        htmldesk.cancel_animations()
        for tile in tiles:
            tile.set_attribute("style", "opacity: 0")
        self.say("stagger: each starts 0.15 s after the one before")
        htmldesk.animate(tiles, opacity=(0, 1), translate_y=(16, 0), duration=0.4, stagger=0.15, easing="ease_out")

    @on(EventType.CLICK, "await")
    async def await_demo(self, e):
        tile = self["t1"]
        self.say("awaiting the first animation ...")
        await htmldesk.animate(tile, scale=(1, 1.15), duration=0.25, alternate=True, repeat=2)
        self.say("... done; now the second one")
        finished = await htmldesk.animate(tile, rotate=(0, 360), duration=0.6)
        self.say(f"both finished (second returned {finished})")

    # --- repeat, cancel, finish ----------------------------------------------------------------
    @on(EventType.CLICK, "spin")
    def spin(self, e):
        if self.spinner is not None and self.spinner.playing:
            self.spinner.cancel()
            for dot in (self["s1"], self["s2"], self["s3"]):
                htmldesk.animate(dot, scale=1, translate_y=0, duration=0.15)
            return
        dots = [self["s1"], self["s2"], self["s3"]]
        self.spinner = htmldesk.tween(
            dots, scale=(1, 1.6), translate_y=(0, -6), duration=0.35, stagger=0.12, repeat=math.inf, alternate=True
        ).play()

    @on(EventType.CLICK, "long-start")
    def long_start(self, e):
        track = self["long"].parent_element.get_bounding_client_rect().width - 12
        self.long = htmldesk.animate(
            self["long"], left=(0, track), duration=5, easing="linear", on_finish=lambda a: self.say("long animation finished")
        )

    @on(EventType.CLICK, "long-cancel")
    def long_cancel(self, e):
        if self.long is not None:
            self.long.cancel()
            self.say("cancelled: the dot stays where it was")

    @on(EventType.CLICK, "long-finish")
    def long_finish(self, e):
        if self.long is not None and self.long.playing:
            self.long.finish()


if __name__ == "__main__":
    Demo()
    htmldesk.run()
