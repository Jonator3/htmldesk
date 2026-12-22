"""examples/markdown: Save as (the file picker is replaced by a fixed answer)."""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

import htmldesk
from htmldesk.testing import AppTestCase

from examples_loader import load_example

os.environ.setdefault("HTMLDESK_AUDIO", "null")

module = load_example("markdown")


class SaveAsTest(unittest.TestCase):
    def test_save_as_switches_to_the_new_file(self):
        with tempfile.TemporaryDirectory() as folder:
            window = module.App()
            target = Path(folder) / "copy"          # no suffix: .md is added

            async def pick():
                return str(target)

            window.ask_save_path = pick
            window.text = "# saved\n"
            self.assertTrue(asyncio.run(window.save_as()))
            real = Path(folder).resolve() / "copy.md"
            self.assertEqual(window.path, real)
            self.assertEqual(real.read_text(), "# saved\n")
            self.assertEqual(window.title, "copy.md - Markdown editor")
            self.assertEqual(window.views["main"]["doc-title"].inner_text, "copy.md")
            # from now on edits go to the new file
            window.text_changed("# changed\n")
            window.save()
            self.assertEqual(real.read_text(), "# changed\n")
            window.close()

    def test_cancel_changes_nothing(self):
        window = module.App()

        async def pick():
            return None

        window.ask_save_path = pick
        self.assertFalse(asyncio.run(window.save_as()))
        self.assertIsNone(window.path)
        window.close()


class FileDialogTest(AppTestCase):
    size = None

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name).resolve()
        (self.root / "sub" / "inner").mkdir(parents=True)
        (self.root / "notes.md").write_text("x")
        (self.root / "image.png").write_text("x")
        (self.root / "sub" / "deep.md").write_text("x")
        (self.root / ".hidden").mkdir()
        self.fd = sys.modules["file_dialog"]

    def show(self, *args, **kwargs):
        dialog = self.fd.FileDialog(*args, **kwargs)
        dialog.show(callback=lambda value: None)
        return dialog

    def files(self, dialog):
        return [e.inner_text for e in dialog["fd-files"].query_selector_all(".fd-file")]

    def part(self, dialog, attribute, value):
        return dialog.query_selector(f'[data-{attribute}="{value}"]')

    def test_tree_files_and_name(self):
        dialog = self.show(self.root, "draft.md")
        self.assertEqual(dialog["fd-tree"].query_selector(".nm.cur").inner_text, self.root.name)
        self.assertIsNotNone(self.part(dialog, "dir", self.root / "sub"))
        self.assertIsNone(self.part(dialog, "dir", self.root / ".hidden"))      # hidden folders are not listed
        self.assertEqual(self.files(dialog), ["image.png", "notes.md"])
        self.click(self.part(dialog, "dir", self.root / "sub"))
        self.assertEqual((dialog.cwd, self.files(dialog)), (self.root / "sub", ["deep.md"]))
        self.assertIsNotNone(self.part(dialog, "dir", self.root / "sub" / "inner"))
        self.click(dialog["fd-up"])
        self.assertEqual(dialog.cwd, self.root)
        self.click(self.part(dialog, "file", "notes.md"))
        self.assertEqual(dialog["fd-name"].value, "notes.md")
        self.click(dialog["fd-ok"])
        self.assertEqual((dialog.name, dialog.closed), ("notes.md", True))

    def test_toggle_collapses_and_expands(self):
        dialog = self.show(self.root, "a.md")
        sub = self.root / "sub"
        self.click(self.part(dialog, "toggle", sub))
        self.assertIsNotNone(self.part(dialog, "dir", sub / "inner"))
        self.click(self.part(dialog, "toggle", sub))
        self.assertIsNone(self.part(dialog, "dir", sub / "inner"))

    def enter_name(self, name):
        dialog = self.dialog()
        self.click(dialog["fd-name"])
        self.press("a", ctrl=True)
        if name:
            self.type(name)
        else:
            self.press("Backspace")
        self.click(dialog["fd-ok"])

    async def test_choose_adds_suffix_and_asks_before_replacing(self):
        first = htmldesk.create_task(self.fd.choose_save_path(self.root / "start.md"))
        await self.settle()
        self.enter_name("one")
        self.assertEqual(await first, self.root / "one.md")
        second = htmldesk.create_task(self.fd.choose_save_path(self.root / "start.md"))
        await self.settle()
        self.enter_name("notes.md")                  # exists: asked first
        await self.settle()
        self.dialog().press_button("Choose another name")
        await self.settle()
        self.enter_name("other")
        self.assertEqual(await second, self.root / "other.md")

    async def test_choose_open_path_only_accepts_existing_files(self):
        chosen = htmldesk.create_task(self.fd.choose_open_path(self.root))
        messages = []
        for name in ("", "missing.md", "sub", "notes.md"):
            await self.settle()
            messages.append(self.dialog()["fd-msg"].inner_text)
            self.enter_name(name)
        self.assertEqual(await chosen, self.root / "notes.md")
        self.assertEqual(messages[0], "")
        self.assertTrue(all(messages[1:]))           # each retry explains what was wrong

    def test_open_mode(self):
        dialog = self.show(self.root, "", mode="open")
        self.assertEqual(dialog.title, "Open file")
        self.click(self.part(dialog, "file", "notes.md"))
        self.click(dialog["fd-ok"])
        self.assertEqual(dialog.name, "notes.md")

    def test_overwrite_dialog_shows_both_files(self):
        dialog = self.fd.OverwriteDialog(self.root / "notes.md", new_size=2048)
        text = dialog["text"].inner_text
        self.assertIn("notes.md already exists", text)
        self.assertIn("1 bytes", text)          # the existing file holds "x"
        self.assertIn("2.0 KB", text)
        self.assertEqual(dialog._values, [True, False])
        self.assertEqual(dialog._default, 1)     # the safe answer is the default
        dialog.close()

    def test_size_text(self):
        self.assertEqual(self.fd._size_text(10), "10 bytes")
        self.assertEqual(self.fd._size_text(1536), "1.5 KB")
        self.assertEqual(self.fd._size_text(5 * 1024 * 1024), "5.0 MB")

    def test_double_click_opens_only_in_open_mode(self):
        for mode, expect_done in (("open", True), ("save", False)):
            dialog = self.show(self.root, "", mode=mode)
            self.double_click(self.part(dialog, "file", "notes.md"))
            self.assertEqual(dialog.closed, expect_done, mode)
            if expect_done:
                self.assertEqual(dialog.name, "notes.md")
            dialog.close()

    def test_dialog_has_a_single_inline_button(self):
        dialog = self.fd.FileDialog(self.root, "", mode="open")
        self.assertEqual(dialog["fd-ok"].inner_text, "Open")
        self.assertEqual(len(dialog["buttons"].query_selector_all("button")), 1)   # hidden row, no Cancel button
        dialog.close()


if __name__ == "__main__":
    unittest.main()
