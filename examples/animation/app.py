"""Images and animation from Python.

    python examples/animation/app.py

Pictures are normal <img> elements from the views folder. Motion comes from Python:

* ``htmldesk.animate()`` (and ``tween``, ``sequence``, ``call``) change styles over time for you: the gallery
  fade, the rotating gear and the easing bar.
* A hand-written ``async`` loop is still the tool when every frame needs your own maths: the bouncing ball
  (gravity) and the sprite (a new ``src`` every 120 ms).

Guide: docs/animation-images.md and docs/animation.md
"""

import asyncio
import math
import time
from pathlib import Path

import htmldesk
from htmldesk import EventType, Window, animate, call, on, sequence, tween
from htmldesk.style import Style, pixel

HERE = Path(__file__).parent
FRAME = 1 / 60  # seconds between two steps of the hand-written loops


class Gallery(Window):
    def __init__(self):
        super().__init__(HERE / "views", "index.html", title="Animation and images", width=900, height=640)
        self.tasks = {}  # the hand-written loops, one per card: starting a new one stops the old
        self.gear = None

    def start(self, name, coro):
        """Run ``coro`` as the card's animation, replacing a running one."""
        self.stop(name)
        self.tasks[name] = htmldesk.create_task(coro)

    def stop(self, name):
        task = self.tasks.pop(name, None)
        if task is not None:
            task.cancel()

    def running(self, name):
        task = self.tasks.get(name)
        return task is not None and not task.done()

    def button_label(self, button, icon, text):
        self[button].inner_html = f"{htmldesk.icon(icon)} {text}"

    # --- gallery: set `src`, fade with opacity --------------------------------------------------
    @on(EventType.CLICK, selector=".thumb")
    def show_picture(self, e):
        name = e.current_target.get_attribute("data-pic")
        for thumb in self.query_selector_all(".thumb"):
            if thumb.get_attribute("data-pic") == name:   # (elements are compared by what they hold, not with `is`)
                thumb.class_list.add("selected")
            else:
                thumb.class_list.remove("selected")
        self.crossfade(name)

    def crossfade(self, name):
        """Fade out, swap the picture, fade in: one sequence. A click during a fade starts over from the
        picture's current opacity (the old sequence is cancelled first)."""
        big = self["big"]
        htmldesk.cancel_animations(big)

        def swap():
            big.set_attribute("src", f"img/{name}.png")
            self["caption"].inner_text = name

        sequence(
            tween(big, opacity=0, duration=0.15),
            call(swap),
            tween(big, opacity=1, duration=0.25),
        ).play()

    # --- bouncing ball: gravity needs the maths of every frame, so this stays a loop ---------------
    @on(EventType.CLICK, "ball-toggle")
    def toggle_ball(self, e):
        if self.running("ball"):
            self.stop("ball")
            self.button_label("ball-toggle", "play", "Start")
        else:
            self.button_label("ball-toggle", "stop", "Stop")
            self.start("ball", self.bounce_ball())

    async def bounce_ball(self):
        court, ball = self["court"], self["ball"]
        x, y, vx, vy = 20.0, 10.0, 1.0, 0.0
        last = time.perf_counter()
        while True:
            now = time.perf_counter()
            dt, last = now - last, now
            rect = court.get_bounding_client_rect()
            width, height = rect.width - 36, rect.height - 36
            scale = self["speed"].value
            speed = float(scale) if scale else 4.0
            vy += 900 * dt                      # gravity, pixels per second squared
            x += vx * speed * 60 * dt
            y += vy * dt
            if y >= height:                     # floor: bounce and lose some energy
                y, vy = height, -vy * 0.82
            if x <= 0 or x >= width:            # walls
                x, vx = min(max(x, 0), width), -vx
            ball.style = Style(left=pixel(x), top=pixel(y))
            await asyncio.sleep(FRAME)

    # --- sprite: change the image every 120 ms ---------------------------------------------------
    @on(EventType.CLICK, "coin-toggle")
    def toggle_coin(self, e):
        if self.running("coin"):
            self.stop("coin")
            self.button_label("coin-toggle", "play", "Spin")
        else:
            self.button_label("coin-toggle", "stop", "Stop")
            self.start("coin", self.spin_coin())

    async def spin_coin(self):
        frame = 0
        while True:
            frame = frame % 4 + 1
            self["coin"].set_attribute("src", f"img/coin-{frame}.svg")
            await asyncio.sleep(0.12)

    # --- rotation: one endless animation of the `rotate` transform part -----------------------------
    @on(EventType.CLICK, "gear-toggle")
    def toggle_gear(self, e):
        gear = self["gear"]
        if self.gear is not None and self.gear.playing:
            self.gear.cancel()
            self.button_label("gear-toggle", "refresh", "Rotate")
        else:
            self.button_label("gear-toggle", "stop", "Stop")
            # 4 seconds per turn, forever; a new start continues from angle 0
            self.gear = animate(gear, rotate=(0, 360), duration=4, easing="linear", repeat=math.inf)

    # --- a bar filled with the chosen easing ---------------------------------------------------------
    @on(EventType.CLICK, selector=".ease")
    def run_easing(self, e):
        name = e.current_target.get_attribute("data-ease")
        animate(self["bar-fill"], width=("0%", "100%"), duration=1.2, easing=name)


if __name__ == "__main__":
    Gallery()
    htmldesk.run()
