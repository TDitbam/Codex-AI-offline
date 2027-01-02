"""The project folder: its files, what the AI changed in them, and running commands there.

Every path is checked to be inside the folder. opencode changes the files by itself; ``snapshot``
and ``adopt`` look before and after, so that everything can be taken back.
"""
import difflib
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .process import NO_WINDOW, popen

SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache",
             ".pytest_cache", ".ruff_cache", ".idea", ".vs", ".gradle", ".tools", ".run", "dist", "build", "target", "ai-log"}
MAX_FILE_BYTES = 2_000_000
MAX_SEARCH_BYTES = 1_000_000
MAX_OUTPUT_CHARS = 8_000
COMMAND_TIMEOUT = 180


class ToolError(ValueError):
    """Something that was asked for cannot be done; the text says why."""


@dataclass
class TextFile:
    text: str        # always with \n line ends
    encoding: str
    newline: str
    raw: bytes

    def encode(self, text):
        return text.replace("\r\n", "\n").replace("\n", self.newline).encode(self.encoding)


@dataclass
class Change:
    path: str               # relative, with /
    before: object          # bytes, or None when the file is new
    after: bytes
    task: int = 0           # changes of one question are taken back together


def decode(raw):
    if b"\0" in raw[:8192]:
        raise ToolError("This is a binary file, not text.")
    for encoding in ("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8", "cp874"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ToolError("The text encoding of this file is not supported.")
    newline = "\r\n" if "\r\n" in text else "\n"
    return TextFile(text.replace("\r\n", "\n"), encoding, newline, raw)


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ToolError("ไม่พบโฟลเดอร์: %s" % root)
        self._undo, self._task = [], 0

    # ----- paths -----

    def resolve(self, path, writing=False):
        path = str(path or ".").strip() or "."
        full = Path(path) if os.path.isabs(path) else self.root / path
        for part in full.parts[1:]:
            if part not in (".", "..") and (":" in part or part != part.rstrip(". ")):
                raise ToolError("Invalid path: %s" % path)
        full = full.resolve()  # follows links, so a link cannot lead outside
        if full != self.root and self.root not in full.parents:
            raise ToolError("Path is outside the project folder: %s" % path)
        if writing and ".git" in (part.lower() for part in full.relative_to(self.root).parts):
            raise ToolError("Files inside .git cannot be changed.")
        return full

    def relative(self, full):
        return full.relative_to(self.root).as_posix()

    def load(self, path):
        full = self.resolve(path)
        if full.is_dir():
            raise ToolError("This is a folder, not a file: %s" % path)
        if not full.is_file():
            raise ToolError("File not found: %s" % path)
        if full.stat().st_size > MAX_FILE_BYTES:
            raise ToolError("The file is too large (over 2 MB): %s" % path)
        return decode(full.read_bytes())

    # ----- looking -----

    def children(self, path="."):
        """One folder level for the file tree: folders first."""
        try:
            with os.scandir(self.resolve(path)) as entries:
                found = [(not entry.is_dir(), entry.name.lower(), entry.name) for entry in entries
                         if entry.name not in (".git", "__pycache__")]
        except OSError as error:
            raise ToolError(str(error)) from error
        return [(name, not is_file) for is_file, _key, name in sorted(found)]

    def _walk(self, start):
        for folder, dirs, files in os.walk(start):
            skipped = sorted(d for d in dirs if d in SKIP_DIRS)
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            yield Path(folder), skipped, sorted(files)

    def file_names(self, limit=5000):
        names = []
        for folder, _skipped, files in self._walk(self.root):
            names += [self.relative(folder / name) for name in files]
            if len(names) > limit:
                break
        return names[:limit]

    # ----- changing -----

    # Another program works in the folder by itself: look before and after, so that it can be taken back.

    def snapshot(self, cancel=None, largest=20_000_000, total=400_000_000):
        """{path: content, or (size, time) of a file that is too large to keep}"""
        found = {}
        for folder, _skipped, files in self._walk(self.root):
            for name in files:
                if cancel is not None:
                    cancel.check()
                try:
                    full = self.resolve(folder / name)
                    about = full.stat()
                    if about.st_size > min(largest, total):
                        found[self.relative(folder / name)] = (about.st_size, about.st_mtime_ns)
                    else:
                        found[self.relative(folder / name)] = full.read_bytes()
                        total -= about.st_size
                except (ToolError, OSError):
                    continue
        return found

    def adopt(self, before):
        """Make what changed since ``before`` a part of this task. Returns (paths, paths that cannot be taken back)."""
        after, paths, lost = self.snapshot(), [], []
        for path in sorted({*before, *after}):
            old, new = before.get(path), after.get(path)
            if old == new:
                continue
            if isinstance(old, tuple) or isinstance(new, tuple):
                lost.append(path)
                continue
            self._undo.append(Change(path, old, new, self._task))
            paths.append(path)
        return paths, lost

    def _current(self, full):
        return full.read_bytes() if full.exists() else None

    def begin_task(self):
        self._task += 1

    def current_changes(self):
        return [change for change in self._undo if change.task == self._task]

    def current_diff(self):
        """What the running task changed altogether, as text; "" if that is nothing."""
        first, last = {}, {}
        for change in self.current_changes():
            first.setdefault(change.path, change.before)
            last[change.path] = change.after
        parts = []
        for path, before in first.items():
            if before != last[path]:
                texts = []
                for raw in (before, last[path]):
                    try:
                        texts.append(decode(raw).text if raw is not None else "")
                    except ToolError:
                        texts.append("(binary, %d bytes)" % len(raw))
                parts += difflib.unified_diff(texts[0].split("\n"), texts[1].split("\n"), "a/" + path if before is not None else "(new file)",
                                              "b/" + path if last[path] is not None else "(deleted)", lineterm="", n=12)
        return "\n".join(parts)

    def undo_current(self):
        """Take back the whole running task: (paths, what went wrong or "")."""
        paths, problem = [], ""
        while self._undo and self._undo[-1].task == self._task:
            left = len(self._undo)
            try:
                paths.append(self.undo())
            except (ToolError, OSError) as error:
                problem = problem or str(error)
                if len(self._undo) == left:
                    break
        return paths, problem

    @property
    def task_changes(self):
        """How many changes the newest task with changes made."""
        return sum(change.task == self._undo[-1].task for change in self._undo) if self._undo else 0

    @property
    def task_paths(self):
        return {change.path for change in self._undo if change.task == self._undo[-1].task}

    @property
    def can_undo(self):
        return bool(self._undo)

    def undo(self):
        """Take back the newest AI change, unless the file was edited since."""
        change = self._undo[-1]
        full = self.resolve(change.path, writing=True)
        if self._current(full) != change.after:
            self._undo.pop()
            raise ToolError("ย้อนไม่ได้: %s ถูกแก้ต่อหลังจาก AI แก้แล้ว" % change.path)
        if change.before is None:
            full.unlink()
        else:
            full.parent.mkdir(parents=True, exist_ok=True)      # opencode may have removed the folder too
            full.write_bytes(change.before)
        self._undo.pop()
        return change.path

    def save(self, path, text, loaded):
        """Save from the editor; ``loaded`` is the TextFile it was opened as."""
        full = self.resolve(path, writing=True)
        if self._current(full) != loaded.raw:
            raise ToolError("ไฟล์บนดิสก์เปลี่ยนไปแล้ว กดโหลดใหม่ก่อนบันทึก")
        try:
            raw = loaded.encode(text)
        except UnicodeEncodeError:
            raw = text.encode("utf-8")
        full.write_bytes(raw)
        return decode(raw)

    # ----- commands -----

    def run_command(self, command, cancel=None, timeout=COMMAND_TIMEOUT):
        """Run in PowerShell (sh elsewhere) in the project folder; returns (exit code, output)."""
        from .git import environment    # that module needs this one
        if os.name == "nt":
            script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + command +
                      "\n$ok = $?; if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }; if (-not $ok) { exit 1 }")
            arguments = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]
            extra = NO_WINDOW
        else:
            arguments, extra = ["sh", "-c", command], {"start_new_session": True}
        # A file instead of a pipe: a program left running cannot block reading.
        with tempfile.TemporaryFile() as output:
            # No .pyc files: after two edits in one second Python may still run the code from before them.
            process = popen(arguments, {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", **environment()}, cwd=self.root,
                            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, **extra)
            deadline, note = time.monotonic() + timeout, ""
            while process.poll() is None:
                if (cancel is not None and cancel.is_set()) or time.monotonic() > deadline:
                    _kill_tree(process)
                    if cancel is not None:
                        cancel.check()
                    note = "\n(stopped after %d seconds)" % timeout
                    break
                time.sleep(0.05)
            output.seek(0, os.SEEK_END)
            size = output.tell()
            output.seek(max(0, size - MAX_OUTPUT_CHARS * 3))
            text = output.read().decode("utf-8", "replace").replace("\r\n", "\n").strip()
        if len(text) > MAX_OUTPUT_CHARS or size > MAX_OUTPUT_CHARS * 3:
            text = "... (start cut)\n" + text[-MAX_OUTPUT_CHARS:]
        return process.returncode, (text + note).strip()


def _kill_tree(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        import signal
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.wait(5)
    except subprocess.TimeoutExpired:
        process.kill()
