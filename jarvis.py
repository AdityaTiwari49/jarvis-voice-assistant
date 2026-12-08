"""Local voice-command prototype: keyboard, microphone, WAV and evaluation."""
from __future__ import annotations
import argparse
import csv
import json
import math
import queue
import re
import subprocess
import sys
import time
import unicodedata
import wave
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable
from threading import Lock

from extras import Timers, speak, whole_number
from local_files import LocalFiles

HELP = ("Try: what time is it; what's the date; take a note <text>; show notes; "
        "search notes for <keyword>; set a timer for five seconds; show timers; "
        "cancel timer <number>; calculate twelve times three; list files; "
        "find file <name>; preview result <number>; open result <number>; quit.")


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text)


def edit_count(reference: list[str], hypothesis: list[str]) -> int:
    row = list(range(len(hypothesis) + 1))
    for i, token in enumerate(reference, 1):
        old, row[0] = row[0], i
        for j, guess in enumerate(hypothesis, 1):
            next_old = row[j]
            row[j] = min(row[j] + 1, row[j - 1] + 1, old + (token != guess))
            old = next_old
    return row[-1]


@dataclass(frozen=True)
class Reply:
    message: str
    should_exit: bool = False
    allow_speech: bool = True


class Assistant:
    def __init__(self, notes: Path, timers: Timers | None = None, files: LocalFiles | None = None):
        self.notes = notes
        self.timers = timers
        self.files = files

    def handle(self, raw: str) -> Reply:
        cleaned = re.sub(r"^(?:hey\s+)?jarvis\b[\s,:-]*", "", raw.strip(), flags=re.I)
        command = " ".join(words(cleaned))
        if not command:
            return Reply("No command recognised. " + HELP)
        if command in {"quit", "exit", "goodbye"}:
            return Reply("Goodbye.", should_exit=True)
        if command in {"time", "what time is it", "what is the time", "what's the time", "tell me the time"}:
            return Reply(datetime.now().strftime("The time is %H:%M."))
        if command in {"date", "what is the date", "what's the date", "what is today's date", "tell me the date"}:
            return Reply(datetime.now().strftime("Today is %A, %d %B %Y."))
        if command in {"help", "what can you do"}:
            return Reply(HELP)
        if command in {"show notes", "list notes", "read notes"}:
            try:
                with self.notes.open(encoding="utf-8") as file:
                    rows = [line.strip() for line in file if line.strip()]
            except FileNotFoundError:
                return Reply("No notes yet.")
            return Reply("\n".join(f"- {line}" for line in rows[-5:]) if rows else "No notes yet.")
        list_files = command in {"list files", "show files", "list folders", "show file folders"}
        find_files = re.fullmatch(r"(?:find files?|find folders?|search files?)(?: for)?[\s:]+(.+)", cleaned, re.I)
        result_command = re.fullmatch(
            r"(preview|open)(?: file)? result ([a-z0-9]+(?:[ -][a-z]+)?)[.!?]?", cleaned.casefold()
        )
        if list_files or find_files or result_command:
            if self.files is None:
                return Reply("File access is off. Start Jarvis with --files-root and a folder you choose.")
            try:
                if command == "show file folders":
                    answer = self.files.describe_roots()
                elif list_files:
                    answer = self.files.search()
                elif find_files:
                    answer = self.files.search(find_files.group(1))
                else:
                    index = whole_number(" ".join(words(result_command.group(2))))
                    if index is None:
                        return Reply("Say or type a result number from your latest list.")
                    answer = (self.files.preview if result_command.group(1) == "preview" else self.files.open)(index)
            except (ValueError, OSError) as exc:
                answer = str(exc) if isinstance(exc, ValueError) else "This entry is no longer available. Search again."
            return Reply(answer, allow_speech=False)
        if command in {"show timers", "list timers"}:
            current = self.timers.list() if self.timers is not None else []
            return Reply("; ".join(f"Timer {i}: {left} seconds left" for i, left in current) or "No active timers.")
        cancel = re.fullmatch(r"cancel (?:the )?timer(?: (.+))?", command)
        if cancel:
            ident = whole_number(cancel.group(1)) if cancel.group(1) else None
            if cancel.group(1) and (ident is None or ident < 1):
                return Reply("Give a valid timer number.")
            canceled = self.timers.cancel(ident) if self.timers is not None else None
            return Reply(f"Canceled timer {canceled}." if canceled is not None else "No matching timer.")
        timer = re.fullmatch(
            r"(?:set (?:a )?|start (?:a )?)?timer(?: for)? ([a-z0-9]+(?:[ -][a-z]+)?) (seconds?|minutes?)[.!?]?",
            cleaned.casefold(),
        )
        if timer:
            amount = whole_number(" ".join(words(timer.group(1))))
            seconds = (amount or 0) * (60 if timer.group(2).startswith("minute") else 1)
            if not 1 <= seconds <= 86400:
                return Reply("Choose a timer from 1 second to 24 hours.")
            if self.timers is None:
                return Reply("Timers require interactive keyboard or microphone mode.")
            ident = self.timers.start(seconds)
            return Reply(f"Timer {ident} set for {amount} {timer.group(2)}.")
        search = re.fullmatch(r"search notes(?:[\s:]+(.*))?", cleaned, flags=re.I | re.S)
        if search:
            keyword = re.sub(r"^for(?:\s+|$)", "", (search.group(1) or "").strip(), flags=re.I)
            if not keyword:
                return Reply("Tell me what to search for in your notes.")
            try:
                with self.notes.open(encoding="utf-8") as file:
                    matches = [line.strip() for line in file if keyword.casefold() in line.casefold()]
            except FileNotFoundError:
                matches = []
            return Reply("\n".join(f"- {line}" for line in matches[-5:]) if matches else "No matching notes.")
        if cleaned.casefold().startswith("calculate "):
            expression = cleaned[len("calculate "):].strip()
            operand = r"([0-9]{1,6}|[a-z]+(?:[ -][a-z]+)?)"
            match = re.fullmatch(
                operand + r"\s*(divided by|multiplied by|plus|minus|times|[+*/-])\s*" + operand,
                expression.casefold(),
            )
            if match:
                left = whole_number(" ".join(words(match.group(1))))
                right = whole_number(" ".join(words(match.group(3))))
                op = match.group(2)
                if left is not None and right is not None:
                    if op in {"divided by", "/"}:
                        return Reply(f"The answer is {left / right:.10g}." if right else "Cannot divide by zero.")
                    answer = left + right if op in {"+", "plus"} else left - right if op in {"-", "minus"} else left * right
                    return Reply(f"The answer is {answer}.")
            return Reply("Use two nonnegative whole numbers, for example: calculate twelve times three.")
        note = re.fullmatch(r"(?:take a note|add a note|remember)(?:[\s:]+(.*))?", cleaned, flags=re.I | re.S)
        if note:
            content = " ".join((note.group(1) or "").split())
            if not content:
                return Reply("Say or type what you want me to remember.")
            self.notes.parent.mkdir(parents=True, exist_ok=True)
            with self.notes.open("a", encoding="utf-8") as file:
                file.write(content + "\n")
            return Reply("Note saved.")
        return Reply("I didn't recognise that command. " + HELP)


