"""The project's work log and memory: Markdown files that people, Git and the AI can read.

ai-log/2027-01-02.md   one record per task, written by the app, not by the model
ai-log/MEMORY.md       short facts that stay true; the AI adds to it, the user edits it

These files are made to be published, so everything that goes in is cleaned of
secrets and personal details first. That catches the usual forms, not every one.
"""
import re
from datetime import datetime
from pathlib import Path

from .workspace import ToolError

FOLDER = "ai-log"
MEMORY = FOLDER + "/MEMORY.md"
MEMORY_HEAD = "# ความจำของโปรเจกต์\n\nAI อ่านไฟล์นี้ทุกครั้งที่เริ่มแชทใหม่ แก้หรือลบเองได้ ห้ามใส่รหัสผ่าน\n\n"
MAX_ASKED, MAX_ANSWER, MAX_COMMANDS, MAX_NOTE = 2000, 3000, 12, 300
HIDDEN = "[ปิดไว้]"

_SECRETS = [(re.compile(pattern, flags), new) for pattern, flags, new in (
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S, HIDDEN),
    (r"\b(?:gh[pousr]_|github_pat_|glpat-|sk-|sk_live_|sk_test_|xox[abprs]-|hf_|npm_|pypi-)[\w-]{10,}", 0, HIDDEN),
    (r"\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{30,}", 0, HIDDEN),
    (r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*", 0, HIDDEN),
    (r"\b(Bearer|Basic)\s+[\w.+/=-]{12,}", re.I, r"\1 " + HIDDEN),
    (r"(://[^\s/:@]+:)[^\s/@]+@", 0, r"\1" + HIDDEN + "@"),
    # password = "x", API_KEY: x, --token x, รหัสผ่านคือ x
    (r"((?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)[\"']?\s*(?:[:=]|\bis\b)\s*)"
     r"(\"[^\"\n]+\"|'[^'\n]+'|[^\s,;\"']+)", re.I, r"\1" + HIDDEN),
    (r"(--?(?:password|passwd|secret|token|api-?key)\s+)(\S+)", re.I, r"\1" + HIDDEN),
    (r"((?:รหัสผ่าน|รหัส|พาสเวิร์ด|พิน|PIN)\s*(?:คือ|:|=)\s*)(\S+)", 0, r"\1" + HIDDEN),
    (r"\b[\w.+-]+@[\w-]+\.[\w.-]*\w", 0, "[อีเมล]"),
    (r"(?i)\b([a-z]:[\\/]+users[\\/]+)[^\\/\s\"'`:*?<>|]+", 0, r"\1[ผู้ใช้]"),
    (r"(/(?:home|Users)/)[^/\s\"'`:]+", 0, r"\1[ผู้ใช้]"),
    (r"\b(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2})\b", 0, "[IP ในบ้าน]"),
)]


def clean(text, root=None):
    """``text`` without secrets, e-mail addresses, user names in paths and home IP addresses."""
    if root:
        for form in (str(root), str(root).replace("\\", "/"), str(root).replace("\\", "\\\\")):
            text = re.sub(re.escape(form), lambda _match: ".", text, flags=re.I)
    for pattern, new in _SECRETS:
        text = pattern.sub(new, text)
    return text


def _short(text, limit):
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " ... (ตัดให้สั้น)"


def _block(text):
    """Text inside a list item: indented, so its own headings never look like a new record."""
    lines = text.split("\n")
    return " " + lines[0] if len(lines) == 1 else "\n" + "\n".join("  " + line if line.strip() else "" for line in lines)


def _code(text):
    return "`%s`" % " ".join(text.replace("`", "'").split())[:200]


