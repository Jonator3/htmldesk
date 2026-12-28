"""Live markdown editor with a sample that uses every supported markdown feature.

    python examples/markdown/app.py [file.md]

The text on the left is rendered on the right with ``element.set_markdown()`` after every key press.
The Settings button opens a second view (theme, font size, start layout, safe mode) that is stored with
``htmldesk.settings`` and bound to its fields with ``bind_setting()``.
"""

import asyncio
import html
import os
import shutil
import subprocess
import sys
from pathlib import Path

import htmldesk
from htmldesk import EventType, Frame, Window, on

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from file_dialog import choose_open_path, choose_save_path  # noqa: E402
SAMPLE = (HERE / "sample.md").read_text(encoding="utf-8")

htmldesk.settings.define("view_mode", default="both", choices=["source", "both", "preview"])
htmldesk.settings.define("editor_font_size", default=13, type=int)
htmldesk.settings.define("safe_html", default=False, type=bool)
htmldesk.settings.css_var("editor_font_size", "--editor-font-size", "px")


class Editor(Frame):
    """editor.html: the two panes."""

    def setup(self):
        self["src"].value = self.window.text
        self.show_document(self.window.doc_name, bool(self.window.history))
        self.set_mode(htmldesk.settings["view_mode"])
        self.refresh()

    def refresh(self):
        text = self["src"].value
        self.window.text_changed(text)
        self["preview"].set_markdown(text, safe=htmldesk.settings["safe_html"], source_lines=True)
        self["count"].inner_text = f"{len(text.splitlines())} lines, {len(text.split())} words"

    def show_text(self, text):
        """Put new text (loaded from disk) into the editor without writing it back."""
        self["src"].value = text
        self["preview"].set_markdown(text, safe=htmldesk.settings["safe_html"], source_lines=True)
        self["count"].inner_text = f"{len(text.splitlines())} lines, {len(text.split())} words"

    def set_mode(self, mode):
        """``"source"``, ``"both"`` or ``"preview"``: which side is shown."""
        panes = self["panes"]
        for name in ("source-only", "preview-only"):
            panes.class_list.remove(name)
        if mode != "both":
            panes.class_list.add(f"{mode}-only")
        for name in ("source", "both", "preview"):
            self[f"mode-{name}"].class_list.toggle("active", name == mode)

    @on([EventType.INPUT, EventType.CHANGE], "src")
    def edited(self, e):
        self.refresh()

    @on(EventType.CLICK, "mode-source")
    def show_source(self, e):
        self.set_mode("source")

    @on(EventType.CLICK, "mode-both")
    def show_both(self, e):
        self.set_mode("both")

    @on(EventType.CLICK, "mode-preview")
    def show_preview(self, e):
        self.set_mode("preview")

    # --- from the preview to the source ------------------------------------------------------
    @on(EventType.CONTEXT_MENU, "preview")
    def preview_menu(self, e):
        self.close_menu(e)
        self.clicked_line = self.source_line(e.target, e.client_y)
        if self.clicked_line is None:
            return
        e.prevent_default()
        self.show_menu(e.client_x, e.client_y)

    def show_menu(self, x, y):
        menu = self["preview-menu"]
        menu.set_attribute("style", "left: 0; top: 0")
        menu.class_list.remove("hidden")
        size = menu.get_bounding_client_rect()   # measured away from the edges, where it would shrink
        room = self.query_selector(".app").get_bounding_client_rect()
        left = max(min(x, room.width - size.width), 0)
        top = max(min(y, room.height - size.height), 0)
        menu.set_attribute("style", f"left: {left}px; top: {top}px")

    @on(EventType.CLICK, selector=".app")
    def close_menu(self, e=None):
        self["preview-menu"].class_list.add("hidden")

    @on(EventType.SCROLL, "preview")
    def preview_scrolled(self, e):
        self.close_menu()   # it would point at another line

    @on(EventType.CLICK, "go-to-source")
    def go_to_source(self, e):
        self.close_menu()
        line = self.clicked_line
        if self["panes"].class_list.contains("preview-only"):
            self.set_mode("both")
        lines = self["src"].value.split("\n")
        start = sum(len(text) + 1 for text in lines[:line])
        self["src"].focus()
        self["src"].select_text(start, start + len(lines[line]))

    @staticmethod
    def source_line(element, y):
        """The line (from 0) that a part of the preview came from: ``data-sourcepos`` is "line:column-line:column"."""
        element = element.closest("[data-sourcepos]")
        if element is None:
            return None
        first, last = (int(place.split(":")[0]) - 1 for place in element.get_attribute("data-sourcepos").split("-"))
        code = element.closest("pre")
        if code is None:
            return first
        text = code.query_selector("code") or code   # one element for all lines, so count the rows
        box, rows = text.get_bounding_client_rect(), text.text_content.rstrip("\n").count("\n") + 1
        if box.height <= 0:   # an empty block has no rows to choose from
            return first
        row = min(max(int((y - box.y) / box.height * rows), 0), rows - 1)
        return min(first + row + (1 if last - first >= rows else 0), last)   # one more below a ``` line

    @on(EventType.CLICK, "settings")
    def open_settings(self, e):
        self.window.navigate("settings.html", target="main")

    @on(EventType.CLICK, "open-file")
    def open_clicked(self, e):
        htmldesk.create_task(self.window.open_file())

    @on(EventType.CLICK, "save-as")
    def save_as_clicked(self, e):
        htmldesk.create_task(self.window.save_as())

    @on(EventType.CLICK, "nav-back")
    def back_clicked(self, e):
        self.window.go_back()

    def show_document(self, name, can_go_back):
        self["doc-title"].inner_text = name
        self["nav-back"].disabled = not can_go_back

    def message(self, text):
        self["count"].inner_text = text

    def task_toggled(self, e):
        """A checkbox in the preview was clicked: the source text follows (the preview already shows it)."""
        if e.element in self.query_selector_all("#preview"):
            self["src"].value = e.markdown
            self.window.text_changed(e.markdown)
            self["count"].inner_text = f"task {e.index + 1} {'checked' if e.checked else 'unchecked'}"


