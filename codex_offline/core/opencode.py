"""Lets opencode (https://opencode.ai, MIT) do a whole job by itself, with a model of Ollama on this PC.

opencode asks nobody while it works. So it gets rules (no deleting, no Git changes, nothing outside
the project) and a dead proxy, which keeps it and the commands it starts off the internet. The rules
look at the text of a command: a program that the AI wrote can still do anything when it runs.
Everything it changed in the project can be taken back, see Workspace.adopt.
"""
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from .download import fetch, program_folder
from .ollama import OllamaError
from .process import NO_WINDOW, popen
from .workspace import ToolError, _kill_tree

VERSION = "2.7.0"
ARCHIVE = ("opencode-%s-windows-x64.zip" % VERSION, "https://github.com/anomalyco/opencode/releases/download/v%s/opencode-windows-x64.zip" % VERSION,
           132624136, "f4c6984bf4c2a1992ddaba521ffb6d2010928257b625a73c503f7f793c0dd7fa")
SILENCE = 900       # seconds without any sign of life: it hangs
MAX_CONTEXT = 32768     # more does not fit on a graphics card with 8 GB, and then everything crawls
DEAD_PROXY = "http://127.0.0.1:9"
# Shell commands that are refused. The last matching rule wins.
REFUSED = ("git", "gh", "rm", "rmdir", "rd", "del", "erase", "ri", "Remove-Item", "Clear-Content", "format", "diskpart", "curl", "wget", "iwr", "irm",
           "Invoke-WebRequest", "Invoke-RestMethod", "Start-BitsTransfer", "ssh", "scp", "winget", "choco", "scoop", "msiexec", "reg", "schtasks", "sc", "setx",
           "netsh", "icacls", "takeown", "Set-ExecutionPolicy", "shutdown", "Restart-Computer", "Stop-Computer", "Stop-Process", "taskkill", "kill",
           "Invoke-Expression", "iex")
HARMLESS = ("git status", "git diff", "git log", "git show", "git ls-files")


class Unready(OllamaError):
    """Our Ollama does not start or died: waiting may help, and the job is not to blame."""


def folder():
    return program_folder() / ("opencode-" + VERSION)


def program():
    """How to start opencode, or None when it was not downloaded."""
    path = folder() / "opencode.exe"
    return [str(path)] if path.is_file() else None


