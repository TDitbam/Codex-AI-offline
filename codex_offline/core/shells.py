"""Running a command for the AI in any shell of Windows: PowerShell, cmd and PowerShell 7.

opencode itself only knows one shell. With ``free`` everything may run. Without it the same things are refused as
in the shell of opencode, and the words are looked at more strictly here, because cmd has many ways to call another
program. Like there, the rules see only the text: a program that the AI wrote can do anything.
Ending programs always goes through Stopper, or "taskkill /IM python.exe" would end this app too.
"""
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .chat import tool_of
from .git import environment
from .process import NO_WINDOW, popen
from .workspace import ToolError, _kill_tree

WAIT, LONGEST_WAIT = 120, 1800      # seconds
MOST = 8000                         # characters of output
SHELLS = ("powershell", "cmd", "pwsh")
RUN_TOOL = tool_of("run_command", "Run a command in the shell you name: powershell, cmd (batch commands, dir, &&) or pwsh (PowerShell 7). It starts in the project folder and gives back the exit code and the output.",
                   ["shell", "command"],
                   shell=("string", "powershell, cmd or pwsh"), command=("string", "The command, written for that shell. Several lines are allowed"),
                   seconds=("integer", "How long it may take, default 120, at most 1800"),
                   background=("string", "yes for a program that goes on running, such as a server or a window; you get its process id"))
READING = {"status", "diff", "log", "show", "ls-files"}
DELETING = {"rm", "del", "erase", "rd", "rmdir", "ri", "remove-item"}
_KILL = re.compile(r"^\s*(?:taskkill(?:\.exe)?|Stop-Process|spps|kill)\b(.*)$", re.I | re.S)
_WHICH = re.compile(r"(?:[/-](?:PID|Id)\s+|\bPID\s+eq\s+)(\d+)|(?:[/-](?:IM|Name|ProcessName)\s+|\bIMAGENAME\s+eq\s+)\"?([\w.+-]+(?: [\w.+]+)*)", re.I)
_AWAY = re.compile(r"(?:^|[\s\"'=(])(?:~(?=[/\\\s]|$)|\$HOME\b|\$env:\w*(?:PROFILE|APPDATA|HOMEPATH|SystemRoot|windir|ProgramFiles)|%\w*(?:PROFILE|APPDATA|HOMEPATH|SystemRoot|windir|ProgramFiles)[^%]*%)", re.I)
_UP = re.compile(r"(?:^|[\s\"'/\\=])\.\.(?:[/\\\s\"']|$)")
_PATH = re.compile(r"(?<![\w/])([A-Za-z]):([\\/][^\"';|&<>*?\n]*)")


def decode(data):
    """Most programs write UTF-8, some of Windows UTF-16, and old ones the code page of the PC."""
    if b"\0" in data[:400]:
        return data.decode("utf-16-le", "replace").lstrip("\ufeff")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("oem" if os.name == "nt" else "latin-1", "replace")


def refusal(command, root, refused):
    """Why this may not run without ``free``, or "". ``refused``: names of programs, as in opencode.py."""
    names = {name.lower() for name in refused}
    words = [word.strip("\"'`").replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".exe") for word in re.split(r"[\s;&|()<>{}=`]+", command) if word]
    for number, word in enumerate(words):
        if word == "git":
            if (words[number + 1] if number + 1 < len(words) else "") in READING:
                continue
            return "Git can only be read here (status, diff, log, show)."
        if word in names:
            return "'%s' is refused here." % word + (" Delete with the tool delete_files." if word in DELETING else "")
    if _UP.search(command) or _AWAY.search(command):
        return "Only the project folder may be used."
    inside = os.path.normcase(str(root))
    for letter, rest in _PATH.findall(command):
        full = os.path.normcase(os.path.normpath("%s:%s" % (letter, rest.strip())))
        # Without quotes more words may follow the path.
        if full != inside and not full.startswith((inside + os.sep, inside + " ")):
            return "Only the project folder may be used: %s:%s" % (letter, rest[:80])
    return ""


