"""Animations from Python: ``animate()``, easings, sequences, parallel groups and presets.

::

    import htmldesk
    from htmldesk import animate, sequence, parallel, wait

    animate(window["card"], opacity=(0, 1), translate_y=(20, 0), duration=0.4)   # plays at once

    intro = sequence(
        htmldesk.tween(window["title"], opacity=(0, 1)),
        wait(0.1),
        parallel(htmldesk.tween(window["a"], scale=(0.8, 1)), htmldesk.tween(window["b"], scale=(0.8, 1))),
    )
    intro.play()
    await intro                         # inside an async handler: waits until it has finished

How it works: an animation is a small description (which element, which properties, from what to
what, how long). Playing it adds it to one engine that runs on the GUI thread, about 60 times a
second, between the events. Each frame the engine works out the value of every animated property
and writes it into the element's inline ``style``, so there is nothing to install and nothing
to import in the page. Properties that are not animated are left as they are.

Values (what ``opacity=(0, 1)`` and friends accept):

* numbers and lengths: ``0.5``, ``"12px"``, ``pixel(12)``, ``"50%"``. A plain number for a length
  property (``left``, ``width``, ``padding``, ``font_size`` ...) means pixels. Both ends need the same unit.
* colours: ``"#d1242f"``, ``"#fff"``, ``"rgb(10, 20, 30)"``, ``"rgba(10 20 30 / 0.5)"`` and basic names.
  They are blended in sRGB.
* transform parts: ``translate_x``, ``translate_y`` (pixels), ``scale``, ``scale_x``, ``scale_y``,
  ``rotate`` (degrees). They are combined into one ``transform`` and can be animated separately.
* a single value instead of ``(from, to)`` starts from the element's current *inline* style (``opacity``
  starts from 1 and transform parts from their neutral value when nothing is set). Values that only come
  from a stylesheet are not known to Python: give ``(from, to)`` for those.
"""

import inspect
import itertools
import math
import re
import sys
import traceback
from typing import Any

from . import _aio, _native
from .style import Style, _num

__all__ = [
    "Animation",
    "EASINGS",
    "animate",
    "call",
    "cancel_animations",
    "cubic_bezier",
    "fade_in",
    "fade_out",
    "parallel",
    "pop",
    "pulse",
    "sequence",
    "shake",
    "slide_in",
    "slide_out",
    "spring",
    "steps",
    "tween",
    "wait",
]



# ---------------------------------------------------------------------------------------------
# Easings: f(t) for t in 0..1 (0 -> 0, 1 -> 1; some overshoot in between)
# ---------------------------------------------------------------------------------------------


def cubic_bezier(x1, y1, x2, y2):
    """An easing from a CSS ``cubic-bezier(x1, y1, x2, y2)`` curve (``x1`` and ``x2`` between 0 and 1)."""
    if not (0 <= x1 <= 1 and 0 <= x2 <= 1):
        raise ValueError("cubic_bezier: x1 and x2 must be between 0 and 1")

    def coord(t, a, b):  # one coordinate of the curve at parameter t
        return 3 * a * t * (1 - t) ** 2 + 3 * b * t * t * (1 - t) + t**3

    def slope(t, a, b):
        return 3 * a * (1 - t) ** 2 + 6 * (b - a) * t * (1 - t) + 3 * (1 - b) * t * t

    def ease(x):
        if x <= 0:
            return 0.0
        if x >= 1:
            return 1.0
        t = x
        for _ in range(8):  # Newton's method
            error = coord(t, x1, x2) - x
            if abs(error) < 1e-6:
                return coord(t, y1, y2)
            d = slope(t, x1, x2)
            if abs(d) < 1e-6:
                break
            t -= error / d
        low, high, t = 0.0, 1.0, x  # bisection as the fallback
        for _ in range(40):
            error = coord(t, x1, x2) - x
            if abs(error) < 1e-6:
                break
            if error > 0:
                high = t
            else:
                low = t
            t = (low + high) / 2
        return coord(t, y1, y2)

    ease._spec = ("bezier", float(x1), float(y1), float(x2), float(y2))
    return ease


