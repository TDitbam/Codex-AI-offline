"""The project folder the AI works in: reading, searching, changing files, running commands.

Every path is checked to be inside the folder. Changes are prepared first
(``Change``) and written only by ``apply``, after the user allowed them.
"""
import difflib
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .process import NO_WINDOW, popen

SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache",
             ".pytest_cache", ".ruff_cache", ".idea", ".vs", ".gradle", ".tools", "dist", "build", "target", "ai-log"}
MAX_FILE_BYTES = 2_000_000
MAX_SEARCH_BYTES = 1_000_000
MAX_LIST = 300
MAX_MATCHES = 80
MAX_READ_LINES = 400
MAX_READ_CHARS = 16_000
MAX_OUTPUT_CHARS = 8_000
COMMAND_TIMEOUT = 180
# Lines that name something, in the usual languages. Rough on purpose: a map, not a parser.
SYMBOL = re.compile(
    r"^\s*(?:(?:export|default|public|private|protected|internal|static|abstract|final|async|pub(?:\([^)]*\))?|override|sealed|partial|data|open)\s+)*"
    r"(?:(?:class|interface|struct|enum|trait|impl|def|function\*?|func|fn|fun|namespace|module|object|record|component)\s+[\w$.<>()* ]*\w"
    r"|(?:const|let|var)\s+[\w$]+\s*=\s*(?:async\s*)?(?:\([^)]*\)|[\w$]+)\s*=>)")
CODE = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".vue", ".java", ".kt", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".c", ".h",
        ".cpp", ".hpp", ".cc", ".dart", ".lua", ".ps1", ".psm1", ".qml", ".scala"}


