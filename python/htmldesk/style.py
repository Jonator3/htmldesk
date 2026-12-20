"""Inline styles from Python: an immutable ``Style`` and CSS unit helpers.

::

    from htmldesk import style
    from htmldesk.style import Style

    card = (Style()
            .background_color("var(--surface)")
            .padding(style.pixel(8), style.pixel(12))
            .width(style.percent(50) - style.pixel(10)))      # calc(50% - 10px)

    window["box"].style = card                                # checked when applied
    window["box"].style = window["box"].style.color("red")    # a Style never changes: build a new one

Every setter is named after the CSS property (``background_color`` is ``background-color``) and
returns a new ``Style``. ``set()`` takes any property name, custom properties (``--accent``)
included. Invalid values raise ``ValueError`` when the style is applied to an element (or when
``validate()`` is called), checked with the same CSS parser the renderer uses.
"""

import functools
import math
import re

from . import _native

__all__ = [
    "Style",
    "Quantity",
    "pixel",
    "percent",
    "em",
    "rem",
    "vw",
    "vh",
    "deg",
    "turn",
    "seconds",
    "ms",
]

# ---------------------------------------------------------------------------------------------
# Units and arithmetic
# ---------------------------------------------------------------------------------------------

_KINDS = {
    "px": "length",
    "%": "length",
    "em": "length",
    "rem": "length",
    "vw": "length",
    "vh": "length",
    "deg": "angle",
    "turn": "angle",
    "s": "time",
    "ms": "time",
}


def _num(x):
    """A number as short CSS text: 8, 0.5, -2.25 (never 8.0 or 1e-05)."""
    text = f"{x:.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class Quantity:
    """A length, angle or time with a unit, such as ``pixel(5)`` or ``percent(50) - pixel(10)``.

    Immutable. ``str()`` gives the CSS text. ``+`` and ``-`` fold equal units
    (``pixel(5) + pixel(3)`` is ``8px``) and otherwise make a ``calc()``
    (``percent(5) + pixel(5)`` is ``calc(5% + 5px)``); ``*`` and ``/`` take plain numbers.
    Mixing kinds (a length and an angle) raises ``TypeError``.
    """

    __slots__ = ("_terms", "_kind")

    def __init__(self, terms, kind):
        object.__setattr__(self, "_terms", tuple(terms))
        object.__setattr__(self, "_kind", kind)

    def __setattr__(self, name, value):
        raise AttributeError("a Quantity cannot be changed")

    @classmethod
    def _make(cls, pairs, kind):
        """Fold repeated units, drop zero terms (but keep one so the unit survives)."""
        folded = {}
        for unit, amount in pairs:
            folded[unit] = folded.get(unit, 0.0) + amount
        terms = [(u, a) for u, a in folded.items() if abs(a) > 1e-9]
        if not terms:
            first = next(iter(folded), None) or "px"
            terms = [(first, 0.0)]
        return cls(terms, kind)

    # --- arithmetic ---
    def _other(self, other, verb):
        if not isinstance(other, Quantity):
            if _is_number(other) and other == 0:
                return Quantity((), self._kind)  # 0 is welcome: sum() starts there
            raise TypeError(
                f"cannot {verb} a {type(other).__name__} and a {self._kind}; "
                "use the unit helpers (pixel(), percent(), ...)"
            )
        if other._kind != self._kind:
            raise TypeError(f"cannot {verb} a {self._kind} and a {other._kind}")
        return other

    def __add__(self, other):
        other = self._other(other, "add")
        return Quantity._make(self._terms + other._terms, self._kind)

    __radd__ = __add__

    def __neg__(self):
        return Quantity(((u, -a) for u, a in self._terms), self._kind)

    def __sub__(self, other):
        return self + (-self._other(other, "subtract"))

    def __rsub__(self, other):
        return (-self) + self._other(other, "subtract")

    def __mul__(self, factor):
        if not _is_number(factor):
            raise TypeError("a length, angle or time can only be multiplied by a plain number")
        return Quantity._make(((u, a * factor) for u, a in self._terms), self._kind)

    __rmul__ = __mul__

    def __truediv__(self, divisor):
        if not _is_number(divisor):
            raise TypeError("a length, angle or time can only be divided by a plain number")
        if divisor == 0:
            raise ZeroDivisionError("division by zero")
        return self * (1.0 / divisor)

    # --- text, comparison ---
    def __str__(self):
        if len(self._terms) == 1:
            unit, amount = self._terms[0]
            return f"{_num(amount)}{unit}"
        parts = []
        for i, (unit, amount) in enumerate(self._terms):
            if i == 0:
                parts.append(f"{_num(amount)}{unit}")
            else:
                parts.append(f"{'-' if amount < 0 else '+'} {_num(abs(amount))}{unit}")
        return "calc(" + " ".join(parts) + ")"

    def __repr__(self):
        return f"Quantity({str(self)!r})"

    def _key(self):
        return frozenset((u, round(a, 6)) for u, a in self._terms)

    def __eq__(self, other):
        if isinstance(other, Quantity):
            return self._kind == other._kind and self._key() == other._key()
        return NotImplemented

    def __hash__(self):
        return hash((self._kind, self._key()))