def download(show, cancel):
    """Get the fixed version once, only when the user asks for it. ``show(percent)``."""
    place, done = folder(), 0

    def progress(count):
        nonlocal done
        done += count
        show(done * 100 // ARCHIVE[2])
    place.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(place).free < 1 << 30:
        raise ToolError("พื้นที่ว่างไม่พอ ต้องมีอย่างน้อย 1 GB")
    fetch(ARCHIVE, place, progress, cancel)
    archive, part = place / ARCHIVE[0], place / "opencode.exe.part"
    try:
        with zipfile.ZipFile(archive) as source, source.open("opencode.exe") as packed, open(part, "wb") as target:
            shutil.copyfileobj(packed, target, 1 << 20)
    except (OSError, KeyError, zipfile.BadZipFile) as error:
        raise ToolError("แตกไฟล์ opencode ไม่ได้: %s" % error) from error
    os.replace(part, place / "opencode.exe")
    archive.unlink()


def config(model, url, num_ctx, think, home=""):
    rules = [("*", "*", "allow"), ("external_directory", "*", "deny"), ("webfetch", "*", "deny"), ("websearch", "*", "deny"), ("question", "*", "deny"),
             ("opencode_*", "*", "deny"), ("execute", "*", "deny"), ("edit", ".git/*", "deny"), ("edit", "*/.git/*", "deny")]
    if home:    # long output of its own commands is kept there
        rules.append(("external_directory", str(home).replace("\\", "/") + "/data/opencode/shell/*", "allow"))
    rules += [("shell", name + " *", "deny") for name in REFUSED] + [("shell", name + ".exe *", "deny") for name in REFUSED]
    rules += [("shell", name + " *", "allow") for name in HARMLESS]
    return {
        "$schema": "https://opencode.ai/config.json", "update": "disable", "formatter": False, "automations": False, "snapshots": False,
        "policies": [{"action": "provider.use", "resource": "*", "effect": "deny"}, {"action": "provider.use", "resource": "ollama", "effect": "allow"}],
        "permissions": [dict(zip(("action", "resource", "effect"), rule)) for rule in rules],
        "providers": {"ollama": {"settings": {"baseURL": url + "/v1"}, "models": {model: {
            "limit": {"context": num_ctx, "output": num_ctx // 4}, "body": {} if think else {"reasoning_effort": "none"}}}}}}


class Server:
    """An Ollama of our own, because opencode cannot tell Ollama how much context to use."""

    def __init__(self, num_ctx, cancel):
        name = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = "http://127.0.0.1:%d" % port
        try:
            self.process = popen([name, "serve"], {"OLLAMA_HOST": "127.0.0.1:%d" % port, "OLLAMA_CONTEXT_LENGTH": str(num_ctx), "OLLAMA_NUM_PARALLEL": "1",
                                                   "OLLAMA_KEEP_ALIVE": "30m"}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **NO_WINDOW)
        except OSError as error:
            raise Unready("เปิด Ollama ให้ opencode ไม่ได้: %s" % error) from error
        try:
            self._wait(cancel)
        except BaseException:
            self.close()
            raise

    def _wait(self, cancel):
        opener, end = urllib.request.build_opener(urllib.request.ProxyHandler({})), time.monotonic() + 30
        while True:
            cancel.check()
            try:
                opener.open(self.url + "/api/version", timeout=2).close()
                return
            except OSError:
                if self.process.poll() is not None or time.monotonic() > end:
                    raise Unready("Ollama สำหรับ opencode ไม่ตอบ") from None
            time.sleep(0.2)

    def alive(self):
        return self.process.poll() is None

    def close(self):
        if self.process.poll() is None:
            _kill_tree(self.process)


def _shown(path, root):
    try:
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        return str(path)


def row(part, root):
    """A finished tool of opencode as a row of the chat."""
    state = part.get("state") or {}
    given, name, ok = state.get("input") or {}, str(part.get("tool") or "?"), state.get("status") == "completed"
    if name in ("edit", "write", "patch"):
        text = "แก้ไฟล์  " + _shown(given.get("path") or "", root)
        detail = given.get("content") or "\n".join("%s %s" % (sign, line) for sign, key in (("-", "oldString"), ("+", "newString"))
                                                   for line in str(given.get(key) or "").split("\n"))
    elif name == "shell":
        text, detail = "run_command  " + str(given.get("command") or ""), state.get("output")
    else:
        text, detail = "%s  %s" % (name, _shown(given.get("path") or given.get("pattern") or "", root)), state.get("output")
    if not ok:
        detail = state.get("error")
    return {"text": text[:400], "ok": ok, "detail": (detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))[:8000]}


def run(question, root, model, num_ctx, think, home, emit, cancel, session="", limit=0, server=None):
    """One job from start to end. ``emit(kind, value)``: doing, tool, text. Returns (session for the next question, last answer, problem or "").

    ``limit``: the most seconds it may take, 0 for no end. ``server``: one that stays open for the next question.
    """
    start = program()
    if start is None:
        raise ToolError("ยังไม่ได้ดาวน์โหลด opencode")
    num_ctx = min(num_ctx, MAX_CONTEXT)
    emit("doing", "กำลังเตรียม opencode...")
    own = server is None
    server = server or Server(num_ctx, cancel)
    process = None
    try:
        home = Path(home)
        (home / "config/opencode").mkdir(parents=True, exist_ok=True)
        (home / "config/opencode/opencode.json").write_text(json.dumps(config(model, server.url, num_ctx, think, home)), encoding="utf-8")
        env = {"XDG_%s_HOME" % name.upper(): str(home / name) for name in ("config", "data", "cache", "state")}
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            env[name] = env[name.lower()] = DEAD_PROXY
        env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
        arguments = start + ["run", "--standalone", "--auto", "--format", "json", "--model", "ollama/" + model] + (["--session", session] if session else [])
        answer, problem, started, last, ended = "", "", time.monotonic(), [time.monotonic()], []
        with open(home / "last.log", "wb") as errors:
            process = popen(arguments + ["--", question], {**env, "PYTHONUTF8": "1"}, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, **NO_WINDOW)

            def stop():
                _kill_tree(process)

            def watch():
                while process.poll() is None:
                    now = time.monotonic()
                    reason = "ollama" if not server.alive() else "silent" if now - last[0] > SILENCE else "long" if limit and now - started > limit else ""
                    if reason:
                        ended.append(reason)
                        stop()
                        return
                    time.sleep(1)
            cancel.on_cancel(stop)
            threading.Thread(target=watch, daemon=True).start()
            emit("doing", "opencode กำลังทำงาน...")
            for line in process.stdout:
                last[0] = time.monotonic()
                try:
                    event = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                part, session = event.get("part") or {}, event.get("sessionID") or session
                if event.get("type") == "tool_use":
                    emit("tool", row(part, root))
                elif event.get("type") == "text" and str(part.get("text") or "").strip():
                    answer = part["text"].strip()
                    emit("text", answer + "\n\n")
                elif event.get("type") == "error":
                    problem = str(event.get("error") or part or "ไม่ทราบสาเหตุ")[:500]
            code = process.wait()
            cancel.forget(stop)
        cancel.check()
        if not server.alive():
            raise Unready("Ollama ปิดไปกลางงาน")
        if ended:
            problem = "opencode เงียบไปนานเกิน %d นาที จึงหยุดให้" % (SILENCE // 60) if ended[0] == "silent" else "opencode ใช้เวลาเกิน %d นาที จึงหยุดให้" % (limit // 60)
        elif problem or code:
            problem = "opencode มีปัญหา: %s" % (problem or "exit code %s ดูที่ %s" % (code, home / "last.log"))
        return session, answer, problem
    finally:
        if process is not None and process.poll() is None:
            _kill_tree(process)
        if own:
            server.close()
