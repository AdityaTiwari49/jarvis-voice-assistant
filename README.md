# Jarvis Voice Assistant v3

A fresh Python prototype for single-speaker voice commands. It runs Vosk speech recognition locally, then routes a small set of commands. Replies appear in the terminal and can optionally be read aloud offline. This is a rebuild, not the original Jarvis project.

    microphone or WAV -> local Vosk model -> recognized text -> command router
                                                               -> text / speech / local actions

There is no always-on listening, API key, cloud transcription, LLM, or speaker diarization. Microphone mode records one short clip only after you press Enter and does not save the clip. Notes are saved locally. “Jarvis” is an optional prefix in the transcript, not a wake-word detector.

## Demo commands

| Say or type | What happens |
| --- | --- |
| What time is it? / What's the date? | Shows the current local time or date. |
| Take a note pick up milk | Saves a local note. |
| Show notes / Search notes for milk | Shows your latest notes or searches by keyword. |
| Set a timer for five seconds | Starts a numbered timer that announces when it finishes. |
| Show timers / Cancel timer one | View or cancel active timers. Cancel timer alone cancels the newest one. |
| Calculate twelve times three | Handles addition, subtraction, multiplication or division with two nonnegative whole numbers. |

Timers run only in the interactive session and stop when Jarvis exits. To enable spoken replies, add **--speak**. It uses Windows PowerShell and your installed system voice, macOS say, or Linux espeak-ng (or FFmpeg with flite and ffplay). If no local voice or audio output is available, replies still print. Keep headphones on during microphone demos if a timer might finish while recording.

## Quick start on Windows

Extract the ZIP and open its folder in PowerShell. Python 3.11 or 3.12 on 64-bit Windows is a good starting point. Keyboard mode needs no dependencies.

    py -3.12 jarvis.py --text "Jarvis, what time is it?"
    py -3.12 jarvis.py
    py -3.12 jarvis.py --text "calculate twelve times three" --speak

For voice mode, create a virtual environment (if you installed Python 3.11, replace -3.12 with -3.11):

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt

Download [vosk-model-small-en-us-0.15](https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip) from the [official model list](https://alphacephei.com/vosk/models), then extract the model into models/. The model folder containing am/, conf/, and graph/ should be at models/vosk-model-small-en-us-0.15. Model files are not included in the repo. Linux and macOS users can use python3 instead of py and .venv/bin/python instead of the Windows path; Linux may require system PortAudio for microphone input.

    .\.venv\Scripts\python.exe jarvis.py --mic --speak

Try “what time is it?” or “take a note pick up milk.” Press Enter before each clip. Try --seconds 8 if five seconds cuts you off, and use --list-devices then --device NUMBER if the wrong microphone is selected. Check that Windows microphone privacy settings allow desktop apps.

## Find, preview, and open local files

File access is disabled unless you choose a folder. On Windows, start with a specific folder you own that is physically stored on the PC:

    py -3.12 jarvis.py --files-root "$HOME/Documents"

For microphone commands with spoken replies:

    .\.venv\Scripts\python.exe jarvis.py --mic --speak --files-root "$HOME/Documents"

If your documents are somewhere else, substitute the actual path in quotes. Repeat --files-root to opt into another folder. Then say or type:

| Command | What it does |
| --- | --- |
| Show file folders | Displays which folders you allowed for this run. |
| List files | Shows supported items directly inside the selected folders. |
| Find file resume | Finds matching filenames, including in subfolders. |
| Open result one | Opens item 1 from the latest search in its default app, or opens a matching folder. |
| Preview result one | Shows up to 20 lines of a supported UTF-8 text file in the terminal. |

PDFs, common Office files, images and media open in the default app. Preview works for plain-text formats such as TXT, Markdown, CSV and JSON. Use filename keywords, not full paths, in searches. Result numbers reset after each search or listing. Search depth and size are bounded so scans cannot run indefinitely.

Jarvis does not upload, edit, move, or delete these files. It skips hidden/system entries, symbolic links, Windows reparse points, shortcuts, and executable formats; previews and filenames are not read aloud. Opening a file hands it to your default app, which has its own behavior and permissions. Only open files you trust. On Linux, opening needs xdg-open and a desktop session.

## WAV and evaluation modes

Use a mono, 16 kHz, signed 16-bit PCM WAV. Convert a recording locally with FFmpeg:

    ffmpeg -i input.m4a -ac 1 -ar 16000 -c:a pcm_s16le input.wav
    .\.venv\Scripts\python.exe jarvis.py --wav input.wav
    .\.venv\Scripts\python.exe jarvis.py --wav input.wav --dispatch

Without --dispatch, WAV mode only transcribes. Dispatch can save a note if that was the recognized command; pass --notes followed by a scratch path during testing. To measure recognition, copy examples/manifest.csv, record clips you have permission to use, and update the paths and exact reference text. Paths are relative to the CSV file. The sample CSV intentionally does not include personal recordings.

    .\.venv\Scripts\python.exe jarvis.py --benchmark examples/manifest.csv

The benchmark reports word errors per clip and WER by recording condition, plus corpus WER (total insertions, substitutions and deletions divided by total reference words). It also saves no audio and performs no commands. Redirect the JSON output if you want to save a run.

### What was tested

- Automated tests cover command routing, note search, timer expiry and cancellation, arithmetic, spoken-output routing, WER, benchmark aggregation, WAV validation, and local file search and preview. File opening was checked against a test launcher, not Windows Explorer. On Linux, FFmpeg/libflite generated a speech WAV. Live playback and the Windows voice engine still need a check on the target machine.
- An actual Vosk run decoded four synthetic clips on Linux. Two short phrases were generated with FFmpeg/libflite, each with a clean and a pink-noise version. The clean clips had **1 error in 10 reference words** and the noisy clips had **4 in 10**. In the noisy note clip, the model lost the command wording and the router could not interpret it as a note. The router rejects unknown commands instead of executing them; this does not improve transcription accuracy.
- This is a smoke test, not a real-meeting benchmark. Live microphone input has not been verified on Windows. For a useful next experiment, record your own consented clips in quiet and noisy conditions, check which commands fail, then change one variable and rerun the same clips.

To reproduce the synthetic run (FFmpeg must include the flite filter):

    python examples/synthetic_smoke.py recordings/synthetic
    python jarvis.py --benchmark recordings/synthetic/manifest.csv
    python -m unittest discover -s tests -v

## Publish to GitHub

Create an empty repository named jarvis-voice-assistant. Upload the extracted files and folders, not the ZIP. Use Git or GitHub Desktop if the web uploader omits the hidden .gitignore and .github folder. Do not upload model files, personal recordings, local notes, or a virtual environment.

For a portfolio or application, use the public repository URL after you’ve run it yourself. Describe it as a recent rebuild, distinguish synthetic results from your own microphone tests, and be clear about what you personally implemented or tested.