def _unit(unit):
    def make(amount):
        if not _is_number(amount) or not math.isfinite(amount):
            raise TypeError(f"{unit_name(unit)}() needs a finite number, not {amount!r}")
        return Quantity(((unit, float(amount)),), _KINDS[unit])

    return make


def unit_name(unit):
    return {
        "px": "pixel", "%": "percent", "em": "em", "rem": "rem", "vw": "vw", "vh": "vh",
        "deg": "deg", "turn": "turn", "s": "seconds", "ms": "ms",
    }[unit]


pixel = _unit("px")
percent = _unit("%")
em = _unit("em")
rem = _unit("rem")
vw = _unit("vw")
vh = _unit("vh")
deg = _unit("deg")
turn = _unit("turn")
seconds = _unit("s")
ms = _unit("ms")

for _fn, _doc in (
    (pixel, "pixels: pixel(5) is 5px"),
    (percent, "percent: percent(50) is 50%"),
    (em, "em: em(1.5) is 1.5em"),
    (rem, "rem: rem(0.5) is 0.5rem"),
    (vw, "percent of the window width"),
    (vh, "percent of the window height"),
    (deg, "degrees: deg(90) is 90deg"),
    (turn, "turns: turn(0.25) is 0.25turn"),
    (seconds, "seconds: seconds(0.3) is 0.3s"),
    (ms, "milliseconds: ms(200) is 200ms"),
):
    _fn.__doc__ = _doc

# ---------------------------------------------------------------------------------------------
# Style
# ---------------------------------------------------------------------------------------------

_IMPORTANT = re.compile(r"\s*!\s*important\s*$", re.IGNORECASE)


def _split_top_level(text, separator):
    """Split on ``separator`` outside quotes and brackets (so ``url(data:...;base64,...)`` stays whole)."""
    parts, depth, quote, start = [], 0, None, 0
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth = max(0, depth - 1)
        elif c == separator and depth == 0:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return parts


@functools.lru_cache(maxsize=None)
def _is_property(css_name):
    """True for every property name the renderer knows (``initial`` is valid for all of them)."""
    try:
        _native._check_css(css_name, "initial")
    except ValueError:
        return False
    return True


def _css_name(name):
    if not isinstance(name, str) or not name:
        raise TypeError("a property name must be a non-empty str")
    css = name if name.startswith("--") else name.replace("_", "-").lower()
    if not css.startswith("--") and not _is_property(css):
        raise AttributeError(f"{name!r} is not a CSS property this renderer knows")
    return css


def _value_text(values, name):
    if not values:
        raise TypeError(f"{name}() needs a value")
    parts = []
    for value in values:
        if isinstance(value, Quantity):
            parts.append(str(value))
        elif _is_number(value):
            parts.append(_num(value))
        elif isinstance(value, str):
            text = value.strip()
            if not text:
                raise ValueError(f"{name}() got an empty value")
            if len(_split_top_level(text, ";")) > 1 or "{" in text.replace("${", ""):
                raise ValueError(
                    f"{text!r} holds more than one declaration; use one setter call per property"
                )
            parts.append(text)
        else:
            raise TypeError(f"{name}() cannot use a {type(value).__name__}")
    return " ".join(parts)


