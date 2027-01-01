"""Git for the project: reading uncommitted changes, and the branch of the loop.

Only start_branch, set_aside and commit change the repository, and only on this PC.
"""
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .process import NO_WINDOW, clean_env, popen
from .workspace import ToolError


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
    process = popen([program, "-c", "core.fsmonitor=false", "-c", "core.quotepath=false", *arguments], {"GIT_OPTIONAL_LOCKS": "0"},
                    cwd=workspace.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **NO_WINDOW)
    try:
        output, error = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        raise ToolError("Git ใช้เวลานานเกินไป") from None
    return process.returncode, output.decode("utf-8", "replace").replace("\r\n", "\n"), error.decode("utf-8", "replace").strip()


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


def set_aside(workspace):
    """After a power cut: put a half finished job of the AI into the stash. Only on the AI's own branch."""
    if not find_git() or not _git(workspace, "branch", "--show-current")[1].strip().startswith("ai-loop-"):
        return False
    here = ("--", ".", ":(exclude)ai-log")
    if not _git(workspace, "status", "--porcelain", "--untracked-files=no", *here)[1].strip():
        return False
    code, _output, error = _git(workspace, "stash", "push", "-m", "ai-loop: unfinished job", *here, timeout=60)
    if code:
        raise ToolError("เก็บงานที่ค้างไว้ไม่ได้: " + error[:300])
    return True


def ignored(workspace, path):
    """Does the project keep this file out of Git? An error counts as yes."""
    return _git(workspace, "check-ignore", "-q", "--", path)[0] != 1


def commit(workspace, paths, message):
    """Commit only these files. Files that Git ignores are left out."""
    added = [path for path in paths if _git(workspace, "--literal-pathspecs", "add", "--", path)[0] == 0]
    if not added or _git(workspace, "--literal-pathspecs", "diff", "--cached", "--quiet", "--", *added)[0] == 0:
        return
    code, output, error = _git(workspace, "--literal-pathspecs", "commit", "-q", "-m", message, "--", *added, timeout=120)
    if code:
        raise ToolError((error or output)[:300])


def changes(workspace, max_chars):
    """Uncommitted changes of this folder as text: the diff, then the names of new files."""
    code, _output, error = _git(workspace, "rev-parse", "--is-inside-work-tree")
    if code:
        raise ToolError("โฟลเดอร์นี้ไม่ได้ใช้ Git" if "not a git repository" in error else "Git: " + error[:300])
    has_commit = _git(workspace, "rev-parse", "--verify", "-q", "HEAD")[0] == 0
    options = ["--no-ext-diff", "--no-textconv", "--no-color", "--relative"]
    code, diff, error = _git(workspace, "diff", *options, *(["HEAD"] if has_commit else ["--cached"]), "--", ".")
    if code:
        raise ToolError("Git: " + error[:300])
    new = _git(workspace, "ls-files", "--others", "--exclude-standard", "--", ".")[1].split("\n")
    new = [name for name in new if name]
    text = diff.strip()
    if len(text) > max_chars:
        text = text[:max_chars] + "\n... (diff cut; read the files for the rest)"
    if new:
        text += "\n\nNew files, not in the diff; read them:\n" + "\n".join(new[:60])
    return text.strip()
