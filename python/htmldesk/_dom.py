"""Small Python helpers behind the element API: ``class_list`` and the bounding rectangle."""

from typing import NamedTuple


class Rect(NamedTuple):
    """Position and size of an element on the page, in CSS pixels."""

    x: float
    y: float
    width: float
    height: float

    @property
    def left(self):
        return self.x

    @property
    def top(self):
        return self.y

    @property
    def right(self):
        return self.x + self.width

    @property
    def bottom(self):
        return self.y + self.height


def _token(name):
    if not isinstance(name, str):
        raise TypeError(f"a class name must be a str, not {type(name).__name__}")
    if not name:
        raise ValueError("a class name cannot be empty")
    if any(c.isspace() for c in name):
        raise ValueError(f"a class name cannot contain spaces: {name!r}")
    return name


class ClassList:
    """The classes of an element, like JavaScript's ``classList``.

    It is a live view: every call reads and writes the element's ``class`` attribute.
    """

    def __init__(self, element):
        self._element = element

    def _names(self):
        return (self._element.get_attribute("class") or "").split()

    def _write(self, names):
        if names:
            self._element.set_attribute("class", " ".join(names))
        else:
            self._element.remove_attribute("class")

    def add(self, *names):
        current = self._names()
        for name in map(_token, names):
            if name not in current:
                current.append(name)
        self._write(current)

    def remove(self, *names):
        drop = set(map(_token, names))
        self._write([n for n in self._names() if n not in drop])

    def toggle(self, name, force=None):
        """Add the class if it is missing, remove it if present; returns whether it is there
        afterwards. ``force=True`` / ``force=False`` only adds / only removes."""
        _token(name)
        present = name in self._names()
        want = (not present) if force is None else bool(force)
        if want and not present:
            self.add(name)
        elif not want and present:
            self.remove(name)
        return want

    def contains(self, name):
        return _token(name) in self._names()

    def replace(self, old, new):
        """Swap one class for another; returns whether ``old`` was there."""
        _token(old), _token(new)
        names = self._names()
        if old not in names:
            return False
        result = []
        for name in names:
            name = new if name == old else name
            if name not in result:  # `new` may already be there: keep it once
                result.append(name)
        self._write(result)
        return True

    def item(self, index):
        names = self._names()
        return names[index] if -len(names) <= index < len(names) else None

    @property
    def value(self):
        return " ".join(self._names())

    def __contains__(self, name):
        return name in self._names()

    def __iter__(self):
        return iter(self._names())

    def __len__(self):
        return len(self._names())

    def __eq__(self, other):
        if isinstance(other, ClassList):
            return self._names() == other._names()
        return NotImplemented

    def __repr__(self):
        return f"ClassList({self._names()!r})"