class OfflineSpeech:
    def __init__(self, model_path: Path):
        if not model_path.is_dir():
            raise ValueError(f"Model folder not found: {model_path}. Download and extract it first.")
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except ImportError as exc:
            raise ValueError("Install voice dependencies: python -m pip install -r requirements.txt") from exc
        SetLogLevel(-1)
        try:
            self.model = Model(str(model_path))
        except Exception as exc:
            raise ValueError(f"Could not load the Vosk model at {model_path}. Select its extracted root folder.") from exc
        self.recognizer = KaldiRecognizer

    def decode(self, chunks: Iterable[bytes], rate: int) -> str:
        recognizer = self.recognizer(self.model, rate)
        results = []
        for chunk in chunks:
            if recognizer.AcceptWaveform(chunk):
                results.append(json.loads(recognizer.Result()).get("text", ""))
        results.append(json.loads(recognizer.FinalResult()).get("text", ""))
        return " ".join(text for text in results if text)

    def transcribe(self, path: Path) -> str:
        with wave.open(str(path), "rb") as audio:
            if audio.getnchannels() != 1 or audio.getsampwidth() != 2:
                raise ValueError(f"{path}: expected mono 16-bit PCM WAV. See README for conversion.")
            rate = audio.getframerate()
            if rate != 16000:
                raise ValueError(f"{path}: expected 16 kHz audio, received {rate} Hz. See README for conversion.")
            if not audio.getnframes():
                raise ValueError(f"{path}: the WAV file contains no audio.")
            return self.decode(iter(lambda: audio.readframes(4000), b""), rate)

    def record(self, seconds: float, device: int | None) -> tuple[str, bool]:
        try:
            import sounddevice as sd
        except (ImportError, OSError) as exc:
            raise ValueError("Microphone support needs sounddevice and PortAudio. See README.") from exc
        buffers: queue.Queue[bytes] = queue.Queue()
        warnings: list[str] = []

        def callback(indata, frames, time_info, status):
            del frames, time_info
            if status:
                warnings.append(str(status))
            buffers.put_nowait(bytes(indata))

        try:
            device_info = sd.query_devices(device, "input")
            rate = int(device_info["default_samplerate"])
            with sd.RawInputStream(device=device, samplerate=rate, channels=1,
                                   dtype="int16", blocksize=0, callback=callback):
                print(f"Listening for {seconds:g} seconds…", flush=True)
                sd.sleep(round(seconds * 1000))
        except (sd.PortAudioError, ValueError, TypeError) as exc:
            raise ValueError(f"Microphone unavailable: {exc}. Check input permissions and use --list-devices.") from exc
        chunks = (buffers.get_nowait() for _ in range(buffers.qsize()))
        return self.decode(chunks, rate), bool(warnings)


