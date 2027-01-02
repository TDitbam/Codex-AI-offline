"""Git for the project. The AI works on the branch of the owner, every good step is a commit that begins with "AI: ".

Only to_main, start, put_away and commit change the repository, and only on this PC. push sends it away,
when the user turned that on.
"""
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .process import NO_WINDOW, clean_env, popen
from .workspace import ToolError

# Never put into a commit by the app itself: it could be sent to a public place later.
SECRET = re.compile(r"(^|/)(\.env(\.(?!example|sample|template)[^/]*)?|id_(rsa|dsa|ecdsa|ed25519)|[^/]*\.(pem|key|pfx|p12|keystore)|credentials\.json|secrets?\.(json|ya?ml|toml))$", re.I)


def find_git():
    found = shutil.which("git")
    if found or os.name != "nt":
        return found
    folders = [os.environ.get("ProgramFiles"), os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]
    for folder in filter(None, folders):
        program = Path(folder) / "Git/cmd/git.exe"
        if program.is_file():
            return str(program)
    # GitHub Desktop brings its own.
    desktop = Path(os.environ.get("LOCALAPPDATA", "")) / "GitHubDesktop"
    return next((str(path) for path in sorted(desktop.glob("app-*/resources/app/git/cmd/git.exe"), reverse=True)), None)


def environment():
    """For commands: finds the Git of GitHub Desktop too, and fails instead of waiting for a password nobody can type."""
    env, program = {"GIT_TERMINAL_PROMPT": "0"}, None if shutil.which("git") else find_git()
    if program:
        path = clean_env({"PATH": os.environ.get("PATH", "")}, getattr(sys, "_MEIPASS", None)).get("PATH", "")
        env["PATH"] = path + os.pathsep + str(Path(program).parent)
    return env


def _git(workspace, *arguments, timeout=15):
    program = find_git()
    if not program:
        raise ToolError("ไม่พบ Git ในเครื่อง ติดตั้ง Git หรือ GitHub Desktop ก่อน")
    process = popen([program, "-c", "core.fsmonitor=false", "-c", "core.quotepath=false", *arguments], {"GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"},
                    cwd=workspace.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **NO_WINDOW)
    try:
        output, error = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        raise ToolError("Git ใช้เวลานานเกินไป") from None
    return process.returncode, output.decode("utf-8", "replace").replace("\r\n", "\n"), error.decode("utf-8", "replace").strip()


def _open_work(workspace):
    """Changed and new files of the owner that are in no commit yet."""
    code, output, error = _git(workspace, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--", ".", ":(exclude)ai-log")
    if code:
        raise ToolError("Git: " + error[:300])
    return [line[3:] for line in output.split("\0") if len(line) > 3]


def put_away(workspace):
    """Commit the open work of the owner, so that it is not mixed with what the AI does. Returns its files."""
    if not find_git() or _git(workspace, "rev-parse", "--is-inside-work-tree")[0]:
        return []
    if any((Path(_git(workspace, "rev-parse", "--absolute-git-dir")[1].strip()) / name).exists() for name in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD")):
        raise ToolError("Git กำลังรวมงานค้างอยู่ ทำให้เสร็จใน GitHub Desktop ก่อน")
    paths = _open_work(workspace)
    secret = [path for path in paths if SECRET.search(path)]
    if secret:
        raise ToolError("ไฟล์นี้อาจมีรหัสลับ จึงไม่ commit ให้: %s ใส่ชื่อไฟล์ใน .gitignore หรือ commit เองก่อน" % ", ".join(secret[:5]))
    if not paths:
        return []
    for arguments in (("add", "-A", "--", ".", ":(exclude)ai-log"), ("commit", "-q", "-m", "เก็บงานก่อนให้ AI เริ่ม (%d ไฟล์)" % len(paths))):
        code, output, error = _git(workspace, *arguments, timeout=120)
        if code:
            raise ToolError("เก็บงานที่ค้างใน Git ไม่ได้: " + (error or output)[:300])
    return paths


def push(workspace):
    """Send the branch of the owner to where it always goes, never by force, and never work of the AI that the owner has not sent.
    Returns "" or why it did not work."""
    name = current_branch(workspace)
    if not name or name.startswith("ai-loop-"):
        return "อยู่บน branch ของ AI จึงไม่ push"
    if _git(workspace, "rev-parse", "--abbrev-ref", "@{upstream}")[0]:
        return "branch นี้ยังไม่เคย publish"
    steps = sum(line.startswith("AI: ") for line in _git(workspace, "log", "--format=%s", "@{upstream}..HEAD")[1].split("\n"))
    if steps:
        return "มีงานของ AI %d ขั้นที่ยังไม่ได้ push ดูก่อนแล้ว push เองใน GitHub Desktop" % steps
    try:
        code, output, error = _git(workspace, "push", "--porcelain", timeout=120)
    except ToolError as problem:
        return str(problem)
    return "" if code == 0 else (error or output)[-300:]


def to_main(workspace):
    """Older versions left the project on a branch "ai-loop-...": go back to main. Its work stays on that branch. Returns its name or ""."""
    now = current_branch(workspace)
    if not now.startswith("ai-loop-"):
        return ""
    for name in ("main", "master"):
        if _git(workspace, "rev-parse", "--verify", "--quiet", "refs/heads/" + name)[0] == 0:
            code, _output, error = _git(workspace, "switch", name, timeout=60)
            if code:
                raise ToolError("กลับไป %s ไม่ได้: %s" % (name, error[:300]))
            return now
    return ""


def start(workspace):
    """The branch the AI works on, which is the one the owner uses, or "" without Git. A tag marks where it began, so that all of it can be undone."""
    if not find_git() or _git(workspace, "rev-parse", "--is-inside-work-tree")[0]:
        return ""
    name = current_branch(workspace)
    if not name:
        raise ToolError("Git ไม่ได้อยู่บน branch ไหน เลือก branch ใน GitHub Desktop ก่อน")
    if _git(workspace, "rev-parse", "--verify", "--quiet", "HEAD")[0] == 0 and not _git(workspace, "tag", "--points-at", "HEAD", "--list", "before-ai-*")[1].strip():
        _git(workspace, "tag", "before-ai-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    return name


def place(workspace):
    """Branch and commit as one text, "" without Git: the same place means the same files, apart from open work."""
    name = current_branch(workspace)
    return name + "@" + _git(workspace, "rev-parse", "--short", "HEAD")[1].strip() if name else ""


def current_branch(workspace):
    """"" when the folder does not use Git."""
    return _git(workspace, "branch", "--show-current")[1].strip() if find_git() else ""


def commit(workspace, paths, message):
    """Commit only these files. Files that Git ignores are left out."""
    added = [path for path in paths if _git(workspace, "--literal-pathspecs", "add", "--", path)[0] == 0]
    if not added or _git(workspace, "--literal-pathspecs", "diff", "--cached", "--quiet", "--", *added)[0] == 0:
        return
    code, output, error = _git(workspace, "--literal-pathspecs", "commit", "-q", "-m", message, "--", *added, timeout=120)
    if code:
        raise ToolError((error or output)[:300])
