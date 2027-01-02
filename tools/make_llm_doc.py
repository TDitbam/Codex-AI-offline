"""Refresh the version and the appendices of docs/LLM-DEEP-TH.md from the code. Run before a release."""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from codex_offline import __version__  # noqa: E402
from codex_offline.core import chat, shells, tools as lent, web  # noqa: E402
from codex_offline.core.store import DEFAULTS  # noqa: E402
from codex_offline.core.voice import PHRASES, SYSTEMS  # noqa: E402

DOC = ROOT / "docs/LLM-DEEP-TH.md"
MARK = "<!-- ภาคผนวกข้างล่างสร้างโดย tools/make_llm_doc.py อย่าแก้ด้วยมือ -->"


def table(head, rows):
    cell = lambda value: str(value).replace("|", "\\|").replace("\n", " ")
    return "\n".join(["| %s |" % " | ".join(head), "|" + "---|" * len(head)] + ["| %s |" % " | ".join(map(cell, row)) for row in rows])


def modules():
    for path in sorted((ROOT / "codex_offline").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and not node.name.startswith("_")]
        about = (ast.get_docstring(tree) or "").split("\n\n")[0]
        if names or about:
            yield "`%s`" % path.relative_to(ROOT).as_posix(), about, ", ".join(names)


def build(text):
    text = re.sub(r"\A# Codex AI Offline [\d.]+", "# Codex AI Offline " + __version__, text)
    head, mark, _old = text.partition(MARK)
    if not mark:
        raise SystemExit("marker not found in %s" % DOC)
    tools = [tool["function"] for tool in (web.SEARCH_TOOL, web.PAGE_TOOL, chat.IMAGE_TOOL, lent.DELETE_TOOL, lent.STOP_TOOL, lent.STATUS_TOOL, shells.RUN_TOOL)]
    where = {"create_image": "แชทปกติ", "delete_files": "เขียนโค้ด", "stop_program": "เขียนโค้ด", "system_status": "เขียนโค้ด", "run_command": "เขียนโค้ด"}
    parts = [
        ("ก. เครื่องมือที่โปรแกรมให้ AI", table(("ชื่อ", "โหมด", "พารามิเตอร์", "คำอธิบายที่โมเดลเห็น"), [
            ("`%s`" % tool["name"], where.get(tool["name"], "ทุกโหมด เมื่อเปิดค้นเว็บ"), ", ".join(tool["parameters"]["properties"]), tool["description"]) for tool in tools])),
        ("ข. ค่าเริ่มต้นใน settings.json", table(("คีย์", "ค่า"), [("`%s`" % key, "`%s`" % json.dumps(value)) for key, value in DEFAULTS.items()])),
        ("ค. ประโยคของ System TTS", table(("ระบบ", "คีย์", "ประโยค"), [
            (SYSTEMS[key.split("_")[0]], "`%s`" % key, phrase) for key, phrase in PHRASES.items()])),
        ("ง. ไฟล์โค้ด", table(("ไฟล์", "คำอธิบายในโค้ด", "คลาสและฟังก์ชัน"), modules())),
    ]
    return head + mark + "\n\n" + "\n\n".join("## ภาคผนวก %s\n\n%s" % part for part in parts) + "\n"


if __name__ == "__main__":
    DOC.write_text(build(DOC.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    print("Updated", DOC.relative_to(ROOT))
