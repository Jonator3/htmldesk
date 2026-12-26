"""``Dialog``: a small window with a text and buttons, no HTML file needed."""

import functools
import html as _html
import math

from . import _aio, _app, _markdown
from ._events import EventType
from ._icons import icon as _icon
from ._system_sounds import SystemSound, play_system_sound
from ._window import Window


_ICON_SOUNDS = {
    "question": SystemSound.QUESTION,
    "info": SystemSound.INFORMATION,
    "warning": SystemSound.WARNING,
    "error": SystemSound.ERROR,
}


def _icon_for(icon, sound):
    """``True``: the icon that matches the sound."""
    if icon is True:
        return next((name for name, s in _ICON_SOUNDS.items() if s == sound), "question")
    if icon is False or icon is None:
        return None
    if isinstance(icon, str):
        return icon
    raise TypeError("icon must be True, None or the name of a default icon")


def _sound_for(sound, icon=True):
    if sound is True:
        return _ICON_SOUNDS.get(icon if isinstance(icon, str) else None, SystemSound.QUESTION)
    if sound is False or sound is None:
        return None
    if isinstance(sound, SystemSound):
        return sound
    if isinstance(sound, str):
        return sound  # any name from the freedesktop sound naming spec
    raise TypeError("sound must be True, False, a SystemSound or a sound name")


# The page body is the scroller in normal windows (for the scroll indicator); a dialog fits its content.
_BODY = "margin:0;padding:0;height:auto;overflow:visible"
_MIN_WIDTH = 260
_MAX_WIDTH = 560


def _resolve_default(default, labels):
    if isinstance(default, bool) or not isinstance(default, (int, str)):
        raise TypeError("default must be a button index (int) or a button key (str)")
    if isinstance(default, int):
        if not -len(labels) <= default < len(labels):
            raise IndexError(f"default={default}: the dialog has {len(labels)} buttons")
        return default % len(labels)
    if default not in labels:
        raise KeyError(f"default={default!r} is not one of the buttons: {labels}")
    return labels.index(default)


