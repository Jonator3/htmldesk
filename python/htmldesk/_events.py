"""The ``EventType`` enum."""

import enum


class EventType(enum.Enum):
    """Event types for ``add_event_listener`` and ``@on``. Pass one member or a list of them."""

    # Mouse
    CLICK = "click"
    DOUBLE_CLICK = "dblclick"
    CONTEXT_MENU = "contextmenu"
    MOUSE_DOWN = "mousedown"
    MOUSE_UP = "mouseup"
    MOUSE_MOVE = "mousemove"
    MOUSE_ENTER = "mouseenter"
    MOUSE_LEAVE = "mouseleave"
    WHEEL = "wheel"

    # Keyboard
    KEY_DOWN = "keydown"
    KEY_UP = "keyup"

    # Form
    INPUT = "input"
    CHANGE = "change"
    SUBMIT = "submit"
    FOCUS = "focus"
    BLUR = "blur"

    # Drag and drop. An element (or an ancestor) with a DROP listener accepts drops.
    # ``e.files`` (list of Path, from the drop on), ``e.text``, ``e.data_types``.
    DRAG_ENTER = "dragenter"
    DRAG_OVER = "dragover"
    DRAG_LEAVE = "dragleave"
    DROP = "drop"

    # View
    SCROLL = "scroll"
    # A form was not submitted: this field breaks a rule. ``e.reason`` is "required", "format", "number", "min" or "max".
    INVALID = "invalid"
    RESIZE = "resize"

    # Window. Listen on the window itself; ``e.prevent_default()`` keeps it open.
    CLOSE_REQUESTED = "close-requested"

    # App. Listen on a window (or with ``htmldesk.add_event_listener`` for the whole app). They
    # are never fired by the page itself, so on an element they do nothing.
    THEME_CHANGED = "theme-changed"
    SETTING_CHANGED = "setting-changed"
    #: A window or one of its frames loaded another view (see ``Window.navigate``). Listen on the window.
    NAVIGATED = "navigated"
    #: A task-list checkbox in markdown was clicked: ``e.element``, ``e.markdown`` (the new source), ``e.index``, ``e.checked``. Listen on the window.
    MARKDOWN_CHANGED = "markdown-changed"
    #: A link inside an element with the flag ``no_navigation`` was clicked. The view does not change; the event says where the link wanted to go: ``e.element`` (the ``<a>``), ``e.href`` (as written), ``e.view`` (the view path it names, ``None`` for anchors and other non-view links), ``e.target``. Listen on the window.
    LINK_CLICKED = "link-clicked"


class AppEvent:
    """The event object of ``THEME_CHANGED`` and ``SETTING_CHANGED``.

    ``THEME_CHANGED``: ``theme`` is the theme now in effect (``"light"``, ``"dark"`` or a
    custom name; ``"system"`` is resolved to what the desktop uses).
    ``SETTING_CHANGED``: ``key`` and ``value`` of the setting.
    ``MARKDOWN_CHANGED``: ``element`` (the markdown element), ``markdown`` (its source after the
    change), ``index`` (which task, counting from 0) and ``checked``.
    ``LINK_CLICKED``: ``element`` (the ``<a>``), ``href`` (the attribute as written), ``view`` (the view
    path relative to the views folder, or ``None`` when the link names no view) and ``target``
    (the ``target`` attribute, ``""`` if none).
    ``NAVIGATED``: ``target`` (the frame's name, ``""`` for an unnamed frame, ``None`` for the
    whole window), ``frame`` (its new controller, ``None`` for the window), ``view`` (the view
    now shown), ``data`` and ``kind`` (``"navigate"``, ``"src"``, ``"back"`` or ``"forward"``).
    """

    target = None
    current_target = None

    def __init__(self, type, **fields):
        self.type = type
        self.__dict__.update(fields)

    def prevent_default(self):
        """Present so handlers can treat every event alike; these events cannot be cancelled."""

    def stop_propagation(self):
        """See :meth:`prevent_default`."""

    def __repr__(self):
        fields = ", ".join(f"{k}={v!r}" for k, v in self.__dict__.items() if k != "type")
        return f"<AppEvent {self.type.name} {fields}>"