def steps(count, jump="end"):
    """A stepped easing: the value jumps ``count`` times (``jump`` is ``"end"`` or ``"start"``)."""
    if not isinstance(count, int) or count < 1:
        raise ValueError("steps: count must be a whole number of at least 1")
    if jump not in ("end", "start"):
        raise ValueError('steps: jump must be "end" or "start"')

    def ease(t):
        if t >= 1:
            return 1.0
        if t <= 0:
            return 0.0
        n = math.floor(t * count) + (1 if jump == "start" else 0)
        return min(n / count, 1.0)

    ease._spec = ("steps", count, jump == "start")
    return ease


def spring(damping=0.45, bounces=3):
    """A springy easing that overshoots the target and settles. Lower ``damping`` swings longer."""
    if damping <= 0:
        raise ValueError("spring: damping must be above 0")
    decay = 3.0 / damping
    omega = bounces * math.pi

    def ease(t):
        if t <= 0:
            return 0.0
        if t >= 1:
            return 1.0
        return 1 - math.exp(-decay * t) * math.cos(omega * t)

    ease._spec = ("spring", decay, omega)
    return ease


def _bounce(t):
    n, d = 7.5625, 2.75
    if t < 1 / d:
        return n * t * t
    if t < 2 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    if t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    t -= 2.625 / d
    return n * t * t + 0.984375


def _back(t):
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def _elastic(t):
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    return 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * math.pi) / 3) + 1


#: The named easings. ``"ease"``, ``"ease_in"``, ``"ease_out"`` and ``"ease_in_out"`` are the CSS ones.
EASINGS = {
    "linear": lambda t: t,
    "ease": cubic_bezier(0.25, 0.1, 0.25, 1.0),
    "ease_in": cubic_bezier(0.42, 0.0, 1.0, 1.0),
    "ease_out": cubic_bezier(0.0, 0.0, 0.58, 1.0),
    "ease_in_out": cubic_bezier(0.42, 0.0, 0.58, 1.0),
    "ease_in_cubic": lambda t: t**3,
    "ease_out_cubic": lambda t: 1 - (1 - t) ** 3,
    "ease_in_out_cubic": lambda t: 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2,
    "ease_out_back": _back,
    "ease_out_bounce": _bounce,
    "ease_out_elastic": _elastic,
    "spring": spring(),
}


for _name, _function in EASINGS.items():
    _function._spec = ("named", _name)


def _ease_spec(function):
    """What the native engine needs to run an easing: a description it knows, or 129 samples of ``function``
    (so a function of your own is sampled when the animation is created and must not depend on outside state)."""
    spec = getattr(function, "_spec", None)
    if spec is not None:
        return spec
    return ("table", [float(function(i / 128)) for i in range(129)])


def _easing(spec):
    """A function f(t) from a name, a function, or a 4-tuple (a cubic-bezier)."""
    if callable(spec):
        return spec
    if isinstance(spec, str):
        name = spec.strip().lower().replace("-", "_")
        if name not in EASINGS:
            raise ValueError(f"unknown easing {spec!r}; known: {', '.join(EASINGS)}")
        return EASINGS[name]
    if isinstance(spec, (tuple, list)) and len(spec) == 4:
        return cubic_bezier(*spec)
    raise TypeError("an easing is a name, a function f(t), or a (x1, y1, x2, y2) tuple")


# ---------------------------------------------------------------------------------------------
# Values: numbers with units, colours, transform parts
# ---------------------------------------------------------------------------------------------

_NUMBER = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([a-zA-Z%]*)\s*$")

#: Properties where a plain number means pixels.
_LENGTH_PROPS = {
    "left", "right", "top", "bottom", "width", "height", "min-width", "max-width", "min-height", "max-height",
    "margin", "margin-left", "margin-right", "margin-top", "margin-bottom",
    "padding", "padding-left", "padding-right", "padding-top", "padding-bottom",
    "border-width", "border-radius", "font-size", "gap", "row-gap", "column-gap", "letter-spacing",
    "outline-width", "outline-offset", "flex-basis",
}  # fmt: skip

