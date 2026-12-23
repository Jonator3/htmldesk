"""The system tray: ``Tray``, its menu, and the events they fire.

The menu lives here; every change is sent to the native side as a whole description, which puts
it on D-Bus (``src/tray.rs``). In headless mode nothing is sent and :mod:`htmldesk.testing`
plays the panel.
"""

import itertools
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import _aio, _app, _icons, _native, _theme
from ._events import EventType

#: Two clicks on the tray icon within this time are also a double click.
_DOUBLE_CLICK_SECONDS = 0.4
_TRAY_EVENTS = (EventType.CLICK, EventType.DOUBLE_CLICK, EventType.CONTEXT_MENU, EventType.WHEEL)

_ids = itertools.count(1)
#: Shown trays by key (this keeps them alive, like open windows).
_shown: "dict[int, Tray]" = {}


class TrayEvent:
    """The event of a tray or of one of its menu items.

    ``tray`` is the tray, ``item`` the menu item (``None`` for the icon itself); ``target`` and
    ``current_target`` are the item, or the tray. ``checked`` is the new state of a checkable item,
    ``button`` 0, or 1 for a middle click, ``delta_x`` / ``delta_y`` the wheel (down is positive).
    """

    def __init__(self, type, tray, item=None, *, button=0, delta_x=0.0, delta_y=0.0):
        self.type, self.tray, self.item = type, tray, item
        self.target = self.current_target = tray if item is None else item
        self.checked = None if item is None else item.checked
        self.button, self.delta_x, self.delta_y = button, delta_x, delta_y

    def prevent_default(self):
        """Present so handlers can treat every event alike; these cannot be cancelled."""

    def stop_propagation(self):
        """See :meth:`prevent_default`."""

    def __repr__(self):
        return f"<TrayEvent {self.type.name} {self.target!r}>"


class _Listeners:
    _allowed: tuple[EventType, ...] = ()

    def __init__(self):
        self._listeners = []

    def add_event_listener(self, types, callback, once=False):
        """Call ``callback(event)`` for these :class:`EventType` s; ``async def`` works."""
        if not callable(callback):
            raise TypeError("the event handler must be callable")
        for kind in _kinds(types):
            if kind not in self._allowed:
                names = ", ".join(k.name for k in self._allowed)
                raise ValueError(f"{type(self).__name__} fires only {names}, not {kind}")
            if not any(k is kind and cb == callback for k, cb, _ in self._listeners):
                self._listeners.append((kind, callback, once))

    def remove_event_listener(self, types, callback):
        kinds = _kinds(types)
        self._listeners = [e for e in self._listeners if not (e[0] in kinds and e[1] == callback)]

    def _fire(self, event):
        for entry in [e for e in self._listeners if e[0] is event.type]:
            if entry not in self._listeners:
                continue
            if entry[2]:
                self._listeners.remove(entry)
            try:
                _aio.call_handler(entry[1], event)
            except Exception:
                _app.report_error()


def _kinds(types):
    return [types] if isinstance(types, EventType) else list(types)


def _text(value, what):
    if not isinstance(value, str):
        raise TypeError(f"the {what} must be a str, not {type(value).__name__}")
    return value


@dataclass
class _Icon:
    """An icon as given: a default icon's name, or a file."""

    source: "str | Path"
    name: "str | None" = None
    data: bytes = field(default=b"", repr=False)
    svg: bool = False

    def load(self, color):
        data = self.data
        if self.svg:
            data = data.replace(b"currentColor", color.encode())
        return data, self.svg


def _icon(value):
    """``None``, a default icon's name (``"save"``) or a PNG / SVG file."""
    if value is None:
        return None
    if not isinstance(value, (str, Path)):
        raise TypeError("icon must be None, the name of a default icon, or the path of a PNG or SVG file")
    name = value if isinstance(value, str) and value in _icons.icon_names() else None
    path = _icons.icon_path(name) if name else Path(value).expanduser()
    data = path.read_bytes()
    svg = path.suffix.lower() == ".svg"
    _native._check_icon(data, svg)
    return _Icon(value, name, data, svg)


