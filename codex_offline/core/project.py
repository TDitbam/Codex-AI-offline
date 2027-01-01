"""What a project tells the AI: its rules file, and a guess of its test command."""
import json

from .workspace import ToolError

RULES_FILES = ("CODEX.md", "AGENTS.md", "CLAUDE.md")  # the first one found is used
TEMPLATE = """# กติกาของโปรเจกต์นี้

AI อ่านไฟล์นี้ทุกครั้งก่อนทำงาน เขียนสั้น ๆ เป็นข้อ ลบข้อที่ไม่ใช้ได้

- ตอบเป็นภาษาไทย สั้น ใช้คำง่าย
- แก้ให้น้อยที่สุด และทำตามรูปแบบโค้ดเดิม
- ห้าม push หรือออก Release เอง ให้ถามก่อนทุกครั้ง
"""


def rules_file(workspace):
    for name in RULES_FILES:
        if (workspace.root / name).is_file():
            return name
    return ""


def read_rules(workspace, max_bytes):
    """(name, text, was it cut); empty when there are no rules or they cannot be read."""
    name = rules_file(workspace)
    try:
        text = workspace.load(name).text.strip() if name else ""
    except (ToolError, OSError):
        text = ""
    raw = text.encode("utf-8")
    return name if text else "", raw[:max_bytes].decode("utf-8", "ignore"), len(raw) > max_bytes


def create_rules(workspace):
    """The rules file, made from the template if there is none."""
    name = rules_file(workspace)
    if not name:
        name = RULES_FILES[0]
        with open(workspace.resolve(name, writing=True), "x", encoding="utf-8", newline="\n") as file:
            file.write(TEMPLATE)
    return name


def hook_command(command, path=""):
    """The user's command with {file} filled in, quoted so that no file name can become a command."""
    return command.replace("{file}", "'" + path.replace("'", "''") + "'")


def suggest_test(workspace):
    """Only a suggestion for the settings; nothing runs until the user turned it on."""
    root = workspace.root
    try:
        if (root / "run_tests.ps1").is_file():
            return "powershell -NoProfile -ExecutionPolicy Bypass -File run_tests.ps1"
        if (root / "package.json").is_file():
            if "test" in json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts", {}):
                return "npm test"
        if (root / "Cargo.toml").is_file():
            return "cargo test"
        if (root / "go.mod").is_file():
            return "go test ./..."
        if any((root / "tests").glob("test_*.py")):
            return "python -m unittest discover -s tests -t ." if (root / "tests" / "__init__.py").is_file() \
                else "python -m unittest discover -s tests"
        if any(root.glob("test_*.py")):
            return "python -m unittest"
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return ""
