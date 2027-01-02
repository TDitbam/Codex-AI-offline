"""Git for the project. The AI works on the branch of the owner, every good step is a commit that begins with "AI: ".

Before it starts, a tag "before-ai-..." marks the state of that moment; go_back returns to one.
Only to_main, start, go_back, put_away and commit change the repository, and only on this PC. push sends it away,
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

BACKUP = re.compile(r"before-(ai|undo)-(\d{8}-\d{6})(?:-\d+)?$")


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
    """The branch the AI works on, which is the one the owner uses, or "" without Git. A tag marks where it began, see go_back."""
    if not find_git() or _git(workspace, "rev-parse", "--is-inside-work-tree")[0]:
        return ""
    name = current_branch(workspace)
    if not name:
        raise ToolError("Git ไม่ได้อยู่บน branch ไหน เลือก branch ใน GitHub Desktop ก่อน")
    if _git(workspace, "rev-parse", "--verify", "--quiet", "HEAD")[0] == 0:
        _back_up(workspace, "ai")
    return name


def _back_up(workspace, before):
    """A tag on the present commit, unless one is there already. Returns its name."""
    there = _git(workspace, "tag", "--points-at", "HEAD", "--list", "before-ai-*", "before-undo-*")[1].split()
    if there:
        return there[0]
    name = first = "before-%s-%s" % (before, datetime.now().strftime("%Y%m%d-%H%M%S"))
    number = 1
    while _git(workspace, "rev-parse", "--verify", "--quiet", "refs/tags/" + name)[0] == 0:
        number += 1
        name = "%s-%d" % (first, number)
    code, _output, error = _git(workspace, "tag", name)
    if code:
        raise ToolError("สร้างจุดย้อนไม่ได้ จึงยังไม่ทำอะไร: " + error[:300])
    return name


def backups(workspace, most=20):
    """The backups this branch can go back to, newest first: [{"key": tag, "label": for the user, "later": commits since then}]"""
    if not find_git() or _git(workspace, "rev-parse", "--verify", "--quiet", "HEAD")[0]:
        return []
    found = []
    for name in _git(workspace, "tag", "--merged", "HEAD", "--list", "before-ai-*", "before-undo-*")[1].split():
        parts = BACKUP.match(name)
        if parts:
            found.append((parts.group(2), name, parts.group(1)))
    rows = []
    for when, name, kind in sorted(found, reverse=True)[:most]:
        later = int(_git(workspace, "rev-list", "--count", "refs/tags/%s..HEAD" % name)[1].strip() or 0)
        rows.append({"key": name, "later": later, "label": "%s/%s/%s %s:%s  %s" % (when[6:8], when[4:6], when[:4], when[9:11], when[11:13], "ก่อน AI เริ่ม" if kind == "ai" else "ก่อนกดย้อน")})
    return rows


def go_back(workspace, name):
    """Make the files as they were in this backup. That is a new commit: no history is lost, and the present state gets a tag first.
    Returns (number of changed files, tag of the state before)."""
    if name not in [row["key"] for row in backups(workspace)]:
        raise ToolError("ไม่พบจุดย้อนนี้ใน branch ที่ใช้อยู่")
    if not current_branch(workspace):
        raise ToolError("Git ไม่ได้อยู่บน branch ไหน เลือก branch ใน GitHub Desktop ก่อน")
    put_away(workspace)
    here = (".", ":(exclude)ai-log")        # the log tells what happened, also that it was undone
    changed = [path for path in _git(workspace, "diff", "--name-only", "--no-renames", "-z", "refs/tags/" + name, "HEAD", "--", *here)[1].split("\0") if path]
    if not changed:
        raise ToolError("ไฟล์ตอนนี้ตรงกับจุดนี้อยู่แล้ว ไม่มีอะไรให้ย้อน")
    saved = _back_up(workspace, "undo")
    for arguments in (("restore", "--source=refs/tags/" + name, "--staged", "--worktree", "--", *here), ("commit", "-q", "-m", "ย้อนกลับไปที่ %s (ของก่อนย้อนอยู่ที่ %s)" % (name, saved))):
        code, output, error = _git(workspace, *arguments, timeout=120)
        if code:
            _git(workspace, "restore", "--source=HEAD", "--staged", "--worktree", "--", *here, timeout=120)
            raise ToolError("ย้อนไม่สำเร็จ ไฟล์กลับเป็นเหมือนก่อนกด: " + (error or output)[:300])
    return len(changed), saved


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
