# Animations

`animate()` changes the style of an element over time: fade, slide, grow, recolour, rotate. You write one call in
Python; the page needs no JavaScript, no CSS `@keyframes` and no `transition`.

```python
import htmldesk
from htmldesk import animate

animate(self["card"], opacity=(0, 1), translate_y=(20, 0), duration=0.4, easing="ease_out")
```

Demo: `python examples/dev/phase6/app.py` (presets, several properties, an easing race, sequences, repeat and
cancel). The older [animation example](animation-images.md) uses it for fades and rotation.

## How it works

An animation is a small description: which element, which properties, from what to what, how long. Playing it
hands it to the animation engine, which is written in Rust. About 60 times a second, between the events, the
engine works out every animated value and writes it into the element's inline `style`. Properties you do not
animate are left alone.

- The engine runs in the window loop and needs no Python (and no GIL) to step: an animation keeps moving while a
  handler is busy in another thread, or while Python waits in `await`. Python is only called when something needs
  it: `on_finish`, `call()`, and `await`. A handler that blocks the GUI thread itself still blocks the window loop,
  and with it the animations.
- Time is measured with a clock, so a slow frame never makes the animation longer: it just shows fewer steps.
- The final value is always written exactly, even if the last frame was late.

## Starting one

| Call | What it does |
|---|---|
| `animate(element, **properties, duration=0.3, easing="ease", ...)` | describe and **play** at once; returns the animation |
| `tween(element, ...)` | same arguments, **not** played (to put in a sequence or group, or `.play()` later) |
| `sequence(a, b, c)` | one after the other (not played) |
| `parallel(a, b, c)` | all at once; ends with the longest (not played) |
| `wait(seconds)` | a pause inside a sequence |
| `call(function)` | call `function()` at this point of a sequence (sync or `async def`) |

Arguments of `animate()` / `tween()`:

| Argument | Meaning |
|---|---|
| `element` | an element, or a **list** of elements (they all animate; see `stagger`) |
| property names | CSS properties in `snake_case`, each `(from, to)` or one target value |
| `duration` | seconds of one pass (default 0.3) |
| `easing` | a name, a function `f(t)`, or a `(x1, y1, x2, y2)` cubic-bezier (default `"ease"`) |
| `delay` | seconds to wait before it starts |
| `repeat` | number of passes; `math.inf` repeats until you cancel it |
| `alternate` | `True`: every second pass runs backwards (a pulse, a loader) |
| `stagger` | with a list of elements: each starts this many seconds after the one before |
| `on_finish` | `fn(animation)` called when it ends normally (sync or `async def`) |

`sequence()` and `parallel()` take `delay`, `repeat`, `alternate` and `on_finish` too.

## Values

```python
animate(el, opacity=(0, 1))                      # numbers
animate(el, width=(0, 300))                      # a plain number on a length property means pixels
animate(el, height=("10%", "50%"))               # or write the unit: both ends need the same one
animate(el, left=(pixel(0), pixel(200)))         # Quantity values from htmldesk.style work
animate(el, background_color=("#0969da", "#d1242f"))
animate(el, color=("rgb(0, 0, 0)", "rgba(0, 0, 0, 0.3)"))
animate(el, opacity=0)                           # one value: start from where the element is now
```

- **Numbers and lengths**: `0.5`, `"12px"`, `"50%"`. Plain numbers are pixels for `left`, `top`, `width`, `height`,
  `margin`, `padding`, `border_radius`, `font_size`, `gap` and similar; for `opacity` and other properties they
  stay plain numbers. Mixed units (`px` to `%`) raise `ValueError`; `calc()` and `var(--x)` cannot be animated.
- **Colours**: `#rgb`, `#rrggbb`, `#rrggbbaa`, `rgb()`/`rgba()` (comma or space syntax) and a few names
  (`red`, `white`, `transparent`, ...). They are blended in sRGB, alpha included.
- **A single value** starts from the element's *inline* style (what `element.style` shows). `opacity` starts from 1
  when nothing is set. If the value only comes from a stylesheet Python cannot know it: write `(from, to)`.
  A tween inside a sequence starts from where the tween before it ended.
- Values are checked when you create the animation: a typo in a property name or an unblendable `(from, to)` raises
  `ValueError` right there. A mix of units found only when the start is read from the element (`width="50%"` on
  an element with `width: 10px`) ends that animation with a printed error when it begins.

### Transform parts

`transform` is built from separate parts so that they can be animated on their own and at the same time:

| Part | Unit | Neutral |
|---|---|---|
| `translate_x`, `translate_y` | pixels | 0 |
| `rotate` | degrees (`"0.5turn"` also works) | 0 |
| `scale` (both axes), `scale_x`, `scale_y` | plain number | 1 |

```python
animate(card, translate_x=(0, 120), rotate=(0, 45), scale=(1, 1.2), duration=0.5)
```

The engine writes them as `translate(...) rotate(...) scale(...)` into `transform` and reads that format back, so
a later animation of `rotate` keeps the `translate_x` an earlier one left behind. Do not set `transform` by hand on an
element you animate this way (animating `transform` itself is refused).

## Easings

