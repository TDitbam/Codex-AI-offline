"""Lets opencode (https://opencode.ai, MIT) do a whole job by itself, with a model of Ollama on this PC.

opencode asks nobody while it works. So it gets rules (no deleting, no Git changes, nothing outside
the project) and a dead proxy, which keeps it and the commands it starts off the internet; when the user
allows it, it can search the web through this app, see tools.py. The rules
look at the text of a command: a program that the AI wrote can still do anything when it runs.
Everything it changed in the project can be taken back, see Workspace.adopt.
``free``: the user switched all of this off; then only the files of the project can be taken back.
A model named "opencode/..." is not on this PC: it is one of the free ones in the cloud of opencode, only when the user switched
that on. What opencode reads in the project then leaves the PC.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from .download import fetch, program_folder
from .git import environment
from .ollama import OllamaError
from .process import NO_WINDOW, Group, popen
from .project import about_itself
from .shells import Runner
from . import trying
from .tools import FREE_HINT, HINT, NAME, Deleter, Stopper, ToolServer
from .workspace import ToolError, Workspace, _kill_tree

VERSION = "2.7.0"
ARCHIVE = ("opencode-%s-windows-x64.zip" % VERSION, "https://github.com/anomalyco/opencode/releases/download/v%s/opencode-windows-x64.zip" % VERSION,
           132624136, "f4c6984bf4c2a1992ddaba521ffb6d2010928257b625a73c503f7f793c0dd7fa")
SILENCE = 900       # seconds without any sign of life: it hangs
MAX_CONTEXT = 32768     # more does not fit on a graphics card with 8 GB, and then everything crawls
DEAD_PROXY = "http://127.0.0.1:9"
CLOUD = "opencode/"
CLOUD_HOSTS = ",opencode.ai,.opencode.ai,models.dev"     # with rules, only these get past the dead proxy
# Not the fault of the job: waiting helps.
CLOUD_TROUBLE = re.compile(r"\b(?:429|5\d\d)\b|rate.?limit|too many|quota|usage.?limit|free usage|overload|unavailable|network|ECONN|ENOTFOUND|fetch failed|unable to connect|timed? ?out", re.I)
# Shell commands that are refused. The last matching rule wins.
REFUSED = ("git", "gh", "rm", "rmdir", "rd", "del", "erase", "ri", "Remove-Item", "Clear-Content", "format", "diskpart", "curl", "wget", "iwr", "irm",
           "Invoke-WebRequest", "Invoke-RestMethod", "Start-BitsTransfer", "ssh", "scp", "winget", "choco", "scoop", "msiexec", "reg", "schtasks", "sc", "setx",
           "netsh", "icacls", "takeown", "Set-ExecutionPolicy", "shutdown", "Restart-Computer", "Stop-Computer", "Stop-Process", "taskkill", "kill",
           "Invoke-Expression", "iex")
CALLERS = ("cmd", "wsl", "bash")       # they would run the others; cmd is in run_command, which looks inside
REFUSAL = """โปรแกรมไม่ให้ AI ใช้คำสั่งนี้ เพราะย้อนกลับไม่ได้ ต่อเน็ต แก้ Git หรือออกนอกโฟลเดอร์โปรเจกต์ AI ทำงานต่อด้วยวิธีอื่นได้ (การลบไฟล์และปิดโปรแกรมมีเครื่องมือให้แล้ว)"""
LOOK_ONLY = "You can only read now: editing files and running commands is switched off. Write your answer as text.\n"
ENDING = ("taskkill", "TASKKILL", "Stop-Process", "stop-process", "spps", "kill", "pkill", "killall")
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


def is_cloud(model):
    return model.startswith(CLOUD)


def cloud_models(home):
    """The free models in the cloud of opencode now; the list changes often. Others could cost money, so they are left out."""
    start = program()
    if start is None:
        raise ToolError("ต้องดาวน์โหลด opencode ก่อน")
    home = Path(home)       # a home of its own: no rules that hide them, no account
    home.mkdir(parents=True, exist_ok=True)
    env = {"XDG_%s_HOME" % name.upper(): str(home / name) for name in ("config", "data", "cache", "state")}
    with tempfile.TemporaryFile() as output:
        process = popen(start + ["models", "--standalone"], env, cwd=home, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL, **NO_WINDOW)
        try:
            process.wait(40)
        except subprocess.TimeoutExpired:
            _kill_tree(process)
        output.seek(0)
        names = output.read().decode("utf-8", "replace").split()
    found = sorted(name for name in names if is_cloud(name) and (name.endswith("-free") or name == CLOUD + "big-pickle"))
    if not found:
        raise ToolError("ดูรายชื่อโมเดล cloud ไม่ได้ ตรวจอินเทอร์เน็ตแล้วลองอีกครั้ง")
    return found


class Cloud:
    """Stands where Server stands when nothing runs on this PC."""
    url, process = "", None

    def alive(self):
        return True

    def close(self):
        pass


def config(model, url, num_ctx, think, home="", mcp=None, free=False, look_only=False):
    # No protection: nobody is there to answer, others confuse small models, and ending programs by name ended this app too; for that there is a tool.
    # Its own web search asks the user first, so alone it is always cancelled; ours takes its place.
    always = [("*", "*", "allow"), ("question", "*", "deny"), ("websearch", "*", "deny"), ("opencode_*", "*", "deny"), ("execute", "*", "deny")]
    always += [("shell", name + end, "deny") for name in ENDING for end in ("", " *", ".exe *")]
    rules = [("*", "*", "allow"), ("external_directory", "*", "deny"), ("webfetch", "*", "deny"), ("websearch", "*", "deny"), ("question", "*", "deny"),
             ("opencode_*", "*", "deny"), ("execute", "*", "deny"), ("edit", ".git/*", "deny"), ("edit", "*/.git/*", "deny")]
    if home:    # long output of its own commands is kept there
        rules.append(("external_directory", str(home).replace("\\", "/") + "/data/opencode/shell/*", "allow"))
    rules += [("shell", name + " *", "deny") for name in REFUSED + CALLERS] + [("shell", name + ".exe *", "deny") for name in REFUSED + CALLERS]
    rules += [("shell", name + " *", "allow") for name in HARMLESS]
    if free:
        rules = always
    if look_only:
        rules = rules + [("edit", "*", "deny"), ("shell", "*", "deny")]
    cloud = is_cloud(model)
    return {
        "$schema": "https://opencode.ai/config.json", "update": "disable", "formatter": False, "automations": False, "snapshots": False,
        "policies": [{"action": "provider.use", "resource": "*", "effect": "deny"}, {"action": "provider.use", "resource": "opencode" if cloud else "ollama", "effect": "allow"}],
        "permissions": [dict(zip(("action", "resource", "effect"), rule)) for rule in rules],
        **({} if cloud else {"providers": {"ollama": {"settings": {"baseURL": url + "/v1"}, "models": {model: {
            "limit": {"context": num_ctx, "output": num_ctx // 4}, "body": {} if think else {"reasoning_effort": "none"}}}}}}),
        **({"mcp": mcp} if mcp else {})}


class Server:
    """An Ollama of our own, because opencode cannot tell Ollama how much context to use."""

    def __init__(self, num_ctx, cancel):
        name = shutil.which("ollama") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = "http://127.0.0.1:%d" % port
        try:
            self.process = popen([name, "serve"], {"OLLAMA_HOST": "127.0.0.1:%d" % port, "OLLAMA_CONTEXT_LENGTH": str(num_ctx), "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1",
                                                   "OLLAMA_KEEP_ALIVE": "30m"}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **NO_WINDOW)
        except OSError as error:
            raise Unready("เปิด Ollama ให้ opencode ไม่ได้: %s" % error) from error
        self.group = Group(watch=False)     # when the app dies, it must not stay and keep the graphics card
        self.group.add(self.process)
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
        self.group.close(end=True)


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
    elif name == NAME + "_delete_files":
        text, detail = "ลบไฟล์  " + ", ".join(map(str, given.get("paths") or [])), state.get("output")
    elif name == NAME + "_system_status":
        text, detail = ("ดูเครื่อง  %s %s" % (given.get("about") or "programs", given.get("name") or "")).strip(), state.get("output")
    elif name == NAME + "_stop_program":
        text, detail = "ปิดโปรแกรม  " + str(given.get("program") or "(ดูว่ามีอะไรเปิดอยู่)"), state.get("output")
    elif name == NAME + "_run_command":
        text, detail = "run_command [%s]  %s" % (given.get("shell") or "powershell", given.get("command") or ""), state.get("output")
    elif name == NAME + "_run_tests":
        text, detail = "รัน test  " + str(given.get("file") or "ทั้งหมด"), state.get("output")
    elif name == NAME + "_program_window":
        text, detail = ("คุมโปรแกรม  %s %s %s" % (given.get("action") or "look", given.get("name") or "", given.get("text") or "")).strip(), state.get("output")
    elif name == NAME + "_find_command":
        text, detail = "หาคำสั่ง  " + str(given.get("about") or ""), state.get("output")
    elif name.startswith(NAME + "_"):
        text, detail = "%s  %s" % (name[len(NAME) + 1:], str(given.get("query") or given.get("url") or "")), state.get("output")
    else:
        text, detail = "%s  %s" % (name, _shown(given.get("path") or given.get("pattern") or "", root)), state.get("output")
    if not ok:
        detail = state.get("error")
        if "Permission denied" in str(detail):
            detail = "%s\n\n%s" % (detail, REFUSAL)
    return {"text": text[:400], "ok": ok, "detail": (detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))[:8000]}


def run(question, root, model, num_ctx, think, home, emit, cancel, session="", limit=0, server=None, web=None, free=False, look_only=False):
    """One job from start to end. ``emit(kind, value)``: doing, tool, text. Returns (session for the next question, last answer, problem or "").

    ``limit``: the most seconds it may take, 0 for no end. ``server``: one that stays open for the next question.
    ``web``: a web.Web when it may search the internet. ``free``: no rules and no dead proxy.
    ``look_only``: it reads and thinks, and has no way to change a file.
    """
    start = program()
    if start is None:
        raise ToolError("ยังไม่ได้ดาวน์โหลด opencode")
    num_ctx = min(num_ctx, MAX_CONTEXT)
    emit("doing", "กำลังเตรียม opencode...")
    own = server is None
    cloud = is_cloud(model)
    server = server or (Cloud() if cloud else Server(num_ctx, cancel))
    process = lent = None
    group = Group()
    try:
        home = Path(home)
        stopper = Stopper(group, free, [pid for pid in [getattr(getattr(server, "process", None), "pid", 0)] if pid], root)
        runner = Runner(root, group, stopper, REFUSED + ("wsl", "bash"), free, DEAD_PROXY)
        tools, hint = Deleter(Workspace(root), home / "deleted").tools() + stopper.tools() + runner.tools() + trying.Trier(Workspace(root), stopper._running).tools(), ((FREE_HINT if free else HINT) + trying.HINT).format(name=NAME) + about_itself(Path(root))
        if look_only:
            tools, hint = [], about_itself(Path(root)) + LOOK_ONLY
        if web is not None:
            tools, hint = tools + web.tools(), hint + web.code_hint(NAME + "_", free)
        lent = ToolServer(tools, hint, cancel)
        (home / "config/opencode").mkdir(parents=True, exist_ok=True)
        (home / "config/opencode/opencode.json").write_text(json.dumps(config(model, server.url, num_ctx, think, home, lent.config(), free, look_only)), encoding="utf-8")
        env = {"XDG_%s_HOME" % name.upper(): str(home / name) for name in ("config", "data", "cache", "state")}
        if free:
            env.update(environment())       # the Git of GitHub Desktop
        else:
            for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
                env[name] = env[name.lower()] = DEAD_PROXY
        env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost" + (CLOUD_HOSTS if cloud else "")
        arguments = start + ["run", "--standalone", "--auto", "--format", "json", "--model", model if cloud else "ollama/" + model] + (["--session", session] if session else [])
        answer, problem, started, last, ended = "", "", time.monotonic(), [time.monotonic()], []
        with open(home / "last.log", "wb") as errors:
            process = popen(arguments + ["--", question], {**env, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, **NO_WINDOW)
            group.add(process)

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
        if cloud and problem and CLOUD_TROUBLE.search(problem):
            raise Unready("โมเดล cloud ใช้ไม่ได้ตอนนี้ (อาจครบโควตาฟรี หรือเน็ตมีปัญหา): " + problem[:300])
        if ended:
            problem = "opencode เงียบไปนานเกิน %d นาที จึงหยุดให้" % (SILENCE // 60) if ended[0] == "silent" else "opencode ใช้เวลาเกิน %d นาที จึงหยุดให้" % (limit // 60)
        elif problem or code:
            problem = "opencode มีปัญหา: %s" % (problem or "exit code %s ดูที่ %s" % (code, home / "last.log"))
        return session, answer, problem
    finally:
        if process is not None and process.poll() is None:
            _kill_tree(process)
        group.close(end=bool(limit) or cancel.is_set())     # alone at night, windows must not pile up; else the user may want to see it
        if lent is not None:
            lent.close()
        if own:
            server.close()
