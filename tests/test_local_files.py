import io
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from jarvis import Assistant, main
from local_files import LocalFiles


class LocalFilesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        parent = Path(temp.name)
        self.root = parent / "Documents"
        self.root.mkdir()
        self.sub = self.root / "College"
        self.sub.mkdir()
        self.resume = self.sub / "Resume Final.pdf"
        self.resume.write_bytes(b"%PDF")
        self.notes = self.sub / "Class Notes.txt"
        self.notes.write_text("Notes for Tuesday", encoding="utf-8")
        self.private = parent / "private"
        self.private.mkdir()
        (self.private / "Private Resume.pdf").write_bytes(b"%PDF")
        self.opener = Mock()
        self.files = LocalFiles([self.root], self.opener)
        self.app = Assistant(parent / "assistant.txt", files=self.files)

    def test_find_and_open_uses_numbered_result(self):
        found = self.app.handle("Jarvis find file resume")
        self.assertIn("1. Documents/College/Resume Final.pdf", found.message)
        self.assertNotIn("Private Resume", found.message)
        reply = self.app.handle("open result one")
        self.assertEqual(reply.message, "Opened Resume Final.pdf.")
        self.opener.assert_called_once_with(self.resume)
        self.assertFalse(reply.allow_speech)

    def test_file_lookup_only_opt_in(self):
        self.assertIn("File access is off", Assistant(self.root / "notes.txt").handle("find file resume").message)

    def test_search_folder_and_text_preview(self):
        self.assertIn("College [folder]", self.app.handle("list files").message)
        self.app.handle("open result 1")
        self.opener.assert_called_once_with(self.sub)
        self.app.handle("find file notes")
        result = self.app.handle("preview result one")
        self.assertIn("Notes for Tuesday", result.message)
        self.assertFalse(result.allow_speech)
        self.app.handle("find file resume")
        self.assertIn("plain-text", self.app.handle("preview result 1").message)

    def test_never_passes_paths_or_executables_to_default_app(self):
        (self.sub / "resume.exe").write_bytes(b"fake")
        (self.sub / "resume.pdf.lnk").write_bytes(b"fake")
        (self.sub / ".resume.pdf").write_bytes(b"fake")
        found = self.app.handle("find file resume").message
        self.assertEqual(found.count("\n"), 0)
        self.assertIn("Resume Final.pdf", found)
        self.app.handle("open result ../1")
        self.opener.assert_not_called()
        self.assertIn("not by path", self.app.handle("find file ../Private Resume.pdf").message)
        self.assertIn("latest search", self.app.handle("open result 1").message)

    def test_linked_folders_are_skipped_and_swapped_files_rechecked(self):
        try:
            (self.root / "external").symlink_to(self.private, target_is_directory=True)
        except OSError:
            self.skipTest("Symbolic links not available.")
        self.assertNotIn("Private Resume", self.app.handle("find file resume").message)
        self.resume.unlink()
        self.resume.symlink_to(self.private / "Private Resume.pdf")
        self.assertIn("linked entries", self.app.handle("open result 1").message)
        self.opener.assert_not_called()

    def test_file_contents_stay_out_of_speech(self):
        with patch("jarvis.speak") as speak, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["--files-root", str(self.root), "--text", "find file resume", "--speak"]), 0)
        self.assertIn("Resume Final.pdf", out.getvalue())
        speak.assert_not_called()

    def test_preview_is_bounded_and_strips_control_characters(self):
        self.notes.write_bytes(b"test\x1b[31m\n" + b"hello\n" * 1200)
        self.app.handle("find file notes")
        reply = self.app.handle("preview result 1")
        self.assertNotIn("\x1b", reply.message)
        self.assertIn("Preview truncated", reply.message)
        self.assertLessEqual(len(reply.message.splitlines()), 22)

    def test_second_root_requires_explicit_opt_in(self):
        mounted = LocalFiles([self.root, self.private], self.opener)
        self.assertIn("Private Resume.pdf", mounted.search("resume"))


if __name__ == "__main__":
    unittest.main()