class Dialog(Window):
    """Ask something and wait for the answer::

        ok = await Dialog("Delete this note?").show()          # Yes / No -> True / False
        choice = await Dialog("Save changes?",
                              buttons={"Save": "save", "Discard": "discard", "Cancel": None},
                              default="Cancel").show()

    ``buttons`` maps each button's label to the value ``show()`` returns for it (any object).
    Without it the dialog has Yes (``True``) and No (``False``). ``default`` is the highlighted
    button, given by index or label; Enter presses it. Escape or closing the window returns
    ``None``. With ``parent=window`` that window ignores input while the dialog is open.

    ``markdown=True`` shows the text as GitHub-flavoured markdown (bold, lists, code, links...);
    raw HTML in it is shown as plain text.

    ``icon`` is shown left of the text: the name of a default icon (``"info"``, ``"warning"``,
    ``"error"``, ``"question"``, ``"success"``, ... see ``htmldesk.icon_names()``) or ``None`` for
    none. ``True`` (the default) picks the one that matches ``sound``, else "question".

    ``sound`` is played when the dialog opens: ``True`` (the default) is the desktop's
    sound that matches ``icon`` (else the "question" sound), a ``SystemSound`` such as ``SystemSound.WARNING`` picks another, and
    ``False`` is silent. It plays nothing when the desktop has event sounds off.

    The window fits its content: the width is measured from the text and buttons (between
    260 and 560 px), then the height from the layout at that width. Give ``width=`` and/or
    ``height=`` to fix either one.
    """

    def __init__(
        self,
        text,
        buttons=None,
        default=0,
        *,
        title=None,
        parent=None,
        markdown=False,
        width=None,
        height=None,
        sound=True,
        icon=True,
    ):
        if not isinstance(text, str):
            raise TypeError("the dialog text must be a str")
        if buttons is None:
            buttons = {"Yes": True, "No": False}
        if not isinstance(buttons, dict):
            raise TypeError("buttons must be a dict: label -> value returned when pressed")
        if not buttons:
            raise ValueError("a dialog needs at least one button")
        for label in buttons:
            if not isinstance(label, str):
                raise TypeError("button labels must be str")
        if parent is not None and not isinstance(parent, Window):
            raise TypeError("parent must be a Window")

        self._sound = _sound_for(sound, icon)
        icon_name = _icon_for(icon, self._sound)
        icon_svg = None if icon_name is None else _icon(icon_name, 36)
        labels = list(buttons)
        self._labels = labels
        self._values = list(buttons.values())
        self._default = _resolve_default(default, labels)

        buttons_html = "".join(
            f'<button id="btn-{i}"{" class=default" if i == self._default else ""}>'
            f"{_html.escape(label)}</button>"
            for i, label in enumerate(labels)
        )
        if markdown:
            # shown as markdown; raw HTML in the text is escaped (dialog text often comes from users or files)
            text_class = "htmldesk-dialog-text markdown-body htmldesk-md"
            text_attrs = f' data-htmldesk-md="{_html.escape(text, quote=True)}"'
            text_html = _markdown.render(text, safe=True)
        else:
            text_class, text_attrs, text_html = "htmldesk-dialog-text", "", _html.escape(text)
        text_block = f'<div class="{text_class}" id="text"{text_attrs}>{text_html}</div>'
        if icon_svg is not None:
            text_block = (
                f'<div class="htmldesk-dialog-body"><div class="htmldesk-dialog-icon {_html.escape(icon_name)}">'
                f"{icon_svg}</div>{text_block}</div>"
            )
        # The look comes from the default theme (the .htmldesk-dialog classes), so it follows
        # the current theme and global stylesheets; the page itself is only structure.
        page = (
            f'<!DOCTYPE html><html><head><meta charset="utf-8"></head><body style="{_BODY}">'
            f'<div class="htmldesk-dialog">{text_block}'
            f'<div class="htmldesk-dialog-buttons" id="buttons">{buttons_html}</div>'
            f"</div></body></html>"
        )
        super().__init__(
            html=page,
            title=title or "",
            width=width if width is not None else 420,
            height=height if height is not None else 120,
            resizable=False,
            show=False,
        )
        if width is None or height is None:
            # Measured from the real layout (fonts, wrapping, button rows), not guessed.
            if width is None:
                body = self.view.query_selector("body")
                body.set_attribute(
                    "style", f"{_BODY};width:max-content;max-width:{_MAX_WIDTH}px"
                )
                natural = self.view.content_width(float(_MAX_WIDTH))
                body.set_attribute("style", _BODY)
                width = min(_MAX_WIDTH, max(_MIN_WIDTH, math.ceil(natural)))
            if height is None:
                height = math.ceil(self.view.content_height(float(width)))
            self._set_initial_size(float(width), float(height))
        self._measured_size = (width, height)

        self._finished = False
        self._future = None
        self._callback = None
        for i, value in enumerate(self._values):
            self[f"btn-{i}"].add_event_listener(
                EventType.CLICK, functools.partial(self._pressed, value)
            )
        self.view.add_event_listener(EventType.KEY_DOWN, self._on_key)
        if parent is not None:
            self._set_modal_parent(parent)

    def show(self, callback=None):
        """Open the dialog. ``await dialog.show()`` gives the pressed button's value.

        From code that is not ``async``, pass ``callback=fn``: ``show()`` returns at once and
        ``fn(value)`` is called when the dialog is answered.
        """
        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable")
        super().show()
        if self._sound is not None:
            play_system_sound(self._sound)
        if callback is not None:
            self._callback = callback
            return None
        if self._future is None:
            self._future = _aio.loop().create_future()
        return self._future

    def answer(self, value):
        """Answer the open dialog from Python, as if the button with this value was pressed.
        ``None`` closes it, like Escape."""
        if value is None and not any(v is None for v in self._values):
            self._press(None)
            return
        for candidate in self._values:
            if candidate is value or candidate == value:
                self._press(candidate)
                return
        raise ValueError(f"no button of this dialog returns {value!r}: {self._values}")

    def press_button(self, label):
        """Like :meth:`answer`, choosing the button by its label."""
        if label not in self._labels:
            raise KeyError(f"{label!r} is not one of the buttons: {self._labels}")
        self._press(self._values[self._labels.index(label)])

    def _press(self, value):
        if self._finished or not self.is_open:
            raise RuntimeError("the dialog is not open")
        self._pressed(value, None)

    def _finish(self, value):
        if self._finished:
            return
        self._finished = True
        if self._future is not None and not self._future.done():
            self._future.set_result(value)
        if self._callback is not None:
            try:
                self._callback(value)
            except Exception:
                _app.report_error()

    def _pressed(self, value, event):
        self._finish(value)
        self.close()

    def _on_key(self, event):
        if event.key == "Escape":
            self._finish(None)
            self.close()
        # A focused button or link is pressed by the engine
        elif event.key == "Enter" and not self._focus_takes_enter():
            self._pressed(self._values[self._default], event)

    def _focus_takes_enter(self):
        focused = self.active_element
        return focused is not None and focused.tag_name.lower() in ("button", "a", "summary")

    def _on_closed(self):
        # Closed with the window's close button (or by the app): the answer is None.
        self._finish(None)