#: Transform parts: name -> (neutral value, unit written to CSS)
_PARTS = {
    "translate_x": (0.0, "px"),
    "translate_y": (0.0, "px"),
    "rotate": (0.0, "deg"),
    "scale": (1.0, ""),  # both axes at once
    "scale_x": (1.0, ""),
    "scale_y": (1.0, ""),
}

_COLOR_NAMES = {
    "transparent": (0, 0, 0, 0.0), "black": (0, 0, 0, 1.0), "white": (255, 255, 255, 1.0),
    "red": (255, 0, 0, 1.0), "green": (0, 128, 0, 1.0), "blue": (0, 0, 255, 1.0),
    "yellow": (255, 255, 0, 1.0), "orange": (255, 165, 0, 1.0), "purple": (128, 0, 128, 1.0),
    "gray": (128, 128, 128, 1.0), "grey": (128, 128, 128, 1.0), "cyan": (0, 255, 255, 1.0),
    "magenta": (255, 0, 255, 1.0), "pink": (255, 192, 203, 1.0), "brown": (165, 42, 42, 1.0),
}  # fmt: skip

_RGB = re.compile(r"^rgba?\(\s*(.+?)\s*\)$", re.I)


def _parse_color(text):
    """``(r, g, b, a)`` (0-255, alpha 0-1) from CSS colour text, or ``None`` if it is not one."""
    text = text.strip().lower()
    if text in _COLOR_NAMES:
        return _COLOR_NAMES[text]
    if text.startswith("#"):
        digits = text[1:]
        if not re.fullmatch(r"[0-9a-f]+", digits) or len(digits) not in (3, 4, 6, 8):
            return None
        if len(digits) in (3, 4):
            digits = "".join(c * 2 for c in digits)
        r, g, b = (int(digits[i : i + 2], 16) for i in (0, 2, 4))
        a = int(digits[6:8], 16) / 255 if len(digits) == 8 else 1.0
        return (r, g, b, a)
    m = _RGB.match(text)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m.group(1)) if p]
        if len(parts) not in (3, 4):
            return None
        try:
            r, g, b = (float(p[:-1]) * 2.55 if p.endswith("%") else float(p) for p in parts[:3])
            a = 1.0
            if len(parts) == 4:
                a = float(parts[3][:-1]) / 100 if parts[3].endswith("%") else float(parts[3])
        except ValueError:
            return None
        return (r, g, b, a)
    return None


def _format_color(rgba):
    r, g, b, a = rgba
    r, g, b = (max(0, min(255, round(c))) for c in (r, g, b))
    a = max(0.0, min(1.0, a))
    if a >= 0.9995:
        return f"rgb({r}, {g}, {b})"
    return f"rgba({r}, {g}, {b}, {_num(round(a, 4))})"


class _Value:
    """One end of an animation: a number with a unit, or a colour."""

    __slots__ = ("kind", "number", "unit", "color")

    def __init__(self, kind, number=0.0, unit="", color=None):
        self.kind, self.number, self.unit, self.color = kind, number, unit, color

    @classmethod
    def parse(cls, value, prop):
        """The value of ``prop`` written as a number, a ``Quantity`` or a string."""
        if isinstance(value, bool):
            raise TypeError(f"animate {prop}: {value!r} is not a value")
        if isinstance(value, (int, float)):
            unit = "px" if prop in _LENGTH_PROPS else ""
            return cls("num", float(value), unit)
        text = str(value).strip()
        m = _NUMBER.match(text)
        if m:
            return cls("num", float(m.group(1)), m.group(2).lower())
        color = _parse_color(text)
        if color is not None:
            return cls("color", color=color)
        raise ValueError(
            f"animate {prop}: cannot blend {text!r}; use a number with a unit, or a colour (#rrggbb, rgb(...))"
        )

    def text(self):
        if self.kind == "color":
            return _format_color(self.color)
        return f"{_num(self.number)}{self.unit}"


def _match_units(a, b, prop):
    """Make both ends use the same unit (a bare ``0`` takes the other's unit)."""
    if a.kind == "num" and b.kind == "num" and a.unit != b.unit:
        if a.number == 0 and not a.unit:
            a.unit = b.unit
        elif b.number == 0 and not b.unit:
            b.unit = a.unit
        else:
            raise ValueError(f"animate {prop}: cannot blend {a.unit or 'a plain number'} with {b.unit or 'a plain number'}")