def evaluate(manifest: Path, speech: OfflineSpeech) -> dict:
    count = total_ref = total_errors = 0
    results = []
    groups = {}
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        if not {"path", "reference"}.issubset(rows.fieldnames or []):
            raise ValueError("Manifest needs path and reference CSV columns.")
        for row in rows:
            if not row.get("path") or not words(row.get("reference") or ""):
                raise ValueError(f"Row {rows.line_num}: each clip needs a path and a nonempty reference.")
            ref = words(row["reference"])
            start = time.perf_counter()
            text = speech.transcribe(manifest.parent / row["path"])
            elapsed = time.perf_counter() - start
            errors = edit_count(ref, words(text))
            results.append(dict(path=row["path"], condition=row.get("condition") or "",
                                reference=row["reference"], hypothesis=text,
                                word_errors=errors, reference_words=len(ref),
                                wer=round(errors / len(ref), 4), decode_seconds=round(elapsed, 4)))
            count += 1
            total_ref += len(ref)
            total_errors += errors
            group = groups.setdefault(row.get("condition") or "unlabelled", [0, 0])
            group[0] += errors
            group[1] += len(ref)
    if not count:
        raise ValueError("Manifest has no clips.")
    return dict(clips=count, word_errors=total_errors, reference_words=total_ref,
                corpus_wer=round(total_errors / total_ref, 4),
                by_condition={key: dict(word_errors=e, reference_words=n, wer=round(e/n, 4))
                              for key, (e, n) in groups.items()}, results=results)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--text", help="Run one command without a model or microphone.")
    modes.add_argument("--mic", action="store_true", help="Record short clips only after pressing Enter.")
    modes.add_argument("--wav", type=Path, help="Transcribe a mono 16-kHz 16-bit PCM WAV.")
    modes.add_argument("--benchmark", type=Path, help="Evaluate transcriptions against a CSV manifest.")
    modes.add_argument("--list-devices", action="store_true", help="List audio devices.")
    parser.add_argument("--files-root", type=Path, action="append", default=[],
                        help="Enable file tools for this local folder. Repeat to add another folder.")
    parser.add_argument("--speak", action="store_true", help="Read replies aloud using a local voice.")
    parser.add_argument("--dispatch", action="store_true", help="With --wav, also run the transcribed command.")
    parser.add_argument("--model", type=Path, default=Path("models/vosk-model-small-en-us-0.15"))
    parser.add_argument("--notes", type=Path, default=Path.home() / ".jarvis-voice-notes.txt")
    parser.add_argument("--seconds", type=float, default=5.0)
    parser.add_argument("--device", type=int, help="Use a specific microphone device number.")
    args = parser.parse_args(argv)
    if args.dispatch and args.wav is None:
        parser.error("--dispatch requires --wav")
    if args.speak and (args.benchmark or args.list_devices or (args.wav and not args.dispatch)):
        parser.error("--speak is for assistant replies, not raw transcription or benchmarking")
    output_lock = Lock()
    speak_enabled = args.speak

    def deliver(message: str, prefix: str = "Jarvis: ", allow_speech: bool = True) -> None:
        nonlocal speak_enabled
        with output_lock:
            print(prefix + message, flush=True)
            if speak_enabled and allow_speech:
                try:
                    speak(message[:600])
                except (OSError, subprocess.SubprocessError):
                    speak_enabled = False
                    print("Spoken replies unavailable; continuing in text. See README.", file=sys.stderr)

    interactive = args.text is None and not (args.wav or args.benchmark or args.list_devices)
    timers = Timers(deliver) if interactive else None
    try:
        file_tools = LocalFiles(args.files_root) if args.files_root and (interactive or args.text or args.dispatch) else None
        assistant = Assistant(args.notes, timers, file_tools)
        if args.list_devices:
            try:
                import sounddevice as sd
                print(sd.query_devices())
            except (ImportError, OSError) as exc:
                raise ValueError("Install sounddevice and PortAudio first. See README.") from exc
            return 0
        if args.text is not None:
            reply = assistant.handle(args.text)
            deliver(reply.message, "", reply.allow_speech)
            return 0
        if args.mic or args.wav or args.benchmark:
            if args.mic and (not math.isfinite(args.seconds) or not 1 <= args.seconds <= 30):
                raise ValueError("--seconds must be between 1 and 30.")
            speech = OfflineSpeech(args.model)
            if args.wav:
                transcript = speech.transcribe(args.wav)
                if args.dispatch:
                    print("Heard:", transcript or "(no speech recognized)")
                    reply = assistant.handle(transcript)
                    deliver(reply.message, allow_speech=reply.allow_speech)
                else:
                    print(transcript)
                return 0
            if args.benchmark:
                print(json.dumps(evaluate(args.benchmark, speech), indent=2, ensure_ascii=False))
                return 0
            while True:
                if input("Enter to record, or type q to quit: ").strip().casefold() in {"q", "quit", "exit"}:
                    return 0
                text, overflow = speech.record(args.seconds, args.device)
                if overflow:
                    print("Warning: microphone reported dropped input; try again.", file=sys.stderr)
                print("Heard:", text or "(no speech recognized)")
                reply = assistant.handle(text)
                deliver(reply.message, allow_speech=reply.allow_speech)
                if reply.should_exit:
                    return 0
        else:
            print("Jarvis (keyboard mode). " + HELP)
            while True:
                reply = assistant.handle(input("You: "))
                deliver(reply.message, allow_speech=reply.allow_speech)
                if reply.should_exit:
                    return 0
    except (EOFError, KeyboardInterrupt):
        return 0
    except (OSError, ValueError, wave.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    finally:
        if timers is not None:
            timers.close()


if __name__ == "__main__":
    raise SystemExit(main())
