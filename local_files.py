"""Read-only file tools for folders the user explicitly selected."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import unicodedata


PREVIEW = {".txt", ".md", ".csv", ".tsv", ".json", ".log"}
OPEN = PREVIEW | {
    ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp",
    ".mp3", ".wav", ".flac", ".m4a", ".mp4", ".mov", ".mkv", ".webm",
}
MAX_VISITED = 12000
MAX_DEPTH = 8
MAX_RESULTS = 12
MAX_PREVIEW = 4096
WINDOWS_FLAGS = 0x2 | 0x4 | 0x400  # hidden, system, reparse point


def visible_stat(path: Path) -> os.stat_result:
    info = path.lstat()
    if (
        path.name.startswith(".") or stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & WINDOWS_FLAGS
    ):
        raise ValueError("Hidden, system, and linked entries are not available.")
    return info


def clean(text: str) -> str:
    # Do not let a filename or file content write terminal control sequences.
    return "".join(
        c for c in text
        if c in "\n\t" or not unicodedata.category(c).startswith("C")
    )


def tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())


def launch(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        program = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.run([program, str(path)], check=True, timeout=15,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)


@dataclass(frozen=True)
class Entry:
    root: Path
    path: Path
    is_dir: bool


class LocalFiles:
    def __init__(self, roots: list[Path], opener=launch):
        selected: list[Path] = []
        for requested in roots:
            expanded = requested.expanduser()
            if os.name == "nt" and str(expanded).startswith(("\\\\", "//")):
                raise ValueError("Choose a local folder, not a network share.")
            if expanded.is_symlink() or getattr(expanded.lstat(), "st_file_attributes", 0) & 0x400:
                raise ValueError(f"Choose the actual folder rather than a shortcut: {expanded}")
            root = expanded.resolve(strict=True)
            if not root.is_dir() or root == root.parent:
                raise ValueError(f"Choose a specific folder, not an entire drive: {expanded}")
            if root not in selected:
                selected.append(root)
        self.roots = selected
        self.results: list[Entry] = []
        self.opener = opener

    def _check_root(self, root: Path) -> None:
        if root not in self.roots or root.resolve(strict=True) != root:
            raise ValueError("The selected folder has moved or changed.")
        if not stat.S_ISDIR(visible_stat(root).st_mode):
            raise ValueError("The selected folder is no longer available.")

    def describe_roots(self) -> str:
        return "Selected folders:\n" + "\n".join(
            f"- {clean(str(root))}" for root in self.roots
        )

    def search(self, query: str | None = None) -> str:
        self.results = []
        if query is not None and (not tokens(query) or any(c in query for c in ("/", "\\", ":"))):
            return "Search by name, such as 'find file resume', not by path."
        needles = tokens(query or "")
        checked = 0
        limited = False
        ranked: list[tuple[tuple, Entry]] = []
        for root in self.roots:
            try:
                self._check_root(root)
            except (OSError, ValueError):
                continue
            dirs = [(root, 0)]
            while dirs and checked < MAX_VISITED:
                folder, depth = dirs.pop()
                # Recheck directories queued by the traversal before entering.
                try:
                    if folder != root and not stat.S_ISDIR(visible_stat(folder).st_mode):
                        continue
                    if folder.resolve(strict=True) != folder:
                        continue
                    with os.scandir(folder) as children:
                        for child in children:
                            if checked >= MAX_VISITED:
                                limited = True
                                break
                            checked += 1
                            path = Path(child.path)
                            try:
                                mode = visible_stat(path).st_mode
                            except (ValueError, OSError):
                                continue
                            is_dir = stat.S_ISDIR(mode)
                            if not is_dir and (
                                not stat.S_ISREG(mode) or path.suffix.casefold() not in OPEN
                            ):
                                continue
                            base = " ".join(tokens(path.name))
                            if all(needle in base for needle in needles):
                                item = Entry(root, path, is_dir)
                                key = (base != " ".join(needles), depth, len(base), base, str(path))
                                ranked.append((key, item))
                            if is_dir and needles:
                                if depth + 1 < MAX_DEPTH:
                                    dirs.append((path, depth + 1))
                                else:
                                    limited = True
                except OSError:
                    continue
            if dirs or checked >= MAX_VISITED:
                limited = True
        ranked.sort(key=lambda candidate: candidate[0])
        self.results = [entry for _, entry in ranked[:MAX_RESULTS]]
        if not self.results:
            return "No matching files or folders." + (" Search limit reached." if limited else "")
        lines = []
        for index, entry in enumerate(self.results, 1):
            name = entry.path.relative_to(entry.root).as_posix()
            label = " [folder]" if entry.is_dir else ""
            lines.append(f"{index}. {clean(entry.root.name + '/' + name)}{label}")
        if len(ranked) > MAX_RESULTS or limited:
            lines.append("Showing a limited set of results. Try a more specific name.")
        return "\n".join(lines)

    def _result(self, index: int) -> Entry:
        if not 1 <= index <= len(self.results):
            raise ValueError("Use a result number from your latest search or listing.")
        item = self.results[index - 1]
        self._check_root(item.root)
        current = item.root
        info = None
        for part in item.path.relative_to(item.root).parts:
            current /= part
            info = visible_stat(current)
        if info is None or current.resolve(strict=True) != current:
            raise ValueError("This entry changed. Search again.")
        valid = stat.S_ISDIR(info.st_mode) if item.is_dir else (
            stat.S_ISREG(info.st_mode) and current.suffix.casefold() in OPEN
        )
        if not valid:
            raise ValueError("This entry changed. Search again.")
        return item

    def preview(self, index: int) -> str:
        item = self._result(index)
        if item.is_dir or item.path.suffix.casefold() not in PREVIEW:
            return "Terminal preview is for plain-text files. Use 'open result' for this item."
        with item.path.open("rb") as file:
            data = file.read(MAX_PREVIEW + 1)
        fragment = data[:MAX_PREVIEW]
        if b"\0" in fragment:
            return "This does not look like UTF-8 plain text."
        try:
            encoding_text = fragment.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as error:
            if len(data) > MAX_PREVIEW and error.reason == "unexpected end of data":
                encoding_text = fragment[:error.start].decode("utf-8-sig")
            else:
                return "This does not look like UTF-8 plain text."
        lines = encoding_text.splitlines()
        text = clean("\n".join(lines[:20])) or "(empty file)"
        suffix = "\n[Preview truncated]" if len(data) > MAX_PREVIEW or len(lines) > 20 else ""
        return f"{clean(item.path.name)}:\n{text}{suffix}"

    def open(self, index: int) -> str:
        item = self._result(index)
        try:
            self.opener(item.path)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Could not open the result. Check that a default app is installed.") from exc
        return f"Opened {clean(item.path.name)}."