def _part_value(value, name):
    """A transform part as a plain number (translate in px, rotate in deg)."""
    v = _Value.parse(value, name)
    if v.kind != "num":
        raise ValueError(f"animate {name}: expects a number")
    unit = _PARTS[name][1]
    if v.unit in ("", unit):
        return v.number
    if name == "rotate" and v.unit == "turn":
        return v.number * 360
    raise ValueError(f"animate {name}: use a plain number or {unit or 'no unit'} (got {v.unit})")


# ---------------------------------------------------------------------------------------------
# The engine lives in Rust (src/anim.rs). This module describes animations as plain tuples and
# hands them over; the window loop then steps them without the GIL and calls `_poll` for events.
# ---------------------------------------------------------------------------------------------

_ids = itertools.count(1)
_runs: dict[int, Any] = {}  # run id -> the playing top-level animation


def _poll():
    """Deliver what the native engine reports: finished animations, ``call()`` nodes, errors.

    The window loop calls this after a step that produced events; tests call it after ``_anim_step``.
    """
    for event in _native._anim_take_events():
        node = _runs.get(event[1])
        if node is None:
            continue  # cancelled meanwhile
        kind = event[0]
        if kind == "call":
            node._calls[event[2]]._fire()
        elif kind == "finished":
            node._end(finished=True)
        else:  # "error": the animation stopped; the others go on
            print(f"htmldesk: animation stopped: {event[2]}", file=sys.stderr)
            node._end(finished=False)


def _clear():
    """Forget every animation (the window loop has ended)."""
    _native._anim_clear()
    _runs.clear()


# ---------------------------------------------------------------------------------------------
# Animation nodes
# ---------------------------------------------------------------------------------------------


class Animation:
    """Base class of everything that can play: a tween, a sequence, a parallel group, a wait.

    ``play()`` starts it (and returns it); ``cancel()`` stops it where it is; ``finish()`` jumps to the end;
    ``done`` / ``playing`` say where it is; ``await animation`` waits for the end and gives ``True`` if it
    finished and ``False`` if it was cancelled. ``on_finish(animation)`` may be a function or an ``async def``.
    ``duration`` is the whole time in seconds (``inf`` for an endless repeat), delay and repeats included.
    """

    def __init__(self, delay=0.0, repeat=1, alternate=False, on_finish=None):
        if delay < 0:
            raise ValueError("delay must not be negative")
        if repeat != math.inf and (not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1):
            raise ValueError("repeat must be a whole number of at least 1, or math.inf")
        if on_finish is not None and not callable(on_finish):
            raise TypeError("on_finish must be callable")
        self.delay = float(delay)
        self.repeat = repeat
        self.alternate = bool(alternate)
        self.on_finish = on_finish
        self._id = None
        self._playing = False
        self._done = False
        self._future = None
        self._calls = []
        self._attached = False  # part of a sequence or parallel group

    # --- to implement ---
    def _length(self):
        """Seconds of one pass."""
        raise NotImplementedError

    def _compile(self, calls):
        """This animation as the tuple the native engine takes. ``calls`` collects the ``call()`` nodes."""
        raise NotImplementedError

    def _elements(self):
        return set()

    def _timing(self):
        return (self.delay, float(self.repeat), self.alternate)

    # --- time ---
    @property
    def duration(self):
        length = self._length()
        return self.delay + (math.inf if self.repeat == math.inf else length * self.repeat)

    # --- control ---
    @property
    def playing(self):
        return self._playing

    @property
    def done(self):
        """True after it has finished (not after it was cancelled)."""
        return self._done

    def play(self):
        """Start from the beginning (restarts it when it is already playing). Returns ``self``."""
        if self._attached:
            raise RuntimeError("this animation is part of a sequence or parallel group: play the group")
        if self._playing:
            self._release()
        calls = []
        spec = self._compile(calls)
        run_id = next(_ids)
        _native._anim_play(run_id, spec)  # raises ValueError / TypeError for a bad description
        self._calls = calls
        self._id = run_id
        _runs[run_id] = self
        self._done = False
        self._future = None
        self._playing = True
        return self

    def cancel(self):
        """Stop where it is. The values it wrote stay."""
        if self._playing:
            self._end(finished=False)

    def finish(self):
        """Jump to the end now (the final values are written and ``on_finish`` runs)."""
        if not self._playing:
            return
        if self.duration == math.inf:
            raise RuntimeError("an animation that repeats forever has no end; use cancel()")
        _native._anim_finish(self._id)
        _poll()

    def _release(self):
        if self._id is not None:
            _native._anim_cancel(self._id)
            _runs.pop(self._id, None)

    def _end(self, finished):
        if not self._playing:
            return
        self._playing = False
        self._done = finished
        self._release()
        if self._future is not None and not self._future.done():
            self._future.set_result(finished)
        if finished and self.on_finish is not None:
            try:
                result = self.on_finish(self)
                if inspect.iscoroutine(result):
                    _aio.spawn(result)
            except Exception:
                traceback.print_exc()

    def __await__(self):
        if self._done:
            return _immediate(True)
        if not self._playing:
            raise RuntimeError("this animation is not playing: call play() first")
        if self._future is None:
            self._future = _aio.loop().create_future()
        return self._future.__await__()

    def __repr__(self):
        state = "playing" if self._playing else ("done" if self._done else "idle")
        return f"<{type(self).__name__} {self.duration:g}s {state}>"