def arguments(shell, command):
    """What to start. A text instead of a list for cmd, which has its own idea of quotes."""
    if shell == "cmd":      # only a cmd that starts after chcp writes Thai; the command comes from the environment, so the first one cannot misread it
        return 'cmd.exe /d /v:on /s /c "chcp 65001>nul & cmd.exe /d /v:off /s /c "!CODEX_RUN!""'
    script = "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + command + "\n$ok = $?; if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }; if (-not $ok) { exit 1 }"
    return [shell + ".exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script]


class Runner:
    """``group``: a process.Group that learns what was started. ``stopper``: a tools.Stopper. ``refused``: see refusal."""

    def __init__(self, root, group, stopper, refused, free=False, proxy=""):
        self.root, self.group, self.stopper, self.refused, self.free = Path(root), group, stopper, refused, free
        self.env = {"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", **environment()}
        if not free and proxy:
            for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
                self.env[name] = self.env[name.lower()] = proxy

    def tools(self):
        return [(RUN_TOOL, self.run)]

    def run(self, given, cancel):
        shell, command = str(given.get("shell") or "powershell").strip().lower().removesuffix(".exe"), str(given.get("command") or "").strip()
        shell = {"batch": "cmd", "bat": "cmd", "ps": "powershell"}.get(shell, shell)
        if shell not in SHELLS:
            raise ToolError("shell must be one of: " + ", ".join(SHELLS))
        if not command:
            raise ToolError("command is empty")
        if shell == "pwsh" and not shutil.which("pwsh"):
            raise ToolError("PowerShell 7 is not on this PC. Use shell=powershell.")
        ended = self._end(command, cancel)
        if ended:
            return ended
        if not self.free:
            why = refusal(command, self.root, self.refused)
            if why:
                raise ToolError(why + " The owner can allow everything with the switch \"ไม่จำกัด AI\" in the settings.")
        what = arguments(shell, command)
        self.env["CODEX_RUN"] = " & ".join(line.strip() for line in command.splitlines() if line.strip()) if shell == "cmd" else ""
        if str(given.get("background") or "").strip().lower() in ("yes", "true", "1"):
            process = self._popen(what, subprocess.DEVNULL)
            return "Started with process id %d. Look at it with system_status and end it with stop_program." % process.pid
        try:
            seconds = min(max(int(given.get("seconds") or WAIT), 1), LONGEST_WAIT)
        except (TypeError, ValueError):
            seconds = WAIT
        code, output = self._start(what, seconds, cancel)
        return "Exit code: %s\n%s" % (code, output or "(no output)")

    def _end(self, command, cancel):
        """A command that ends programs, done the safe way; "" for any other command."""
        found = _KILL.match(command)
        if not found:
            if re.search(r"\b(?:taskkill|Stop-Process|spps)\b", command, re.I):
                raise ToolError("End programs with a command of its own, or with the tool stop_program.")
            return ""
        wanted = [number or name.strip() for number, name in _WHICH.findall(found.group(1))] or re.findall(r"\b\d{2,}\b", found.group(1))
        if not wanted:
            raise ToolError("Say which program: its process id, or its name.")
        return "\n".join(self.stopper.stop({"program": one}, cancel) for one in wanted)

    def _popen(self, what, output):
        try:
            process = popen(what, self.env, cwd=self.root, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, **NO_WINDOW)
        except OSError as error:
            raise ToolError("It could not be started: %s" % error) from error
        self.group.add(process)
        return process

    def _start(self, what, seconds, cancel):
        """(exit code, output)"""
        with tempfile.TemporaryFile() as output:        # no pipe: a program that is left running cannot block reading
            process, end, note = self._popen(what, output), time.monotonic() + seconds, ""
            while process.poll() is None:
                if cancel.is_set() or time.monotonic() > end:
                    _kill_tree(process)
                    cancel.check()
                    note = "\n(stopped after %d seconds)" % seconds
                    break
                time.sleep(0.05)
            start = max(0, output.seek(0, os.SEEK_END) - MOST * 3)
            output.seek(start - start % 2)      # UTF-16 stays in step
            text = decode(output.read()).replace("\r\n", "\n").strip()
        return process.returncode, ("... (start cut)\n" + text[-MOST:] if len(text) > MOST else text) + note
