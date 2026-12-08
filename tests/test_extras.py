import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from extras import Timers, whole_number
from jarvis import Assistant, main


class FakeTimer:
    def __init__(self, seconds, callback, args):
        self.seconds = seconds
        self.callback = callback
        self.args = args
        self.canceled = False

    def start(self):
        pass

    def cancel(self):
        self.canceled = True

    def fire(self):
        self.callback(*self.args)


class ExtraFeaturesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.notes = Path(temp.name) / "notes.txt"
        self.clock = 10
        self.output = []
        self.created = []

        def factory(seconds, callback, args):
            result = FakeTimer(seconds, callback, args)
            self.created.append(result)
            return result

        self.timers = Timers(self.output.append, lambda: self.clock, factory)
        self.addCleanup(self.timers.close)
        self.assistant = Assistant(self.notes, self.timers)

    def test_note_search_matches_case_insensitively(self):
        self.assistant.handle("take a note Pick up MILK")
        self.assistant.handle("take a note Call the lab")
        self.assertEqual(self.assistant.handle("search notes for milk").message, "- Pick up MILK")
        self.assertEqual(self.assistant.handle("search notes for keys").message, "No matching notes.")
        self.assertIn("what to search", self.assistant.handle("search notes for").message)

    def test_timer_lifecycle(self):
        self.assertEqual(self.assistant.handle("set a timer for twenty-five seconds").message,
                         "Timer 1 set for 25 seconds.")
        self.clock += 3
        self.assertIn("22 seconds left", self.assistant.handle("show timers").message)
        self.created[0].fire()
        self.assertEqual(self.output, ["Timer 1 is done."])
        self.assertEqual(self.assistant.handle("show timers").message, "No active timers.")

    def test_cancel_and_closed_timer_do_not_notify(self):
        self.assistant.handle("timer one minute")
        self.assistant.handle("timer 3 seconds")
        self.assertEqual(self.assistant.handle("cancel timer two").message, "Canceled timer 2.")
        self.assertTrue(self.created[1].canceled)
        self.created[1].fire()
        self.timers.close()
        self.created[0].fire()
        self.assertEqual(self.output, [])

    def test_invalid_timer_and_no_timer_in_batch_mode(self):
        self.assertIn("Choose a timer", self.assistant.handle("timer 9999 minutes").message)
        self.assertIn("didn't recognise", self.assistant.handle("timer -5 seconds").message)
        self.assertIn("interactive", Assistant(self.notes).handle("timer five seconds").message)
        self.assertEqual(whole_number("ninety nine"), 99)
        self.assertIsNone(whole_number("eleventy"))

    def test_calculation_and_invalid_inputs(self):
        for request, response in [
            ("calculate twelve times three", "The answer is 36."),
            ("calculate 7-12", "The answer is -5."),
            ("calculate 7/2", "The answer is 3.5."),
            ("calculate seven divided by zero", "Cannot divide by zero."),
        ]:
            with self.subTest(request=request):
                self.assertEqual(self.assistant.handle(request).message, response)
        for request in ["calculate -5 plus 2", "calculate __import__('x')", "calculate 2 + 3 + 4"]:
            self.assertIn("two nonnegative", self.assistant.handle(request).message)

    def test_optional_speech_callback(self):
        with patch("jarvis.speak") as spoken, redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(main(["--text", "calculate 7 plus 5", "--speak"]), 0)
        spoken.assert_called_once_with("The answer is 12.")
        self.assertIn("The answer is 12.", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