def _immediate(value):
    return value
    yield  # pragma: no cover  (makes this a generator: the result of __await__)


def _encode(value):
    """A ``_Value`` as the native engine takes it."""
    if value.kind == "color":
        return tuple(float(c) for c in value.color)
    return (value.number, value.unit)


class Tween(Animation):
    """Animate properties of one element. Use :func:`tween` or :func:`animate`."""

    def __init__(self, element, properties, duration=0.3, easing="ease", **kwargs):
        super().__init__(**kwargs)
        if duration < 0:
            raise ValueError("duration must not be negative")
        if not properties:
            raise ValueError("give at least one property to animate, for example opacity=(0, 1)")
        self.element = element
        self.duration_one = float(duration)
        self.ease = _easing(easing)
        self._ease_spec = _ease_spec(self.ease)
        self._spec = {}
        for name, value in properties.items():
            css = name.replace("_", "-") if name not in _PARTS else name
            if css.startswith("--"):
                raise ValueError(f"animate {name}: custom properties cannot be animated")
            if isinstance(value, (tuple, list)):
                if len(value) != 2:
                    raise ValueError(f"animate {name}: give (from, to) or a single target value")
                self._spec[css] = (value[0], value[1])
            else:
                self._spec[css] = (None, value)
        if "transform" in self._spec:
            raise ValueError("animate transform with translate_x, translate_y, scale, scale_x, scale_y, rotate")
        self._props = []  # what the native engine gets; built here so that mistakes raise now
        for css, (start, end) in self._spec.items():
            if css in _PARTS:
                to = _part_value(end, css)
                frm = None if start is None else _part_value(start, css)
                self._props.append((css, 2, frm, to))
                continue
            for side in (end, start):
                if side is not None:
                    try:
                        Style().set(css, _Value.parse(side, css).text()).validate()  # a typo fails here
                    except AttributeError as error:
                        raise ValueError(f"animate {css}: {error}") from None
            to = _Value.parse(end, css)
            frm = None if start is None else _Value.parse(start, css)
            if frm is not None:
                if frm.kind != to.kind:
                    raise ValueError(f"animate {css}: cannot blend a number with a colour")
                _match_units(frm, to, css)
            self._props.append((css, 1 if to.kind == "color" else 0, None if frm is None else _encode(frm), _encode(to)))

    def _length(self):
        return self.duration_one

    def _elements(self):
        return {self.element}

    def _compile(self, calls):
        return ("tween", self.element, self.duration_one, self._ease_spec, list(self._props), *self._timing())


