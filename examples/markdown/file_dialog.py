"""An in-app file dialog for opening and saving: a folder tree, the files of the chosen folder and a name field.

Used by the markdown editor when the desktop has no kdialog or zenity (or with ``--own-file-dialog``).

    path = await choose_save_path(start_path, parent=window)      # a Path, or None when cancelled
    path = await choose_open_path(start_path, parent=window)      # an existing file, or None
"""

import datetime
import html
import os
from pathlib import Path

import htmldesk
from htmldesk import Dialog, EventType, SystemSound

_STYLE = """
<style>
  .fd { white-space: normal; display: flex; flex-direction: column; gap: 8px; }
  .fd-bar { display: flex; gap: 10px; align-items: center; }
  .fd-path { flex: 1; font-family: "Noto Sans Mono", monospace; font-size: 13px; overflow: hidden; white-space: nowrap; }
  .fd-main { display: flex; gap: 10px; height: 290px; }
  .fd-tree, .fd-files { border: 1px solid var(--border); border-radius: 6px; overflow: auto; padding: 4px; }
  .fd-tree { width: 250px; }
  .fd-files { flex: 1; }
  .fd-row { display: flex; align-items: center; gap: 4px; padding: 2px 4px; border-radius: 4px; font-size: 14px; white-space: nowrap; }
  .fd-row .tw { display: inline-block; width: 16px; height: 16px; color: var(--muted); }
  .fd-row .nm, .fd-file { display: flex; align-items: center; gap: 5px; }
  .fd-row .nm, .fd-file { padding: 1px 4px; border-radius: 4px; }
  .fd-row .nm.cur, .fd-file.cur { background: var(--accent); color: #fff; }
  .fd-file { font-size: 14px; padding: 3px 8px; white-space: nowrap; }
  .fd-file.dim { color: var(--muted); }
  .fd-name { display: flex; gap: 10px; align-items: center; }
  .fd-name input { flex: 1; }
  .fd-ok { background: var(--accent); color: #fff; border-color: var(--accent); padding: 5px 16px; }
  .fd-msg { min-height: 18px; font-size: 13px; color: var(--muted); }
</style>
"""

_PAGE = _STYLE + """
<div class="fd">
  <div class="fd-bar"><button id="fd-up" title="Parent folder">__UP__ Up</button><span class="fd-path" id="fd-path"></span></div>
  <div class="fd-main"><div class="fd-tree" id="fd-tree"></div><div class="fd-files" id="fd-files"></div></div>
  <div class="fd-name"><b>Name</b><input type="text" id="fd-name"><button id="fd-ok" class="fd-ok">OK</button></div>
  <div class="fd-msg" id="fd-msg"></div>
</div>
"""

# the dialog text box keeps newlines (pre-wrap), so the page is written on one line
_PAGE = "".join(line.strip() for line in _PAGE.splitlines()).replace("__UP__", htmldesk.icon("up", 16))

MARKDOWN_SUFFIXES = (".md", ".markdown")


def _subfolders(path, limit=500):
    """The visible folders inside ``path`` (empty when it cannot be read)."""
    found = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir():
                        found.append(Path(entry.path))
                except OSError:
                    pass
    except OSError:
        return []
    return sorted(found, key=lambda p: p.name.lower())[:limit]


def _files(path, limit=300):
    found = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_file():
                        found.append(entry.name)
                except OSError:
                    pass
    except OSError:
        return []
    return sorted(found, key=str.lower)[:limit]


def _attr(value):
    return html.escape(str(value), quote=True)


