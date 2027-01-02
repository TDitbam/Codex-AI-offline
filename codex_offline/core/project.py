"""What a project tells the AI: its rules file, and a guess of how it is tested and started."""
import json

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


def create_rules(workspace):
    """The rules file, made from the template if there is none."""
    name = rules_file(workspace)
    if not name:
        name = RULES_FILES[0]
        with open(workspace.resolve(name, writing=True), "x", encoding="utf-8", newline="\n") as file:
            file.write(TEMPLATE)
    return name


def suggest_test(workspace):
    """The command, or ""."""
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


def suggest_start(workspace):
    """The command that starts the program, or ""."""
    root = workspace.root
    try:
        if (root / "package.json").is_file() and "start" in json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts", {}):
            return "npm start"
        names = [path.name for path in sorted(root.glob("*.py")) if not path.name.startswith("test_") and path.name not in ("setup.py", "conftest.py")]
        for wanted in ("main.py", "app.py", root.name + ".py"):
            if wanted in names:
                return 'python "%s"' % wanted
        started = [name for name in names if "__main__" in (root / name).read_text(encoding="utf-8", errors="replace")]
        if len(started or names) == 1:
            return 'python "%s"' % (started or names)[0]
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return ""
