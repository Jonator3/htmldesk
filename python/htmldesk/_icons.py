"""The default icons shipped with htmldesk (``htmldesk/icons/*.svg``).

Every icon is one colour (``currentColor``), 24x24, and is put into the page as inline SVG, so it
follows the text colour and the theme. In templates: ``{{ icons.save }}``.
"""

import functools
import html as _html
from pathlib import Path

_DIR = Path(__file__).parent / "icons"


class IconMarkup(str):
    """SVG markup that templates insert as it is (not escaped)."""

    def __html__(self):
        return self


@functools.cache
def _names():
    return tuple(sorted(path.stem for path in _DIR.glob("*.svg")))


def icon_names():
    """The names of all default icons."""
    return list(_names())


def icon_path(name):
    """The SVG file of a default icon, e.g. for ``Window(icon=...)`` or ``set_icon()``."""
    if not isinstance(name, str):
        raise TypeError("the icon name must be a str")
    if name not in _names():
        raise KeyError(f"no icon named {name!r}; htmldesk.icon_names() lists them")
    return _DIR / f"{name}.svg"


@functools.cache
def _source(name):
    return icon_path(name).read_text(encoding="utf-8").strip()


def icon(name, size=18, *, css_class=None):
    """A default icon as inline SVG, ready to put into a page::

        button.inner_html = htmldesk.icon("save") + " Save"

    ``size`` is the width and height in pixels. The ``<svg>`` has the classes ``htmldesk-icon`` and
    ``htmldesk-icon-<name>``, plus ``css_class``. In templates write ``{{ icons.save }}``."""
    source = _source(name)
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ValueError("size must be a positive int (pixels)")
    classes = f"htmldesk-icon htmldesk-icon-{name}"
    if css_class:
        classes += " " + _html.escape(css_class, quote=True)
    return IconMarkup(source.replace('width="24" height="24"', f'class="{classes}" width="{size}" height="{size}"', 1))


class TemplateIcons:
    """``icons`` in templates: ``{{ icons.save }}``, ``{{ icons["chevron-left"] }}`` or
    ``{{ icons.chevron_left }}``. An unknown name is a ``TemplateError`` like any missing variable."""

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return icon(name.replace("_", "-"))
        except KeyError:
            raise AttributeError(name) from None

    def __getitem__(self, name):
        return icon(name)


template_icons = TemplateIcons()
