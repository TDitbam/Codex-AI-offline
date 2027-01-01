"""Reading the project's uncommitted changes. Nothing here changes the repository."""
import os
import shutil
import subprocess
from pathlib import Path

from .process import NO_WINDOW, popen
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


def _git(workspace, *arguments):
    program = find_git()
    if not program:
        raise ToolError("ไม่พบ Git ในเครื่อง ติดตั้ง Git หรือ GitHub Desktop ก่อน")
    process = popen([program, "-c", "core.fsmonitor=false", "-c", "core.quotepath=false", *arguments], {"GIT_OPTIONAL_LOCKS": "0"},
                    cwd=workspace.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **NO_WINDOW)
    try:
        output, error = process.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        raise ToolError("Git ใช้เวลานานเกินไป") from None
    return process.returncode, output.decode("utf-8", "replace").replace("\r\n", "\n"), error.decode("utf-8", "replace").strip()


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