class FileDialog(Dialog):
    """The dialog itself. ``cwd`` is the folder shown, ``name`` the file name typed.
    ``mode`` is ``"save"`` or ``"open"`` (only the title and the button differ)."""

    def __init__(self, cwd, name, parent=None, message="", mode="save"):
        label, title = ("Open", "Open file") if mode == "open" else ("Save", "Save as")
        # The dialog's own button row is hidden: the button sits next to the name field instead, and
        # closing the window (or Escape) is the cancel.
        super().__init__("", {label: True}, default=label, title=title,
                         parent=parent, width=680, height=410, sound=False, icon=None)
        self.mode = mode
        self.cwd = Path(cwd)
        self.name = name
        self.home = Path.home()
        self.expanded = set(self.cwd.parents) | {self.cwd}
        self["text"].inner_html = _PAGE
        self["buttons"].set_attribute("style", "display:none")
        self["fd-ok"].inner_text = label
        self["fd-ok"].add_event_listener(EventType.CLICK, lambda e: self._pressed(True, e))
        self["fd-name"].value = name
        self["fd-msg"].inner_text = message
        self["text"].add_event_listener(EventType.CLICK, self._clicked)
        self["text"].add_event_listener(EventType.DOUBLE_CLICK, self._double_clicked)
        self.render()
        self.scroll_to_current()
        self["fd-name"].focus()

    # --- drawing ---------------------------------------------------------------------------
    def render(self):
        self["fd-path"].inner_text = str(self.cwd)
        self["fd-tree"].inner_html = "".join(
            self._node("Home", self.home, 0) + self._node("File system", Path("/"), 0)
        )
        typed = self["fd-name"].value.strip()
        rows = []
        for file_name in _files(self.cwd):
            classes = "fd-file"
            if file_name == typed:
                classes += " cur"
            kind = "markdown"
            if not file_name.lower().endswith(MARKDOWN_SUFFIXES):
                classes += " dim"
                kind = "file"
            rows.append(f'<span class="{classes}" data-file="{_attr(file_name)}">'
                        f'{htmldesk.icon(kind, 16)}{html.escape(file_name)}</span>')
        self["fd-files"].inner_html = "".join(rows) or '<span class="fd-file dim">(no files)</span>'

    def scroll_to_current(self):
        """Scroll the folder tree so that the shown folder is visible."""
        tree = self["fd-tree"]
        row = tree.query_selector(".nm.cur")
        if row is None:
            return
        offset = row.get_bounding_client_rect().y - tree.get_bounding_client_rect().y + tree.scroll_top
        tree.scroll_top = max(0.0, offset - 60)

    def _node(self, label, path, depth):
        opened = path in self.expanded
        children = _subfolders(path) if opened else []
        has_children = bool(children) or (not opened and bool(_subfolders(path, limit=1)))
        arrow = htmldesk.icon("chevron-down" if opened else "chevron-right", 16) if has_children else ""
        current = " cur" if path == self.cwd else ""
        out = [
            f'<div class="fd-row" style="padding-left:{4 + depth * 16}px">'
            f'<span class="tw" data-toggle="{_attr(path)}">{arrow}</span>'
            f'<span class="nm{current}" data-dir="{_attr(path)}">'
            f'{htmldesk.icon("home" if path == self.home else "folder", 16)}{html.escape(label)}</span></div>'
        ]
        for child in children:
            out.append(self._node(child.name, child, depth + 1))
        return "".join(out)

    # --- events ----------------------------------------------------------------------------
    def _clicked(self, e):
        target = e.target
        if target is None:
            return
        for selector, handler in (("[data-toggle]", self._toggle), ("[data-dir]", self._go),
                                  ("[data-file]", self._pick), ("#fd-up", self._up)):
            hit = target.closest(selector)
            if hit is not None:
                handler(hit)
                return

    def _double_clicked(self, e):
        """Double-clicking a file in the open dialog opens it."""
        hit = e.target.closest("[data-file]") if e.target is not None else None
        if hit is not None and self.mode == "open":
            self._pick(hit)
            self._pressed(True, e)

    def _toggle(self, element):
        path = Path(element.get_attribute("data-toggle"))
        if path in self.expanded:
            self.expanded.discard(path)
        else:
            self.expanded.add(path)
        self.render()

    def _go(self, element):
        self.go(Path(element.get_attribute("data-dir")))

    def go(self, path):
        """Show another folder (and open its ancestors in the tree)."""
        self.cwd = Path(path)
        self.expanded |= set(self.cwd.parents) | {self.cwd}
        self["fd-msg"].inner_text = ""
        self.render()

    def _up(self, element):
        if self.cwd.parent != self.cwd:
            self.go(self.cwd.parent)

    def _pick(self, element):
        name = element.get_attribute("data-file")
        self["fd-name"].value = name
        self["fd-msg"].inner_text = ""
        # only the highlight changes: the rows stay, so a double click lands on the same element
        for row in self["fd-files"].query_selector_all(".fd-file"):
            if row.get_attribute("data-file") == name:
                row.class_list.add("cur")
            else:
                row.class_list.remove("cur")

    def _finish(self, value):
        if not self._finished:
            self.name = self["fd-name"].value.strip()
        super()._finish(value)