class Settings(Frame):
    """settings.html: every field is bound to a setting, so there is no handler code for them."""

    def setup(self):
        for name in ("light", "dark", "system"):
            self[f"theme-{name}"].bind_setting("theme")
        self["font-size"].bind_setting("editor_font_size")
        for name in ("source", "both", "preview"):
            self[f"view-{name}"].bind_setting("view_mode")
        self["safe"].bind_setting("safe_html")
        self.show_domains()

    def show_domains(self, message=""):
        rows = "".join(
            f'<li class="builtin"><span class="name">{html.escape(d)}</span><span>built in</span></li>'
            for d in htmldesk.get_trusted_domains(True)[:2]
        ) + "".join(
            f'<li><span class="name">{html.escape(d)}</span>'
            f'<button class="remove-domain" data-domain="{html.escape(d)}">{htmldesk.icon("delete", 16)} Remove</button></li>'
            for d in htmldesk.get_trusted_domains()
        )
        self["domains"].inner_html = rows
        self["domain-msg"].inner_text = message

    def add_domain(self):
        try:
            name = htmldesk.add_trusted_domain(self["domain"].value)
        except ValueError:
            self.show_domains("That is not a domain name.")
            return
        self["domain"].value = ""
        self.show_domains(f"Added {name}.")

    @on(EventType.CLICK, "add-domain")
    def add_clicked(self, e):
        self.add_domain()

    @on(EventType.KEY_DOWN, "domain")
    def domain_key(self, e):
        if e.key == "Enter":
            self.add_domain()

    @on(EventType.CLICK, selector=".remove-domain")
    def remove_clicked(self, e):
        name = e.current_target.get_attribute("data-domain")
        htmldesk.remove_trusted_domain(name)
        self.show_domains(f"Removed {name}.")

    @on(EventType.CLICK, "back")
    def back(self, e):
        self.window.back(target="main")


def _run_picker(command):
    done = subprocess.run(command, capture_output=True, text=True)
    return done.stdout.strip() or None if done.returncode == 0 else None