class MenuItem(_Listeners):
    """An entry of a tray menu. Make one with :meth:`Menu.add`; change it at any time."""

    _allowed: tuple[EventType, ...] = (EventType.CLICK,)
    _kind = "item"

    def __init__(self, parent, label, *, icon=None, enabled=True, visible=True, checked=None):
        super().__init__()
        self._parent = parent
        self._id = next(_ids)
        self._label = _text(label, "label")
        self._icon = _icon(icon)
        self._enabled = bool(enabled)
        self._visible = bool(visible)
        self._checked = None if checked is None else bool(checked)

    def __repr__(self):
        return f"<{type(self).__name__} {self._label!r}>"

    def _changed(self):
        if self._parent is not None:
            self._parent._changed()

    @property
    def label(self):
        return self._label

    @label.setter
    def label(self, value):
        self._label = _text(value, "label")
        self._changed()

    @property
    def icon(self):
        return None if self._icon is None else self._icon.source

    @icon.setter
    def icon(self, value):
        self._icon = _icon(value)
        self._changed()

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, value):
        self._enabled = bool(value)
        self._changed()

    @property
    def visible(self):
        return self._visible

    @visible.setter
    def visible(self, value):
        self._visible = bool(value)
        self._changed()

    @property
    def checked(self):
        """``True`` / ``False`` for an item with a check mark, ``None`` for one without."""
        return self._checked

    @checked.setter
    def checked(self, value):
        self._checked = None if value is None else bool(value)
        self._changed()

    def remove(self):
        """Take the item out of its menu."""
        if self._parent is not None:
            self._parent.remove(self)

    def _spec(self, color):
        return _Node(
            self._id, self._kind, self._label, self._enabled, self._visible, self._checked,
            None if self._icon is None else self._icon.load(color), [],
        )


class Separator(MenuItem):
    """A line between items (:meth:`Menu.separator`)."""

    _allowed = ()
    _kind = "separator"

    def __init__(self, parent):
        super().__init__(parent, "")


class Menu:
    """The entries of a tray (``tray.menu``) or of a submenu."""

    def __init__(self):
        self._items = []
        self._tray = None

    def _changed(self):
        if self._tray is not None:
            self._tray._changed()

    def _append(self, item):
        self._items.append(item)
        self._changed()
        return item

    @property
    def items(self):
        """The entries in order (a copy)."""
        return list(self._items)

    def add(self, label, *, icon=None, enabled=True, visible=True, checked=None, on_click=None):
        """A new item. ``checked=False`` or ``True`` gives it a check mark that a click toggles.
        ``on_click(event)`` is short for ``add_event_listener(EventType.CLICK, ...)``."""
        item = MenuItem(self, label, icon=icon, enabled=enabled, visible=visible, checked=checked)
        if on_click is not None:
            item.add_event_listener(EventType.CLICK, on_click)
        return self._append(item)

    def separator(self):
        return self._append(Separator(self))

    def submenu(self, label, *, icon=None, enabled=True, visible=True):
        """A new entry that opens a menu of its own."""
        return self._append(Submenu(self, label, icon=icon, enabled=enabled, visible=visible))

    def remove(self, item):
        self._items.remove(item)
        item._parent = None
        self._changed()

    def clear(self):
        for item in self._items:
            item._parent = None
        self._items.clear()
        self._changed()

    def find(self, *labels):
        """The item with this label, or ``find("Submenu", "Item")`` below a submenu; else ``None``."""
        menu, found = self, None
        for label in labels:
            if not isinstance(menu, Menu):
                return None
            found = next((i for i in menu._items if i._kind != "separator" and i.label == label), None)
            if found is None:
                return None
            menu = found
        return found


class Submenu(MenuItem, Menu):
    """An entry that holds entries (:meth:`Menu.submenu`). It fires no events itself."""

    _allowed = ()
    _kind = "submenu"

    def __init__(self, parent, label, **options):
        MenuItem.__init__(self, parent, label, **options)
        self._items = []

    def remove(self, item=None):
        """``remove(item)`` takes an entry out; ``remove()`` takes this submenu out of its menu."""
        if item is None:
            MenuItem.remove(self)
        else:
            Menu.remove(self, item)

    def _spec(self, color):
        node = MenuItem._spec(self, color)
        node.children = [item._spec(color) for item in self._items]
        return node


class _RootMenu(Menu):
    def __init__(self, tray):
        super().__init__()
        self._tray = tray


@dataclass
class _Node:
    id: int
    kind: str
    label: str
    enabled: bool
    visible: bool
    checked: "bool | None"
    icon: "tuple[bytes, bool] | None"
    children: list


@dataclass
class _Spec:
    title: str
    tooltip: str
    icon: "tuple[bytes, bool] | None"
    menu: list