`"linear"`, `"ease"`, `"ease_in"`, `"ease_out"`, `"ease_in_out"` (the CSS curves), `"ease_in_cubic"`,
`"ease_out_cubic"`, `"ease_in_out_cubic"`, `"ease_out_back"` (overshoots a little), `"ease_out_bounce"`,
`"ease_out_elastic"` and `"spring"`. The dictionary is `htmldesk.animation.EASINGS`; names accept `-` instead of `_`.

Make your own:

```python
from htmldesk import cubic_bezier, steps, spring

animate(el, left=(0, 200), easing=cubic_bezier(0.2, 0.9, 0.3, 1.0))
animate(el, left=(0, 200), easing=steps(8))               # eight jumps
animate(el, scale=(0.5, 1), easing=spring(damping=0.3))   # lower damping swings longer
animate(el, left=(0, 200), easing=lambda t: t * t)        # any function with f(0) = 0 and f(1) = 1
```

## Controlling an animation

```python
a = animate(el, left=(0, 400), duration=5)

a.playing       # True while it runs
a.done          # True once it finished normally (not after cancel())
a.cancel()      # stop where it is; the values stay
a.finish()      # jump to the end now (runs on_finish); not for endless animations
a.play()        # start again from the beginning (also restarts a running one)
await a         # inside an async handler: wait for the end; True if finished, False if cancelled
htmldesk.cancel_animations(el)   # cancel everything that touches this element (no argument: everything)
```

Every animation (`animate()`, `tween()`, `sequence()`, `parallel()`, `wait()`, `call()`) is an `htmldesk.Animation`, so `isinstance(x, htmldesk.Animation)` works and the calls above are the same for all of them.

`a.duration` is the whole time in seconds including delay and repeats (`math.inf` for an endless one).

**One owner per property.** Starting an animation of a property that another animation is moving takes it over:
the new one drives it, and the old one carries on with its *other* properties. So a button that starts
`animate(el, left=100)` can be pressed again halfway and the box turns around smoothly from where it is.

## Sequences and groups

```python
def ready():
    self["status"].inner_text = "ready"

intro = htmldesk.sequence(
    htmldesk.tween(self["title"], opacity=(0, 1), duration=0.4),
    htmldesk.wait(0.1),
    htmldesk.parallel(
        htmldesk.tween(self["a"], translate_y=(20, 0)),
        htmldesk.tween(self["b"], translate_y=(20, 0), delay=0.1),
    ),
    htmldesk.call(ready),
    on_finish=lambda node: print("intro done"),
)
intro.play()
await intro
```

- Items are `tween()`, `wait()`, `call()` or other groups. An item belongs to one group and cannot be played alone.
- Endless animations (`repeat=math.inf`) cannot be inside a group.
- `call()` runs once per pass of its group (a `sequence(..., repeat=3)` with a `call()` calls it three times).
- A list of elements with `stagger` makes a `parallel` of delayed tweens:
  `animate(items, opacity=(0, 1), translate_y=(16, 0), stagger=0.1)`.

## Presets

Each plays at once and returns the animation; pass `play=False` to get it unplayed (for a sequence). All take
`duration`, `easing` and the usual extras.

| Preset | Effect |
|---|---|
| `fade_in(el)` / `fade_out(el)` | opacity 0 to 1 / 1 to 0 |
| `slide_in(el, "left", distance=40)` | slide in from `"left"`, `"right"`, `"up"` or `"down"` while fading in |
| `slide_out(el, "right", distance=40)` | slide away while fading out |
| `pop(el, from_scale=0.7)` | grow with a small overshoot while fading in |
| `shake(el, distance=8, count=4)` | shake sideways and end where it started |
| `pulse(el, scale=1.12, times=1)` | grow and shrink back |

## When to write your own loop

`animate()` is for tweens: from one value to another. If every frame needs your own calculation (gravity, a
game, following the mouse), write an `async def` loop that measures the time and sets the style each frame, as in
the bouncing ball of [the animation example](animation-images.md#when-the-values-come-from-your-own-maths).
You can mix both: a loop for the physics, `animate()` for the fades around it.

## Your own easing function

A function you pass as `easing` is called when the animation is created, 129 times (at `t = 0, 1/128, ... 1`), and
the engine interpolates between those samples while it runs. So it must be a plain function of `t`: it must not
depend on anything that changes later. Named easings, `cubic_bezier()`, `steps()` and `spring()` are computed
exactly in Rust.

## Limits

- The engine steps about 60 times a second, as fast as the window can draw. Drawing, not the engine, is the limit:
  a large window on the CPU renderer or a debug build can draw fewer frames (the animation then shows fewer steps,
  but takes the same time).
- Only inline styles are read and written. The element's `style` attribute is changed every frame, so an animated
  property wins over a stylesheet rule and over `element.style = ...` assigned during the animation.
- No pause/resume, no animating `calc()`, `var()`, gradients, shadows or `transform` strings.
- CSS `transition` and `@keyframes` work next to it, but cost more
  ([details](html-css.md#transitions-and-animations)).
- An element that is removed from the page while it animates ends that animation with a printed error.

Next: [Images and animation](animation-images.md), [Elements and styles](elements.md).
