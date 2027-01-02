"""What a project tells the AI: its rules file, and a guess of how it is started."""
import json

RULES_FILES = ("CODEX.md", "AGENTS.md", "CLAUDE.md")  # the first one found is used
TEMPLATE = """# กติกาของโปรเจกต์นี้

AI อ่านไฟล์นี้ทุกครั้งก่อนทำงาน เขียนสั้น ๆ เป็นข้อ ลบข้อที่ไม่ใช้ได้

- ตอบเป็นภาษาไทย สั้น ใช้คำง่าย
- แก้ให้น้อยที่สุด และทำตามรูปแบบโค้ดเดิม
- ห้าม push หรือออก Release เอง ให้ถามก่อนทุกครั้ง
"""

# For the AI, when the project is this very app.
ITSELF = """This project is Codex AI Offline, the same program that you work in right now. One copy is open already, so a second one ends at once without a window: that is NOT an error, and nothing has to be repaired because of it.
Never start main.py without --self-test. To see whether the program works run: {command}
"""


def python_of(root):
    """The Python that has the libraries of the project: its own environment, if there is one."""
    for name in (".venv", "venv"):
        if (root / name / "Scripts/python.exe").is_file():
            return '& "%s\\Scripts\\python.exe"' % name
    return "python"


def is_itself(root):
    """Is this the source of the app that is running?"""
    return (root / "main.py").is_file() and (root / "codex_offline/__init__.py").is_file()


def about_itself(root):
    """What the AI has to know then, or ""."""
    return ITSELF.format(command=_check_itself(root)) if is_itself(root) else ""


def _check_itself(root):
    python = python_of(root)
    if python == "python" and (root / "TDitbam-Streamer-Suite/.venv/Scripts/python.exe").is_file():
        python = '& "TDitbam-Streamer-Suite\\.venv\\Scripts\\python.exe"'
    return python + " main.py --self-test"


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


def suggest_start(workspace):
    """The command that starts the program, or ""."""
    root = workspace.root
    if is_itself(root):
        return _check_itself(root)
    try:
        if (root / "package.json").is_file() and "start" in json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts", {}):
            return "npm start"
        names = [path.name for path in sorted(root.glob("*.py")) if not path.name.startswith("test_") and path.name not in ("setup.py", "conftest.py")]
        for wanted in ("main.py", "app.py", root.name + ".py"):
            if wanted in names:
                return python_of(root) + ' "%s"' % wanted
        started = [name for name in names if "__main__" in (root / name).read_text(encoding="utf-8", errors="replace")]
        if len(started or names) == 1:
            return python_of(root) + ' "%s"' % (started or names)[0]
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return ""
