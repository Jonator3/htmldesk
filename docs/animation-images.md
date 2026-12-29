# Images and animation

> Animating style values has its own page: [Animations](animation.md) (`animate()`, easings, sequences). This page covers
> images, and the hand-written loops you still need when each frame is your own calculation.

Example: `python examples/animation/app.py` (four cards: a gallery with fades made by `sequence()`, a bouncing ball and a
sprite driven by loops, and a gear rotated and a bar filled with `animate()`). Its pictures are drawn by `examples/animation/make_assets.py` (needs Pillow).

## Images

```html
<img src="img/dawn.png" width="200">             <!-- relative to the view -->
<svg width="40" height="40"><circle cx="20" cy="20" r="18" fill="tomato"/></svg>   <!-- inline -->
<div style="background-image: url(img/dawn.png)"></div>
```

- Files load from the views folder only ([what loads from where](templates.md#what-loads-from-where)).
  PNG, JPEG, GIF, WebP and SVG are drawn; BMP is not.
- A moving GIF in an `<img>` plays in a loop and rests while out of sight. As a CSS background, or when its
  frames would need more than 128 MB of memory, it shows its first picture.
- Change a picture from Python by setting `src`, and size or fit with CSS (`object-fit: cover` works):

  ```python
  self["big"].set_attribute("src", "img/forest.png")
  ```
- SVG: a CSS `background-image` that is an SVG is drawn once and not tiled. `<img src="x.svg">` is the safest form.
- Not available: `<video>` and `<canvas>`: animate with the methods below.

## Animating

For fades, moves, growing bars, colours and rotation use [`animate()`](animation.md):

```python
htmldesk.animate(self["bar-fill"], width=("0%", "100%"), duration=1.2, easing="ease_out")
htmldesk.animate(self["gear"], rotate=(0, 360), duration=4, easing="linear", repeat=math.inf)
```

The gallery card of the example is one sequence: fade out, swap `src`, fade in.

```python
sequence(tween(big, opacity=0, duration=0.15), call(swap), tween(big, opacity=1, duration=0.25)).play()
```

## When the values come from your own maths

Handlers can be `async`, so a loop that changes the page and sleeps about 16 ms is a 60 frames-per-second
animation, and the window stays responsive. Use this when each frame needs a calculation (the example's bouncing
ball has gravity) or when the "animation" is a changing image (the sprite swaps `src` every 120 ms):

```python
async def bounce(self):
    last = time.perf_counter()
    while True:
        now = time.perf_counter()
        dt, last = now - last, now
        vy += 900 * dt                       # gravity
        y += vy * dt
        self["ball"].style = Style(left=pixel(x), top=pixel(y))
        await asyncio.sleep(1 / 60)

self.task = htmldesk.create_task(self.bounce())
```

Rules that make it work well:

- **Measure time, don't count frames.** Compute the value from `time.perf_counter()` (or the elapsed `dt`) so speed
  does not depend on the frame rate.
- **One task per animation.** `htmldesk.create_task()` returns an asyncio task; keep it and call `task.cancel()`
  before starting another one for the same element (the example's `start()` / `stop()` do this).
- **Change style, not layout, when you can.** `opacity` and `transform` are cheap. Setting `left`/`top`/`width`
  every frame relayouts the page, which is fine for a few elements.
- **Never block** inside the loop (`time.sleep`): use `await asyncio.sleep()`.
- Setting `el.style` replaces the whole inline style: put every property you change in one `Style`. (`animate()` merges
  with the existing style instead, so do not mix a loop and `animate()` on the same property.)
- Many changes in one callback cost one redraw (style and layout resolve once per frame).

## Limits

- Your own animation loops run on the UI thread, so a busy handler makes them stutter. `animate()` steps in the
  native window loop, but a handler that blocks the UI thread still stops the window loop and with it the animations.
- Timing is about 60 steps per second at best; the window redraws at its own pace.
- CSS `transition` and `@keyframes` work, but cost more than `animate()`
  ([details](html-css.md#transitions-and-animations)).

Next: [Animations](animation.md), [Development and testing](development.md).