class _Group(Animation):
    def __init__(self, children, **kwargs):
        super().__init__(**kwargs)
        self.children = []
        for child in children:
            if not isinstance(child, Animation):
                raise TypeError(f"{type(self).__name__.lower()}() takes animations, not {type(child).__name__}")
            if child._attached or child._playing:
                raise ValueError("an animation can be in one group only, and not while it plays")
            if child.duration == math.inf:
                raise ValueError("an animation that repeats forever cannot be part of a group")
            child._attached = True
            self.children.append(child)

    def _elements(self):
        out = set()
        for child in self.children:
            out |= child._elements()
        return out

    def _compile(self, calls):
        return (self._kind, [child._compile(calls) for child in self.children], *self._timing())


class _Sequence(_Group):
    _kind = "seq"

    def _length(self):
        return sum(c.duration for c in self.children)


class _Parallel(_Group):
    _kind = "par"

    def _length(self):
        return max((c.duration for c in self.children), default=0.0)


class _Wait(Animation):
    def __init__(self, seconds, **kwargs):
        super().__init__(**kwargs)
        if seconds < 0:
            raise ValueError("wait: seconds must not be negative")
        self.seconds = float(seconds)

    def _length(self):
        return self.seconds

    def _compile(self, calls):
        return ("wait", self.seconds, *self._timing())


class _Call(Animation):
    def __init__(self, function, **kwargs):
        super().__init__(**kwargs)
        if not callable(function):
            raise TypeError("call() needs a function")
        self.function = function

    def _length(self):
        return 0.0

    def _compile(self, calls):
        calls.append(self)
        return ("call", len(calls) - 1, *self._timing())

    def _fire(self):
        try:
            result = self.function()
            if inspect.iscoroutine(result):
                _aio.spawn(result)
        except Exception:
            traceback.print_exc()


# ---------------------------------------------------------------------------------------------
# ---------------------------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------------------------


def _is_elements(target):
    return not hasattr(target, "get_attribute") and hasattr(target, "__iter__") and not isinstance(target, str)


def tween(element, *, duration=0.3, easing="ease", delay=0.0, repeat=1, alternate=False, on_finish=None, stagger=0.0, **properties):
    """Describe an animation without playing it (for :func:`sequence` and :func:`parallel`).

    ``properties`` are CSS properties in snake_case (``opacity``, ``background_color``, ``left`` ...) and the
    transform parts (``translate_x``, ``translate_y``, ``scale``, ``scale_x``, ``scale_y``, ``rotate``), each
    ``(from, to)`` or one target value. ``element`` may also be a list of elements: they all animate, each
    starting ``stagger`` seconds after the one before. ``easing`` is a name from ``EASINGS``, a function
    ``f(t)`` or a ``(x1, y1, x2, y2)`` cubic-bezier. ``repeat`` counts passes (``math.inf`` = forever);
    ``alternate=True`` plays every second pass backwards.
    """
    if _is_elements(element):
        elements = list(element)
        if not elements:
            raise ValueError("tween: the list of elements is empty")
        kids = [
            Tween(el, properties, duration=duration, easing=easing, delay=i * stagger)
            for i, el in enumerate(elements)
        ]
        return _Parallel(kids, delay=delay, repeat=repeat, alternate=alternate, on_finish=on_finish)
    return Tween(
        element, properties, duration=duration, easing=easing, delay=delay, repeat=repeat, alternate=alternate, on_finish=on_finish
    )


def animate(element, *, duration=0.3, easing="ease", delay=0.0, repeat=1, alternate=False, on_finish=None, stagger=0.0, **properties):
    """Animate properties of an element (or a list of elements) and start at once; returns the animation.

        animate(window["card"], opacity=(0, 1), translate_y=(20, 0), duration=0.4, easing="ease_out")
        await animate(window["bar"], width=(0, 300))       # in an async handler: waits for the end

    See :func:`tween` for the arguments. Starting a new animation of a property that is already being
    animated takes it over from the old one (the old one carries on with its other properties).
    """
    return tween(
        element,
        duration=duration,
        easing=easing,
        delay=delay,
        repeat=repeat,
        alternate=alternate,
        on_finish=on_finish,
        stagger=stagger,
        **properties,
    ).play()


