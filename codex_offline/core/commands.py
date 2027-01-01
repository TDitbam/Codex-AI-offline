"""What the user can type in the question: /commands and @files."""
import re
from dataclasses import dataclass

from . import git
from .workspace import ToolError

CUSTOM = ".codex/commands"      # one .md file per command; $ARGUMENTS is what follows the name
MAX_FILES = 3
THAI = "\n\nตอบเป็นภาษาไทย"    # the prompts are English, which small models would copy
MAX_SUGGESTIONS = 8

# name -> (what it does, prompt). "{args}" is what follows the name.
BUILTIN = {
    "help": ("ดูคำสั่งทั้งหมด", ""),
    "plan": ("วางแผนก่อน ยังไม่แก้ไฟล์", "{args}"),
    "review": ("ตรวจการแก้ที่ยังไม่ commit", """Review my uncommitted changes below. Change nothing. Look for real bugs, cases that are not handled, and leaked secrets. Read the files around a change when the diff is not enough. List the findings, most serious first, each with file and line and what goes wrong. If there are none, say so. {args}

{diff}"""),
    "commit": ("ร่างข้อความ commit", """Write a commit message for the uncommitted changes below: one short summary line, then the reasons if they are not obvious. Only show the message in a code block. Do not run git. {args}

{diff}"""),
    "test": ("เขียนเทสต์ให้โค้ด", "Write tests for this, in the style and with the test tools the project already uses. Cover normal use and the cases most likely to break. {args}"),
    "explain": ("อธิบายโค้ด", "Explain how this works, in simple words, starting with the big picture. Look at the real code first. Change nothing. {args}"),
    "fix": ("หาสาเหตุและแก้บั๊ก", "Find the cause of this problem in the code, explain it in one or two sentences, then fix the cause with the smallest change. {args}"),
    "init": ("สำรวจโปรเจกต์แล้วเขียน CODEX.md", "Look at this project (outline, README, settings files) and write CODEX.md: what the project is, where things are, how to run and test it, and the style rules the code follows. At most 40 short lines, only facts you saw. If the file exists, improve it and keep the user's own rules. {args}"),
    "image": ("สร้างรูป", "Make this picture with create_image: {args}"),
    "compact": ("ย่อบทสนทนาให้สั้นลง", ""),
}


@dataclass
class Request:
    prompt: str
    kind: str = "ask"           # ask | help | compact
    plan_only: bool = False
    draw: bool = False


TALK = ("help", "image", "compact")     # the commands that need no project


def custom(workspace):
    """{name: path} of the project's own commands."""
    folder = workspace.root / CUSTOM
    found = {}
    if folder.is_dir():
        for path in sorted(folder.glob("*.md"))[:50]:
            if re.fullmatch(r"[\w-]+", path.stem) and path.stem not in BUILTIN:
                found[path.stem] = "%s/%s" % (CUSTOM, path.name)
    return found


def expand(workspace, text, max_chars=20_000, talk=False):
    """The Request behind what the user typed. ToolError says why it cannot be done."""
    match = re.match(r"/([\w-]+)(?:\s+(.*))?$", text, re.S)
    own = custom(workspace) if match else {}
    if not match or match.group(1) not in BUILTIN and match.group(1) not in own:
        if match and not (workspace.root / text.split()[0].lstrip("/")).exists():
            raise ToolError("ไม่มีคำสั่ง /%s พิมพ์ /help เพื่อดูทั้งหมด" % match.group(1))
        return Request(text + _attached(workspace, text))
    name, arguments = match.group(1), (match.group(2) or "").strip()
    if talk and name not in TALK:
        raise ToolError("/%s ใช้ได้เมื่อเปิดโปรเจกต์" % name)
    if name in ("help", "compact"):
        return Request("", name)
    if name in own:
        body = workspace.load(own[name]).text
        prompt = body.replace("$ARGUMENTS", arguments) if "$ARGUMENTS" in body else (body + "\n\n" + arguments).strip()
        return Request(prompt + _attached(workspace, arguments))
    if name in ("plan", "test", "explain", "fix", "image") and not arguments:
        raise ToolError("พิมพ์ต่อท้ายด้วย เช่น /%s %s" % (name, "@ชื่อไฟล์" if name in ("test", "explain") else "สิ่งที่ต้องการ"))
    diff = ""
    if "{diff}" in BUILTIN[name][1]:
        diff = git.changes(workspace, max_chars)
        if not diff:
            raise ToolError("ไม่มีการแก้ที่ยังไม่ commit")
    # replace, not format: the diff is full of braces
    prompt = BUILTIN[name][1].replace("{args}", arguments).replace("{diff}", diff).strip()
    if name not in ("plan", "commit"):
        prompt += THAI
    return Request(prompt + _attached(workspace, arguments), plan_only=name in ("plan", "review", "explain", "commit"),
                   draw=name == "image")


def _attached(workspace, text):
    parts = []
    for path in dict.fromkeys(re.findall(r"(?<!\S)@([^\s@]+)", text)):
        try:
            if not workspace.resolve(path).is_file():
                continue
            parts.append(workspace.read_file(path))
        except (ToolError, OSError):
            continue    # a name or an e-mail address
        if len(parts) == MAX_FILES:
            break
    return "".join("\n\n<file>\n%s\n</file>" % part for part in parts)


def help_text(workspace, talk=False):
    if talk:
        return "\n".join("/%s  %s" % (name, BUILTIN[name][0]) for name in TALK)
    lines = ["/%s  %s" % (name, title) for name, (title, _prompt) in BUILTIN.items()]
    lines += ["/%s  คำสั่งของโปรเจกต์นี้" % name for name in custom(workspace)]
    return "\n".join(lines + ["", "@ชื่อไฟล์  แนบไฟล์ให้ AI อ่าน (ไม่เกิน %d ไฟล์)" % MAX_FILES,
                              "เพิ่มคำสั่งเองได้ที่ %s/ชื่อ.md" % CUSTOM])


def suggest(workspace, text, talk=False):
    """[{text, label}] to finish the last word; ``text`` is the whole new question."""
    match = re.fullmatch(r"/([\w-]*)", text)
    if match:
        names = [(name, title) for name, (title, _prompt) in BUILTIN.items() if not talk or name in TALK] + [(name, "คำสั่งของโปรเจกต์นี้") for name in custom(workspace)]
        return [{"text": "/%s " % name, "label": "/%s   %s" % (name, title)} for name, title in names
                if name.startswith(match.group(1).lower())]
    match = re.search(r"(?:^|\s)@([^\s@]*)$", text)
    if not match:
        return []
    typed = match.group(1).lower()
    files = [path for path in workspace.file_names() if typed in path.lower() and " " not in path]
    files.sort(key=lambda path: (not path.rsplit("/", 1)[-1].lower().startswith(typed), len(path)))
    start = text[:len(text) - len(match.group(1))]
    return [{"text": start + path + " ", "label": "@" + path} for path in files[:MAX_SUGGESTIONS]]
