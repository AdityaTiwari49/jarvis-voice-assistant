"""Offline speech output and in-session timers for Jarvis."""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Timer
from time import monotonic


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = {name: value * 10 for value, name in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}


def whole_number(text: str) -> int | None:
    parts = text.split()
    if len(parts) == 1:
        token = parts[0]
        if token.isascii() and token.isdigit() and len(token) <= 6:
            return int(token)
        if token in ONES:
            return ONES.index(token)
        return TENS.get(token)
    if len(parts) == 2 and parts[0] in TENS and parts[1] in ONES[1:10]:
        return TENS[parts[0]] + ONES.index(parts[1])
    return None


class Timers:
    def __init__(self, announce, clock=monotonic, factory=Timer):
        self._announce, self._clock, self._factory = announce, clock, factory
        self._lock = Lock()
        self._next = 1
        self._active = {}
        self._closed = False

    def start(self, seconds: int) -> int:
        with self._lock:
            if self._closed:
                raise RuntimeError("Timer manager has closed.")
            ident = self._next
            self._next += 1
            timer = self._factory(seconds, self._finish, args=(ident,))
            timer.daemon = True
            self._active[ident] = (self._clock() + seconds, timer)
            timer.start()
            return ident

    def _finish(self, ident: int) -> None:
        with self._lock:
            entry = self._active.pop(ident, None)
            active = entry is not None and not self._closed
        if active:
            self._announce(f"Timer {ident} is done.")

    def list(self) -> list[tuple[int, int]]:
        with self._lock:
            now = self._clock()
            return [(ident, max(0, math.ceil(deadline - now))) for ident, (deadline, _) in self._active.items()]

    def cancel(self, ident: int | None = None) -> int | None:
        with self._lock:
            if ident is None:
                ident = next(reversed(self._active), None)
            entry = self._active.pop(ident, None)
            if entry is None:
                return None
            entry[1].cancel()
            return ident

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for _, timer in self._active.values():
                timer.cancel()
            self._active.clear()


def _run(args, **options):
    return subprocess.run(args, check=True, timeout=40, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, **options)


def synthesize_wav(text: str, output: Path) -> None:
    """Render local speech with FFmpeg/libflite, passing text as file data."""
    output = output.resolve()
    with TemporaryDirectory() as folder:
        Path(folder, "reply.txt").write_text(text, encoding="utf-8")
        _run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i",
              "flite=textfile=reply.txt:voice=slt", "-ac", "1", str(output)], cwd=folder)


def speak(text: str) -> None:
    if sys.platform == "win32":
        # The script is fixed. Reply text is sent on stdin, never evaluated.
        script = (
            "$ErrorActionPreference = 'Stop'; "
            "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Speech; "
            "$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "try { $voice.Speak([Console]::In.ReadToEnd()) } finally { $voice.Dispose() }"
        )
        _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], input=text.encode("utf-8"))
    elif sys.platform == "darwin":
        _run(["say", "-f", "-"], input=text.encode("utf-8"))
    elif sys.platform.startswith("linux"):
        reader = shutil.which("espeak-ng") or shutil.which("espeak")
        if reader:
            _run([reader, "--stdin"], input=text.encode("utf-8"))
        elif shutil.which("ffmpeg") and shutil.which("ffplay"):
            with TemporaryDirectory() as folder:
                wav = Path(folder, "speech.wav")
                synthesize_wav(text, wav)
                _run(["ffplay", "-v", "error", "-nodisp", "-autoexit", str(wav)],
                     env={**os.environ, "AV_LOG_FORCE_NOCOLOR": "1"})
        else:
            raise OSError("Install espeak-ng or FFmpeg with ffplay and flite.")
    else:
        raise OSError("No supported speech engine was found.")
