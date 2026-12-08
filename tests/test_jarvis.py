import io
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock

from jarvis import Assistant, OfflineSpeech, edit_count, evaluate, main, words


class JarvisTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.notes = self.root / "notes.txt"
        self.assistant = Assistant(self.notes)

    def test_time_date_and_wake_prefix(self):
        self.assertRegex(self.assistant.handle("Hey Jarvis, what time is it?").message, r"\d\d:\d\d")
        self.assertTrue(self.assistant.handle("What’s the date?").message.startswith("Today is"))

    def test_notes_round_trip(self):
        self.assertEqual(self.assistant.handle("show notes").message, "No notes yet.")
        self.assertEqual(self.assistant.handle("Jarvis remember MiXeD Case.").message, "Note saved.")
        self.assertIn("MiXeD Case.", self.assistant.handle("show notes").message)
        self.assertEqual(self.notes.read_text(encoding="utf-8"), "MiXeD Case.\n")

    def test_empty_and_unknown_commands_are_safe(self):
        self.assertIn("No command", self.assistant.handle("").message)
        self.assertIn("didn't recognise", self.assistant.handle("delete all files").message)
        self.assertFalse(self.notes.exists())

    def test_quit(self):
        self.assertTrue(self.assistant.handle("Jarvis, quit!").should_exit)

    def test_wer_counts_and_normalization(self):
        self.assertEqual(words("Jarvis, WHAT’S up?"), ["jarvis", "what's", "up"])
        self.assertEqual(edit_count(words("the red car stops"), words("red train stops now")), 3)
        self.assertEqual(edit_count([], ["a", "b"]), 2)
        self.assertEqual(edit_count(["a"], []), 1)

    def test_benchmark_uses_corpus_totals(self):
        manifest = self.root / "clips.csv"
        manifest.write_text("path,reference,condition\na.wav,the red car,quiet\nb.wav,stop,noisy\n", encoding="utf-8")
        speech = Mock()
        speech.transcribe.side_effect = ["the blue car", ""]
        result = evaluate(manifest, speech)
        self.assertEqual(result["corpus_wer"], 0.5)
        self.assertEqual(result["results"][1]["condition"], "noisy")
        speech.transcribe.assert_any_call(self.root / "a.wav")

    def test_wav_format_and_chunking(self):
        speech = OfflineSpeech.__new__(OfflineSpeech)
        speech.decode = Mock(side_effect=lambda chunks, rate: (sum(map(len, chunks)), rate))
        for channels, samples, rate in [(1, 4500, 16000), (2, 20, 16000), (1, 20, 8000), (1, 0, 16000)]:
            tmp = self.root / "input.wav"
            with wave.open(str(tmp), "wb") as target:
                target.setnchannels(channels)
                target.setsampwidth(2)
                target.setframerate(rate)
                target.writeframes(b"\0" * (samples * channels * 2))
            if channels == 1 and rate == 16000 and samples:
                self.assertEqual(speech.transcribe(tmp), (9000, 16000))
            else:
                with self.assertRaises(ValueError):
                    speech.transcribe(tmp)

    def test_cli_without_dependencies(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["--text", "Jarvis help"]), 0)
        self.assertIn("take a note", out.getvalue())


if __name__ == "__main__":
    unittest.main()