def sequence(*animations, delay=0.0, repeat=1, alternate=False, on_finish=None):
    """One after the other. Takes :func:`tween`, :func:`wait`, :func:`call`, other groups. Not started."""
    return _Sequence(animations, delay=delay, repeat=repeat, alternate=alternate, on_finish=on_finish)


def parallel(*animations, delay=0.0, repeat=1, alternate=False, on_finish=None):
    """All at the same time (it ends with the longest). Not started."""
    return _Parallel(animations, delay=delay, repeat=repeat, alternate=alternate, on_finish=on_finish)


def wait(seconds):
    """A pause, for use inside :func:`sequence`."""
    return _Wait(seconds)


def call(function):
    """Call ``function()`` at this point of a :func:`sequence` (sync or ``async def``)."""
    return _Call(function)


def cancel_animations(element=None):
    """Stop every playing animation that involves ``element`` (all animations when it is ``None``)."""
    for node in list(_runs.values()):
        if element is None or element in node._elements():
            node.cancel()


# --- presets ---------------------------------------------------------------------------------------


def _maybe_play(node, play):
    return node.play() if play else node


def fade_in(element, *, duration=0.3, easing="ease_out", play=True, **kwargs):
    """Opacity 0 to 1."""
    return _maybe_play(tween(element, opacity=(0, 1), duration=duration, easing=easing, **kwargs), play)


def fade_out(element, *, duration=0.3, easing="ease_in", play=True, **kwargs):
    """Opacity 1 to 0 (the element stays in the layout, invisible)."""
    return _maybe_play(tween(element, opacity=(1, 0), duration=duration, easing=easing, **kwargs), play)


_DIRECTIONS = {"left": ("translate_x", -1), "right": ("translate_x", 1), "up": ("translate_y", -1), "down": ("translate_y", 1)}


def slide_in(element, direction="left", *, distance=40, duration=0.35, easing="ease_out", play=True, **kwargs):
    """Slide in from the side named by ``direction`` ("left", "right", "up", "down") while fading in."""
    if direction not in _DIRECTIONS:
        raise ValueError(f"direction must be one of {', '.join(_DIRECTIONS)}")
    part, sign = _DIRECTIONS[direction]
    node = tween(element, opacity=(0, 1), **{part: (sign * distance, 0)}, duration=duration, easing=easing, **kwargs)
    return _maybe_play(node, play)


def slide_out(element, direction="right", *, distance=40, duration=0.3, easing="ease_in", play=True, **kwargs):
    """Slide away towards ``direction`` while fading out."""
    if direction not in _DIRECTIONS:
        raise ValueError(f"direction must be one of {', '.join(_DIRECTIONS)}")
    part, sign = _DIRECTIONS[direction]
    node = tween(element, opacity=(1, 0), **{part: (0, sign * distance)}, duration=duration, easing=easing, **kwargs)
    return _maybe_play(node, play)


def pop(element, *, duration=0.4, from_scale=0.7, easing="ease_out_back", play=True, **kwargs):
    """Grow from ``from_scale`` to full size with a little overshoot while fading in."""
    node = tween(element, opacity=(0, 1), scale=(from_scale, 1), duration=duration, easing=easing, **kwargs)
    return _maybe_play(node, play)


def shake(element, *, distance=8, count=4, duration=0.4, play=True, **kwargs):
    """Shake sideways ``count`` times, ending where it started."""
    if count < 1:
        raise ValueError("count must be at least 1")
    points = [0.0]
    for i in range(count):
        points.append(distance if i % 2 == 0 else -distance)
    points.append(0.0)
    each = duration / (len(points) - 1)
    steps_ = [
        tween(element, translate_x=(points[i], points[i + 1]), duration=each, easing="ease_in_out")
        for i in range(len(points) - 1)
    ]
    return _maybe_play(sequence(*steps_, **kwargs), play)


def pulse(element, *, scale=1.12, duration=0.5, times=1, easing="ease_in_out", play=True, **kwargs):
    """Grow to ``scale`` and back, ``times`` times."""
    node = tween(element, scale=(1, scale), duration=duration / 2, easing=easing, repeat=2 * times, alternate=True, **kwargs)
    return _maybe_play(node, play)