class Style:
    """An immutable set of CSS declarations for an element's ``style``.

    ``Style(color="red")`` and ``Style().color("red")`` are the same. Setters return a new
    ``Style``; ``a | b`` merges (``b`` wins); ``str(style)`` is the CSS text.
    """

    __slots__ = ("_items",)

    def __init__(self, **properties):
        object.__setattr__(self, "_items", ())
        if properties:
            style = self
            for name, value in properties.items():
                style = style.set(name, *value) if isinstance(value, tuple) else style.set(name, value)
            object.__setattr__(self, "_items", style._items)

    def __setattr__(self, name, value):
        raise AttributeError("a Style cannot be changed; build a new one")

    @classmethod
    def _from_items(cls, items):
        style = cls()
        object.__setattr__(style, "_items", tuple(items))
        return style

    # --- building ---
    def set(self, name, *values):
        """A new Style with ``name`` set. ``name`` may be snake_case or kebab-case, or a custom
        property such as ``"--accent"``. Several values are joined by spaces."""
        css = _css_name(name)
        text = _value_text(values, name)
        items = list(self._items)
        for i, (existing, _) in enumerate(items):
            if existing == css:
                items[i] = (css, text)
                break
        else:
            items.append((css, text))
        return Style._from_items(items)

    def remove(self, *names):
        """A new Style without these properties (missing ones are ignored)."""
        drop = {(n if n.startswith("--") else n.replace("_", "-").lower()) for n in names}
        return Style._from_items(i for i in self._items if i[0] not in drop)

    def __or__(self, other):
        if not isinstance(other, Style):
            return NotImplemented
        merged = self
        for name, text in other._items:
            items = list(merged._items)
            for i, (existing, _) in enumerate(items):
                if existing == name:
                    items[i] = (name, text)
                    break
            else:
                items.append((name, text))
            merged = Style._from_items(items)
        return merged

    def __getattr__(self, name):
        # Style().background_color("red"): any CSS property name works as a setter.
        if name.startswith("_"):
            raise AttributeError(name)
        css = name.replace("_", "-")
        if not _is_property(css):
            raise AttributeError(f"{name!r} is not a CSS property this renderer knows")

        def setter(*values):
            return self.set(css, *values)

        setter.__name__ = name
        return setter

    # --- reading ---
    def get(self, name, default=None):
        css = name if name.startswith("--") else name.replace("_", "-").lower()
        for existing, text in self._items:
            if existing == css:
                return text
        return default

    def __getitem__(self, name):
        value = self.get(name)
        if value is None:
            raise KeyError(name)
        return value

    def __contains__(self, name):
        return self.get(name) is not None

    def __iter__(self):
        return (name for name, _ in self._items)

    def __len__(self):
        return len(self._items)

    def items(self):
        return list(self._items)

    def __bool__(self):
        return bool(self._items)

    # --- text, checking ---
    def __str__(self):
        return "; ".join(f"{name}: {text}" for name, text in self._items)

    def __repr__(self):
        return f"Style({str(self)!r})"

    def __eq__(self, other):
        if isinstance(other, Style):
            return dict(self._items) == dict(other._items)
        return NotImplemented

    def __hash__(self):
        return hash(frozenset(self._items))

    def validate(self):
        """Check every declaration with the renderer's CSS parser; returns ``self`` or raises
        ``ValueError`` naming the first bad one."""
        for name, text in self._items:
            _native._check_css(name, _IMPORTANT.sub("", text))
        return self

    @classmethod
    def parse(cls, text, *, strict=False):
        """A Style from CSS text such as ``"color: red; width: 10px"``. Parts that are not
        ``name: value`` are skipped, or raise ``ValueError`` when ``strict``."""
        style = cls()
        for part in _split_top_level(text or "", ";"):
            part = part.strip()
            if not part:
                continue
            name, colon, value = part.partition(":")
            name, value = name.strip(), value.strip()
            if not colon or not name or not value:
                if strict:
                    raise ValueError(f"not a CSS declaration: {part!r}")
                continue
            if not name.startswith("--"):
                name = name.lower()
            items = list(style._items)
            for i, (existing, _) in enumerate(items):
                if existing == name:
                    items[i] = (name, value)
                    break
            else:
                items.append((name, value))
            style = Style._from_items(items)
        return style


def _to_inline_css(value):
    """What ``element.style = value`` writes: CSS text, or ``None`` to remove the attribute."""
    if value is None:
        return None
    if isinstance(value, str):
        value = Style.parse(value, strict=True)
    if not isinstance(value, Style):
        raise TypeError(f"style must be a Style, CSS text or None, not {type(value).__name__}")
    value.validate()
    return str(value) or None
