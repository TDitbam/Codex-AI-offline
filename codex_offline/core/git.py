"""Git for the project: a branch of its own for what the AI does alone.

Only start_branch, put_away and commit change the repository, and only on this PC. push sends it away,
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
    """Send the branch of the owner to where it always goes, never by force. Returns "" or why it did not work."""
    name = current_branch(workspace)
    if not name or name.startswith("ai-loop-"):
        return "อยู่บน branch ของ AI จึงไม่ push"
    if _git(workspace, "rev-parse", "--abbrev-ref", "@{upstream}")[0]:
        return "branch นี้ยังไม่เคย publish"
    try:
        code, output, error = _git(workspace, "push", "--porcelain", timeout=120)
    except ToolError as problem:
        return str(problem)
    return "" if code == 0 else (error or output)[-300:]


def start_branch(workspace):
    """A branch of its own for what the AI does alone; "" when the folder does not use Git."""
    if not find_git() or _git(workspace, "rev-parse", "--is-inside-work-tree")[0]:
        return ""
    code, changed, error = _git(workspace, "status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)ai-log")
    if code:
        raise ToolError("Git: " + error[:300])
    if changed.strip():
        raise ToolError("มีงานที่ยังไม่ได้ commit อยู่ commit ก่อน เพื่อไม่ให้ปนกับงานของ AI")
    now = _git(workspace, "branch", "--show-current")[1].strip()
    if now.startswith("ai-loop-"):
        return now
    name = "ai-loop-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    code, _output, error = _git(workspace, "switch", "-c", name, timeout=60)
    if code:
        raise ToolError("สร้าง branch ไม่ได้: " + error[:300])
    return name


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