class ToolError(ValueError):
    """Something the model (or the user) asked for cannot be done; the text says why."""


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
    diff: list              # unified diff lines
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
        self.guard = None       # guard(change) raises ToolError for changes that are not allowed now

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

    def list_files(self, path="."):
        start = self.resolve(path)
        if not start.is_dir():
            raise ToolError("Folder not found: %s" % path)
        lines = []
        for folder, skipped, files in self._walk(start):
            lines += ["%s/ (contents not listed)" % self.relative(folder / name) for name in skipped]
            lines += [self.relative(folder / name) for name in files]
            if len(lines) > MAX_LIST:
                return "\n".join(lines[:MAX_LIST]) + "\n... more files; list a subfolder to see them"
        return "\n".join(lines) or "(empty folder)"

    def file_names(self, limit=5000):
        names = []
        for folder, _skipped, files in self._walk(self.root):
            names += [self.relative(folder / name) for name in files]
            if len(names) > limit:
                break
        return names[:limit]

    def outline(self, path=".", cancel=None):
        """Classes and functions with their line numbers, file by file."""
        start = self.resolve(path)
        if not start.exists():
            raise ToolError("Not found: %s" % path)
        lines = []
        groups = self._walk(start) if start.is_dir() else [(start.parent, [], [start.name])]
        for folder, _skipped, files in groups:
            for name in files:
                if cancel is not None:
                    cancel.check()
                full = folder / name
                if full.suffix.lower() not in CODE:
                    continue
                try:
                    if full.stat().st_size > MAX_SEARCH_BYTES:
                        continue
                    text = decode(self.resolve(full).read_bytes()).text
                except (OSError, ToolError):
                    continue
                found = ["  %d: %s" % (number, line.rstrip()[:120]) for number, line in enumerate(text.split("\n"), 1)
                         if SYMBOL.match(line[:300])]
                lines += ["%s (%d lines)" % (self.relative(full), text.count("\n") + 1)] + found
                if len(lines) > MAX_LIST:
                    return "\n".join(lines[:MAX_LIST]) + "\n... more; give a subfolder or a file"
        return "\n".join(lines) or "No code files."

    def read_file(self, path, start_line=1, end_line=None):
        lines = self.load(path).text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        total = len(lines)
        start = max(1, start_line)
        end = min(total, end_line or total, start + MAX_READ_LINES - 1)
        if total and start > total:
            raise ToolError("The file has only %d lines." % total)
        shown, size = [], 0
        for line in lines[start - 1:end]:
            size += len(line) + 1
            if shown and size > MAX_READ_CHARS:
                break
            shown.append(line[:MAX_READ_CHARS])
        end = start + len(shown) - 1
        head = "%s, lines %d-%d of %d" % (path, start if total else 0, end, total)
        if end < total:
            head += " (continue with start_line=%d)" % (end + 1)
        return head + "\n" + "\n".join(shown)

    def search_text(self, query, path=".", cancel=None):
        if not query:
            raise ToolError("query is empty")
        start = self.resolve(path)
        needle, found = query.lower(), []
        groups = self._walk(start) if start.is_dir() else [(start.parent, [], [start.name])]
        for folder, _skipped, files in groups:
            for name in files:
                if cancel is not None:
                    cancel.check()
                full = folder / name
                try:
                    if full.stat().st_size > MAX_SEARCH_BYTES:
                        continue
                    text = decode(self.resolve(full).read_bytes()).text
                except (OSError, ToolError):
                    continue
                if needle not in text.lower():
                    continue
                for number, line in enumerate(text.split("\n"), 1):
                    if needle in line.lower():
                        found.append("%s:%d: %s" % (self.relative(full), number, line.strip()[:200]))
                        if len(found) >= MAX_MATCHES:
                            return "\n".join(found) + "\n... more matches; use a longer query"
        return "\n".join(found) or "No matches."

    # ----- changing -----

    def _change(self, full, before, old_text, after, new_text):
        path = self.relative(full)
        if before == after:
            raise ToolError("Nothing to change: the file already has this content.")
        diff = list(difflib.unified_diff(old_text.split("\n"), new_text.split("\n"),
                                         "a/" + path if before is not None else "(new file)", "b/" + path, lineterm=""))
        change = Change(path, before, after, diff)
        if self.guard is not None:
            self.guard(change)
        return change

    def prepare_write(self, path, content):
        full = self.resolve(path, writing=True)
        content = content.replace("\r\n", "\n")
        if full.is_dir():
            raise ToolError("This is a folder: %s" % path)
        if full.exists():
            old = self.load(path)
            try:
                after = old.encode(content)
            except UnicodeEncodeError:
                after = content.encode("utf-8")
            return self._change(full, old.raw, old.text, after, content)
        return self._change(full, None, "", content.encode("utf-8"), content)

    def prepare_edit(self, path, old_text, new_text):
        full = self.resolve(path, writing=True)
        old = self.load(path)
        old_text, new_text = old_text.replace("\r\n", "\n"), new_text.replace("\r\n", "\n")
        if not old_text:
            raise ToolError("old_text is empty. Use write_file to create a file.")
        count = old.text.count(old_text)
        if count != 1:
            raise ToolError("old_text was not found. Read the file again and copy the text exactly, with its indentation."
                            if not count else
                            "old_text appears %d times. Include more surrounding lines so it is unique." % count)
        text = old.text.replace(old_text, new_text)
        try:
            after = old.encode(text)
        except UnicodeEncodeError:
            after = text.encode("utf-8")
        return self._change(full, old.raw, old.text, after, text)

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
            texts = []
            for raw in (old, new):
                try:
                    texts.append(decode(raw).text if raw is not None else "")
                except ToolError:
                    texts.append(None)
            diff = [] if None in texts else list(difflib.unified_diff(texts[0].split("\n"), texts[1].split("\n"), "a/" + path if old is not None else "(new file)",
                                                                      "b/" + path if new is not None else "(deleted)", lineterm=""))
            self._undo.append(Change(path, old, new, diff, self._task))
            paths.append(path)
        return paths, lost

    def _current(self, full):
        return full.read_bytes() if full.exists() else None

    def apply(self, change):
        full = self.resolve(change.path, writing=True)
        if self._current(full) != change.before:
            raise ToolError("The file changed in the meantime. Read it again first.")
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(change.after)
        change.task = self._task
        self._undo.append(change)

    def changed_after(self, change):
        """Did a command change the file just saved? Then undo must know the new content."""
        try:
            now = self.resolve(change.path).read_bytes()
        except (ToolError, OSError):
            return False
        before, change.after = change.after, now
        return now != before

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
            process = popen(arguments, {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", **environment()}, cwd=self.root,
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