class App(Window):
    controllers = {"editor.html": Editor, "settings.html": Settings}
    own_file_dialog = False   # True: always use the in-app Save as dialog (``--own-file-dialog``)
    text = SAMPLE   # the editor text lives here, so it survives a visit to the settings view

    def __init__(self, path=None):
        title = "Markdown editor"
        if path is not None:
            self.text = Path(path).read_text(encoding="utf-8")   # before the window builds its views
            title = f"{Path(path).name} - {title}"
        self.path = None if path is None else Path(path)
        self._disk_text = self.text
        self._disk_stamp = self._stamp()
        self._save_task = None
        self.history = []            # (path, text) of the documents we came from
        super().__init__(HERE / "views", "index.html", title=title, width=1200, height=800)
        self.add_event_listener(EventType.MARKDOWN_CHANGED, self.on_task)
        self.add_event_listener(EventType.LINK_CLICKED, self.on_link)
        self.add_event_listener(EventType.KEY_DOWN, self.on_key)
        htmldesk.create_task(self._watch())

    # --- links between documents -------------------------------------------------------------
    @property
    def doc_name(self):
        return "Markdown editor" if self.path is None else self.path.name

    def on_link(self, e):
        """A link in the preview was clicked (flag ``no_navigation``): a link to a markdown file loads it."""
        href = e.href.split("#", 1)[0].split("?", 1)[0]
        if not href or "://" in href or href.startswith(("mailto:", "/")):
            return
        if not href.lower().endswith((".md", ".markdown")):
            return
        base = HERE if self.path is None else self.path.parent
        target = (base / href).resolve()
        editor = self.views["main"]
        if not target.is_file():
            if isinstance(editor, Editor):
                editor.message(f"no such file: {href}")
            return
        self.open_document(target)

    def open_document(self, path, remember=True):
        """Show another markdown file (the current one is saved first)."""
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            editor = self.views["main"]
            if isinstance(editor, Editor):
                editor.message(f"cannot open {Path(path).name}: {error}")
            return
        self.save()
        if remember:
            self.history.append((self.path, self.text))
        self._load(None if path is None else Path(path), text)

    def go_back(self):
        if not self.history:
            return
        path, text = self.history.pop()
        if path is not None:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                pass
        self.save()
        self._load(path, text)

    def _load(self, path, text):
        if self._save_task is not None:
            self._save_task.cancel()
            self._save_task = None
        self.path = path
        self.text = text
        self._disk_text = text
        self._disk_stamp = self._stamp()
        self.title = f"{self.doc_name} - Markdown editor" if path else "Markdown editor"
        try:
            editor = self.views["main"]
        except KeyError:
            editor = None
        if isinstance(editor, Editor):
            editor.show_text(text)
            editor.show_document(self.doc_name, bool(self.history))

    async def _ask_path(self, mode):
        """Let the user pick a file: the desktop's own dialog (kdialog or zenity), else the in-app one."""
        start = self.path or (Path.cwd() if mode == "open" else Path.cwd() / "untitled.md")
        kdialog, zenity = shutil.which("kdialog"), shutil.which("zenity")
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
        if self.own_file_dialog:
            kdialog = zenity = None
        filters = "*.md *.markdown|Markdown files\n*|All files"
        if kdialog and (("KDE" in desktop) or not zenity):
            option = "--getopenfilename" if mode == "open" else "--getsavefilename"
            command = [kdialog, option, str(start), filters]
        elif zenity:
            command = [zenity, "--file-selection", f"--filename={start}",
                       "--title=" + ("Open file" if mode == "open" else "Save as")]
            if mode == "save":
                command[2:2] = ["--save", "--confirm-overwrite"]
        else:
            if mode == "open":
                chosen = await choose_open_path(start, parent=self)
            else:
                chosen = await choose_save_path(start, parent=self, current=self.path,
                                                size=len(self.text.encode("utf-8")))
            return None if chosen is None else str(chosen)
        return await asyncio.get_running_loop().run_in_executor(None, _run_picker, command)

    async def ask_save_path(self):
        """The file name to save to, or ``None``."""
        return await self._ask_path("save")

    async def ask_open_path(self):
        """The file to open, or ``None``."""
        return await self._ask_path("open")

    async def open_file(self):
        """Pick a markdown file and show it (the current one is saved first; Alt+Left comes back)."""
        answer = await self.ask_open_path()
        if not answer:
            return False
        target = Path(answer).expanduser()
        if not target.is_file():
            editor = self.views["main"]
            if isinstance(editor, Editor):
                editor.message(f"no such file: {target.name}")
            return False
        if self.path is not None and target.resolve() == self.path.resolve():
            return True
        self.open_document(target.resolve())
        return True

    async def save_as(self):
        """Write the text to a new file and carry on with that file: from now on the editor syncs with it."""
        answer = await self.ask_save_path()
        if not answer:
            return False
        target = Path(answer).expanduser()
        if not target.suffix:
            target = target.with_suffix(".md")
        editor = self.views["main"]
        try:
            if self._save_task is not None:
                self._save_task.cancel()
                self._save_task = None
            self.save()
            temp = target.with_name(f".{target.name}.htmldesk-tmp")
            temp.write_text(self.text, encoding="utf-8")
            os.replace(temp, target)
        except OSError as error:
            if isinstance(editor, Editor):
                editor.message(f"cannot save {target.name}: {error}")
            return False
        self._load(target.resolve(), self.text)
        return True

    def on_key(self, e):
        if e.alt_key and e.key == "ArrowLeft":
            self.go_back()
        elif e.key == "Escape" and isinstance(self.views["main"], Editor):
            self.views["main"].close_menu()

    # --- keeping the file and the editor in sync ---------------------------------------------
    def _stamp(self):
        try:
            st = self.path.stat()
            return (st.st_mtime_ns, st.st_size)
        except (OSError, AttributeError):
            return None

    def text_changed(self, text):
        """The editor text changed: remember it and save it to the file shortly after the last key."""
        self.text = text
        if self.path is None or text == self._disk_text:
            return
        if self._save_task is not None:
            self._save_task.cancel()
        self._save_task = htmldesk.create_task(self._save_later())

    async def _save_later(self):
        await asyncio.sleep(0.4)
        self._save_task = None
        self.save()

    def save(self):
        """Write the text to the file (atomically, so other programs never see half a file)."""
        if self.path is None or self.text == self._disk_text:
            return
        temp = self.path.with_name(f".{self.path.name}.htmldesk-tmp")
        try:
            temp.write_text(self.text, encoding="utf-8")
            os.replace(temp, self.path)
        except OSError as error:
            print(f"cannot save {self.path}: {error}")
            return
        self._disk_text = self.text
        self._disk_stamp = self._stamp()

    async def _watch(self):
        """Poll the file; when another program changed it, load the new text into the editor."""
        while self.is_open:
            await asyncio.sleep(0.4)
            stamp = self._stamp()
            if stamp is None or stamp == self._disk_stamp:
                continue
            try:
                text = self.path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue                      # half-written or unreadable: try again next time
            self._disk_stamp = stamp
            if text == self._disk_text:
                continue
            self._disk_text = text
            if self._save_task is not None:   # the disk version wins over keystrokes not saved yet
                self._save_task.cancel()
                self._save_task = None
            self.text = text
            try:
                frame = self.views["main"]
            except KeyError:
                frame = None
            if isinstance(frame, Editor):
                frame.show_text(text)

    def _on_closed(self):
        if self._save_task is not None:
            self._save_task.cancel()
            self._save_task = None
        self.save()

    def on_task(self, e):
        self.views["main"].task_toggled(e)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Live markdown editor.")
    parser.add_argument("file", nargs="?", help="a markdown file to open (default: the feature sample)")
    parser.add_argument("--own-file-dialog", action="store_true",
                        help="use the in-app Save as dialog even when kdialog or zenity exist (for testing)")
    args = parser.parse_args()
    App.own_file_dialog = args.own_file_dialog
    htmldesk.set_icon(HERE / "icon.svg")
    htmldesk.set_app_id("org.example.markdown-editor")   # first: it loads the saved settings the views read
    try:
        window = App(args.file)
    except (OSError, UnicodeDecodeError) as error:
        parser.exit(1, f"cannot open {args.file}: {error}\n")
    htmldesk.run()
