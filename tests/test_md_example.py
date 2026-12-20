"""examples/markdown: Save as (the file picker is replaced by a fixed answer)."""

import asyncio
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("HTMLDESK_AUDIO", "null")

PATH = Path(__file__).resolve().parents[1] / "examples" / "markdown" / "app.py"
spec = importlib.util.spec_from_file_location("markdown_example_t", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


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


class FileDialogTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name).resolve()
        (self.root / "sub" / "inner").mkdir(parents=True)
        (self.root / "notes.md").write_text("x")
        (self.root / "image.png").write_text("x")
        (self.root / "sub" / "deep.md").write_text("x")
        (self.root / ".hidden").mkdir()
        self.fd = sys.modules["file_dialog"]

    def tearDown(self):
        self.folder.cleanup()

    def test_tree_files_and_name(self):
        dialog = self.fd.FileDialog(self.root, "draft.md")
        tree = dialog["fd-tree"]
        self.assertEqual(tree.query_selector(".nm.cur").inner_text, self.root.name)
        self.assertIsNotNone(tree.query_selector(f'[data-dir="{self.root / "sub"}"]'))
        self.assertIsNone(tree.query_selector(f'[data-dir="{self.root / ".hidden"}"]'))   # hidden folders are not listed
        files = [e.inner_text for e in dialog["fd-files"].query_selector_all(".fd-file")]
        self.assertEqual(files, ["image.png", "notes.md"])
        dialog.go(self.root / "sub")
        self.assertEqual(dialog.cwd, self.root / "sub")
        self.assertEqual([e.inner_text for e in dialog["fd-files"].query_selector_all(".fd-file")], ["deep.md"])
        self.assertIsNotNone(dialog["fd-tree"].query_selector(f'[data-dir="{self.root / "sub" / "inner"}"]'))
        dialog._up(None)
        self.assertEqual(dialog.cwd, self.root)
        dialog._pick(dialog["fd-files"].query_selector('[data-file="notes.md"]'))
        self.assertEqual(dialog["fd-name"].value, "notes.md")
        dialog._finish(True)
        self.assertEqual(dialog.name, "notes.md")
        dialog.close()

    def test_toggle_collapses_and_expands(self):
        dialog = self.fd.FileDialog(self.root, "a.md")
        sub = self.root / "sub"
        dialog._toggle(dialog["fd-tree"].query_selector(f'[data-toggle="{sub}"]'))
        self.assertIsNotNone(dialog["fd-tree"].query_selector(f'[data-dir="{sub / "inner"}"]'))
        dialog._toggle(dialog["fd-tree"].query_selector(f'[data-toggle="{sub}"]'))
        self.assertIsNone(dialog["fd-tree"].query_selector(f'[data-dir="{sub / "inner"}"]'))
        dialog.close()

    def test_choose_adds_suffix_and_asks_before_replacing(self):
        answers = iter([("one", True), ("notes.md", True), ("other", True)])
        dialogs = []
        real_show = self.fd.FileDialog.show

        def fake_show(dialog, callback=None):
            name, ok = next(answers)
            dialog["fd-name"].value = name
            dialog._finish(ok)
            dialogs.append(dialog)
            future = asyncio.get_event_loop().create_future()
            future.set_result(ok)
            return future

        class Confirm:
            def __init__(self, *args, **kw):
                pass

            def show(self):
                future = asyncio.get_event_loop().create_future()
                future.set_result(False)       # "Cancel": do not replace
                return future

        self.fd.FileDialog.show = fake_show
        real_dialog = self.fd.OverwriteDialog
        self.fd.OverwriteDialog = Confirm
        try:
            async def run():
                first = await self.fd.choose_save_path(self.root / "start.md")
                # "notes.md" exists: the confirmation says no, so the dialog comes back and "other" is used
                second = await self.fd.choose_save_path(self.root / "start.md")
                return first, second

            first, second = asyncio.run(run())
        finally:
            self.fd.FileDialog.show = real_show
            self.fd.OverwriteDialog = real_dialog
            for d in dialogs:
                d.close()
        self.assertEqual(first, self.root / "one.md")
        self.assertEqual(second, self.root / "other.md")


    def test_open_mode(self):
        dialog = self.fd.FileDialog(self.root, "", mode="open")
        self.assertEqual(dialog.title, "Open file")
        dialog._pick(dialog["fd-files"].query_selector('[data-file="notes.md"]'))
        dialog._finish(True)
        self.assertEqual(dialog.name, "notes.md")
        dialog.close()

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
        class Ev:
            def __init__(self, target):
                self.target = target

        for mode, expect_done in (("open", True), ("save", False)):
            dialog = self.fd.FileDialog(self.root, "", mode=mode)
            row = dialog["fd-files"].query_selector('[data-file="notes.md"]')
            dialog._double_clicked(Ev(row))
            self.assertEqual(dialog._finished, expect_done, mode)
            if expect_done:
                self.assertEqual(dialog.name, "notes.md")
            dialog.close()

    def test_dialog_has_a_single_inline_button(self):
        dialog = self.fd.FileDialog(self.root, "", mode="open")
        self.assertEqual(dialog["fd-ok"].inner_text, "Open")
        self.assertEqual(len(dialog["buttons"].query_selector_all("button")), 1)   # hidden row, no Cancel button
        dialog.close()

    def test_choose_open_path_only_accepts_existing_files(self):
        answers = iter(["", "missing.md", "sub", "notes.md"])
        messages = []
        real_show = self.fd.FileDialog.show
        real_init = self.fd.FileDialog.__init__

        def fake_init(dialog, cwd, name, parent=None, message="", mode="save"):
            messages.append(message)
            real_init(dialog, cwd, name, parent=parent, message=message, mode=mode)

        def fake_show(dialog, callback=None):
            dialog["fd-name"].value = next(answers)
            dialog._finish(True)
            future = asyncio.get_event_loop().create_future()
            future.set_result(True)
            return future

        self.fd.FileDialog.show, self.fd.FileDialog.__init__ = fake_show, fake_init
        try:
            result = asyncio.run(self.fd.choose_open_path(self.root))
        finally:
            self.fd.FileDialog.show, self.fd.FileDialog.__init__ = real_show, real_init
        self.assertEqual(result, self.root / "notes.md")
        self.assertEqual(len(messages), 4)
        self.assertTrue(all(messages[1:]))          # each retry explains what was wrong


if __name__ == "__main__":
    unittest.main()