def record(rows, status, model, now):
    """Markdown for the newest task in the chat ``rows``, or "" if there is none."""
    start = max((i for i, row in enumerate(rows) if row["role"] == "user"), default=None)
    if start is None:
        return ""
    asked, files, commands, tests, answer = rows[start]["text"], [], [], "", ""
    for row in rows[start + 1:]:
        if row["role"] == "assistant" and row["text"].strip():
            answer = row["text"]
        elif row["role"] == "tool":
            what, _gap, target = row["text"].partition("  ")
            if what in ("แก้ไฟล์", "สร้างไฟล์", "ย้อนการแก้") and row["ok"]:
                entry = "%s %s" % (what, _code(target))
                if entry not in files:
                    files.append(entry)
            elif what == "run_command" and target:
                code = re.match(r"exit code (-?\d+)", row["detail"])
                commands.append("%s (%s)" % (_code(target), "exit %s" % code.group(1) if code else "ไม่ได้รัน"))
            elif what.startswith("เทสต์"):
                tests = "%s %s" % ({"เทสต์ผ่าน": "ผ่าน", "เทสต์ไม่ผ่าน": "ไม่ผ่าน"}.get(what, "ไม่ได้รัน"), _code(target))
    if len(commands) > MAX_COMMANDS:
        commands = commands[:MAX_COMMANDS] + ["และอีก %d คำสั่ง" % (len(commands) - MAX_COMMANDS)]
    title = " ".join(asked.split())
    lines = ["## %s | %s" % (now.strftime("%H:%M"), title[:80] + ("..." if len(title) > 80 else "")), "",
             "- ขอ:" + _block(_short(asked, MAX_ASKED))]
    lines += ["- ทำ: " + ", ".join(files)] if files else []
    lines += ["- คำสั่ง: " + ", ".join(commands)] if commands else []
    lines += ["- เทสต์: " + tests] if tests else []
    lines += ["- สรุปของ AI:" + _block(_short(answer, MAX_ANSWER))] if answer else []
    lines += ["- สถานะ: " + (" ".join(status.split()) or "เสร็จ"), "- โมเดล: " + model]
    return "\n".join(lines) + "\n"


def today(now=None):
    return "%s/%s.md" % (FOLDER, (now or datetime.now()).strftime("%Y-%m-%d"))


def append(workspace, rows, status, model, now=None):
    """Add the newest task to today's file; returns its path, or "" if there was nothing to add."""
    now = now or datetime.now()
    text = clean(record(rows, status, model, now), workspace.root)
    if not text:
        return ""
    path = today(now)
    full = workspace.resolve(path, writing=True)
    if full.exists():
        old = workspace.load(path)
        full.write_bytes(old.encode(old.text.rstrip("\n") + "\n\n" + text))
    else:
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text("# บันทึกงาน AI %s\n\n%s" % (now.strftime("%Y-%m-%d"), text), encoding="utf-8", newline="\n")
    return path


def _days(workspace):
    folder = workspace.root / FOLDER
    return sorted(folder.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].md"), reverse=True) if folder.is_dir() else []


def newest(workspace):
    """The newest log file, or ""."""
    return next((FOLDER + "/" + path.name for path in _days(workspace)), "")


def _text(workspace, path):
    try:
        return workspace.load(path).text
    except (ToolError, OSError):
        return ""


def _size(text):
    return len(text.encode("utf-8"))


def recall(workspace, max_bytes):
    """What a new chat should know: the memory, then the newest whole records that fit."""
    memory = _text(workspace, MEMORY)
    memory = "\n".join(line for line in memory.splitlines() if line.startswith(("-", "*", "  ")))
    memory = memory.encode("utf-8")[-max_bytes // 2:].decode("utf-8", "ignore").strip()
    left, records = max_bytes - _size(memory), []
    for path in _days(workspace)[:14]:
        parts = re.split(r"(?m)^(?=## \d\d:\d\d \| )", _text(workspace, FOLDER + "/" + path.name))[1:]
        for part in reversed(parts):
            part = "%s %s" % (path.stem, part[3:].strip())
            left -= _size(part) + 2
            if left < 0:
                break
            records.append(part)
        if left < 0:
            break
    return {"memory": memory, "log": "\n\n".join(reversed(records))}


def note(workspace, text, now=None):
    """A prepared change that adds one fact to the memory."""
    text = clean(" ".join(text.split())[:MAX_NOTE], workspace.root)
    if not text:
        raise ToolError("text is empty")
    try:
        old = workspace.load(MEMORY).text
    except ToolError:
        old = MEMORY_HEAD
    if text.lower() in old.lower():
        raise ToolError("This is already in the memory.")
    line = "- %s: %s\n" % ((now or datetime.now()).strftime("%Y-%m-%d"), text)
    return workspace.prepare_write(MEMORY, old.rstrip("\n") + ("\n" if old.rstrip("\n").rsplit("\n", 1)[-1].startswith("-") else "\n\n") + line)


def create_memory(workspace):
    full = workspace.resolve(MEMORY, writing=True)
    if not full.exists():
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(MEMORY_HEAD, encoding="utf-8", newline="\n")
    return MEMORY