class Tray(_Listeners):
    """An icon in the system tray, with a menu::

        tray = htmldesk.Tray(tooltip="Notes")
        tray.menu.add("Open", on_click=lambda e: window.show())
        tray.menu.add("Quit", on_click=lambda e: htmldesk.quit())
        tray.add_event_listener(EventType.CLICK, lambda e: window.show())
        tray.show()
        htmldesk.run()      # keeps running without windows, until htmldesk.quit()

    ``icon`` is the name of a default icon or a PNG / SVG file; ``None`` uses the app's icon
    (``htmldesk.set_icon``). ``icon_color`` replaces ``currentColor`` in an SVG (default: light or
    dark to match the theme). ``title`` names the app in the panel's own lists.
    ``wait_for_host=True`` keeps ``run()`` going while the desktop has no tray yet (for programs
    that start at login, before the panel).
    """

    _allowed = _TRAY_EVENTS

    def __init__(self, icon=None, tooltip="", *, title=None, icon_color=None, wait_for_host=False):
        super().__init__()
        self._key = next(_ids)
        self._icon = _icon(icon)
        self._tooltip = _text(tooltip, "tooltip")
        self._title = None if title is None else _text(title, "title")
        self._color = None if icon_color is None else _text(icon_color, "icon_color")
        self._wait = bool(wait_for_host)
        self._menu = _RootMenu(self)
        self._native = None
        self._last_click = None

    def __repr__(self):
        return f"<Tray {self._tooltip!r}{'' if self.visible else ' hidden'}>"

    @property
    def menu(self):
        return self._menu

    @property
    def icon(self):
        return None if self._icon is None else self._icon.source

    @icon.setter
    def icon(self, value):
        self._icon = _icon(value)
        self._changed()

    @property
    def tooltip(self):
        return self._tooltip

    @tooltip.setter
    def tooltip(self, value):
        self._tooltip = _text(value, "tooltip")
        self._changed()

    @property
    def title(self):
        return self._title if self._title is not None else _app.app_id or Path(sys.argv[0]).stem or "htmldesk"

    @title.setter
    def title(self, value):
        self._title = None if value is None else _text(value, "title")
        self._changed()

    @property
    def visible(self):
        """Shown (with :meth:`show`), whether or not the desktop has a tray."""
        return self._key in _shown

    @property
    def available(self):
        """Whether the desktop shows the icon right now. False on a desktop without a tray
        (GNOME needs the AppIndicator extension)."""
        if not self.visible:
            return False
        if _app.headless:
            return True
        return self._native is not None and self._native.available()

    def show(self):
        """Put the icon in the tray. It stays until :meth:`hide`, :func:`htmldesk.quit` or the
        end of :func:`htmldesk.run`. Never fails for a missing tray: see :attr:`available`."""
        if self.visible:
            return
        _shown[self._key] = self
        try:
            self._send()
        except BaseException:
            _shown.pop(self._key, None)
            raise

    def hide(self):
        """Take the icon out of the tray. :meth:`show` brings it back."""
        if _shown.pop(self._key, None) is None:
            return
        if self._native is not None:
            self._native.hide()
            self._native = None

    def _spec(self):
        color = self._color or ("#eff0f1" if _theme.effective() == "dark" else "#232629")
        return _Spec(
            self.title, self._tooltip,
            None if self._icon is None else self._icon.load(color),
            [item._spec(color) for item in self._menu._items],
        )

    def _send(self):
        if _app.headless or os.environ.get("HTMLDESK_TRAY", "").lower() in ("null", "off", "0"):
            return
        spec = self._spec()
        native = self._native or _native._Tray(self._key, _app.app_id or self.title)
        try:
            native.show(spec, self._wait)
        except RuntimeError as error:  # no D-Bus session: the app works without the icon
            print(f"[htmldesk] warning: {error}", file=sys.stderr, flush=True)
            return
        self._native = native

    def _changed(self):
        if self.visible:
            self._send()

    # --- what the user did ----------------------------------------------------------------
    def _clicked(self, stamp=None, button=0):
        self._fire(TrayEvent(EventType.CLICK, self, button=button))
        if button != 0 or stamp is None:
            return
        last, self._last_click = self._last_click, stamp
        if last is not None and stamp - last <= _DOUBLE_CLICK_SECONDS:
            self._last_click = None
            self._fire(TrayEvent(EventType.DOUBLE_CLICK, self))

    def _menu_opened(self):
        self._fire(TrayEvent(EventType.CONTEXT_MENU, self))

    def _wheel(self, delta_x, delta_y):
        self._fire(TrayEvent(EventType.WHEEL, self, delta_x=delta_x, delta_y=delta_y))

    def _choose(self, item):
        if item._checked is not None:
            item.checked = not item._checked
        item._fire(TrayEvent(EventType.CLICK, self, item))


def _find(menu, item_id):
    for item in menu._items:
        if item._id == item_id:
            return item
        if isinstance(item, Menu):
            found = _find(item, item_id)
            if found is not None:
                return found
    return None


def _dispatch(key, kind, item_id, value):
    tray = _shown.get(key)
    if tray is None:
        return  # hidden meanwhile
    if kind == "activate":
        tray._clicked(time.monotonic())
    elif kind == "secondary":
        tray._clicked(button=1)
    elif kind == "menu":
        tray._menu_opened()
    elif kind == "scroll_x":
        tray._wheel(float(value), 0.0)
    elif kind == "scroll_y":
        tray._wheel(0.0, float(-value))  # the panel counts up as positive
    elif kind == "item":
        item = _find(tray.menu, item_id)
        if item is not None and item.enabled and item.visible:
            tray._choose(item)


def _poll():
    """Called by the window loop when the user did something in the tray."""
    for event in _native._take_tray_events():
        try:
            _dispatch(*event)
        except Exception:
            _app.report_error()


def _refresh():
    """The theme or the app's icon changed: draw shown trays again."""
    for tray in list(_shown.values()):
        tray._changed()


def _hide_all():
    for tray in list(_shown.values()):
        tray.hide()