def _size_text(size):
    """``1536`` -> ``"1.5 KB"``."""
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} bytes" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024


class OverwriteDialog(Dialog):
    """Asks whether an existing file may be replaced. ``await OverwriteDialog(path, new_size, parent=w).show()``
    gives ``True`` (replace) or ``False`` (choose another name; closing the window counts as that too)."""

    def __init__(self, target, new_size=None, parent=None):
        target = Path(target)
        super().__init__("", {"Replace": True, "Choose another name": False}, default="Choose another name",
                         title="Confirm Save As", parent=parent, width=500, height=235,
                         sound=SystemSound.WARNING, icon="warning")
        self.target = target
        try:
            info = target.stat()
            existing = f"{_size_text(info.st_size)}, changed {datetime.datetime.fromtimestamp(info.st_mtime):%Y-%m-%d %H:%M}"
        except OSError:
            existing = "unknown"
        rows = [("Existing file", existing)]
        if new_size is not None:
            rows.append(("New content", _size_text(new_size)))
        table = "".join(f'<tr><td class="ow-key">{html.escape(k)}</td><td>{html.escape(v)}</td></tr>' for k, v in rows)
        self["text"].inner_html = "".join((
            '<style>.ow { white-space: normal; }',
            '.ow-path { font-family: "Noto Sans Mono", monospace; font-size: 13px; color: var(--muted); margin: 4px 0 10px; }',
            '.ow-note { font-size: 13px; color: var(--muted); margin-top: 10px; } .ow-key { color: var(--muted); padding-right: 14px; }</style>',
            '<div class="ow">',
            f'<b>{html.escape(target.name)}</b> already exists.',
            f'<div class="ow-path">{html.escape(str(target.parent))}</div>',
            f'<table>{table}</table>',
            '<div class="ow-note">Replacing it cannot be undone.</div></div>',
        ))


async def choose_open_path(start, parent=None):
    """Ask for an existing file with :class:`FileDialog`. Returns its ``Path`` or ``None``."""
    start = Path(start)
    cwd = start if start.is_dir() else (start.parent if start.parent.is_dir() else Path.home())
    name = ""
    message = ""
    while True:
        dialog = FileDialog(cwd, name, parent=parent, message=message, mode="open")
        if not await dialog.show():
            return None
        cwd, name = dialog.cwd, dialog.name
        if not name:
            message = "Pick a file."
            continue
        target = cwd / name
        if not target.is_file():
            message = f"{name} is not an existing file in this folder."
            continue
        return target


async def choose_save_path(start, parent=None, current=None, size=None):
    """Ask for a file name with :class:`FileDialog`. Returns the chosen ``Path`` or ``None``.
    An existing file is only replaced after a confirmation (``current``, the open file, is not asked about); ``size`` is the byte size of what will be written."""
    start = Path(start)
    cwd = start.parent if start.parent.is_dir() else Path.home()
    name = start.name
    message = ""
    while True:
        dialog = FileDialog(cwd, name, parent=parent, message=message)
        if not await dialog.show():
            return None
        cwd, name = dialog.cwd, dialog.name
        if not name or "/" in name:
            message = "Type a file name (without a folder)."
            continue
        if not Path(name).suffix:
            name += ".md"
        target = cwd / name
        if target.is_dir():
            message = f"{name} is a folder."
            continue
        if target.exists() and target != current:
            replace = await OverwriteDialog(target, size, parent=parent).show()
            if not replace:
                message = ""
                continue
        return target
