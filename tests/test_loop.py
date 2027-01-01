import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import git, loop
from codex_offline.core.loop import KEPT, NOTHING, RECORD, UNDONE, Broken, Loop, verdict
from codex_offline.core.ollama import CancelToken, Cancelled, OllamaClient
from codex_offline.core.workspace import ToolError, Workspace

from .fake_ollama import FakeOllama, call

PLAN = {"text": "TASK: app.py double - ตอนนี้ช้า - ทำให้เร็ว"}
NONE = {"text": "NO TASKS"}
TWO = {"text": "TASK: app.py - first thing to do\nTASK: other.py - completely different"}
CHECK = "import app\nassert app.double(2) == 4\n"


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "app.py").write_bytes(b"def double(x):\n    return x * 2\n")
        (self.root / "test_app.py").write_bytes(CHECK.encode())
        self.fake = FakeOllama()
        self.addCleanup(self.fake.close)
        self.workspace, self.events, self.cancel = Workspace(self.root), [], CancelToken()

    def loop(self, *replies, rounds=1, **more):
        """Turned off while round ``rounds`` runs."""
        self.fake.replies = list(replies)
        more.setdefault("think", None)

        def emit(kind, value):
            self.events.append((kind, value))
            if kind == "round" and value["number"] == rounds:
                self.now.finish()
        command = '& "%s" -B test_app.py' % sys.executable
        self.now = Loop(OllamaClient(self.fake.url), self.workspace, emit, "m", 8192, command, **more)
        self.now.run(self.cancel)

    def results(self):
        return [value["result"] for kind, value in self.events if kind == "round_end"]

    def app(self):
        return (self.root / "app.py").read_text()

    def edit(self, old, new, path="app.py"):
        return {"calls": [call("edit_file", path=path, old_text=old, new_text=new)]}


class Rounds(Base):
    def test_good_change_stays_and_round_completes_after_off(self):
        self.loop(PLAN, self.edit("x * 2", "x + x"), {"text": "เร็วขึ้น"}, {"text": "ดี\nKEEP"})
        self.assertEqual(self.results(), [KEPT])
        self.assertIn("x + x", self.app())
        self.assertIn("ทำให้เร็ว → เร็วขึ้น | app.py", (self.root / RECORD).read_text(encoding="utf-8"))

    def test_bad_changes_are_taken_back_and_remembered(self):
        broken = self.edit("x * 2", "x * 3")
        plan = {"text": "1. **TASK:** app.py - หนึ่ง เพิ่มไฟล์ใหม่\n2. TASK: app.py - สอง ตรวจค่าว่าง\nTASK: app.py - สาม จัดหน้าตาโค้ด"}
        self.loop(plan, {"calls": [call("write_file", path="new.py", content="y = 1")]}, broken, {"text": "แก้"}, {"text": "ไม่รู้"}, {"text": "ไม่จริง"},
                  self.edit("x * 2", "x+x"), {"text": "สวยขึ้น"}, {"text": "แค่หน้าตา\nUNDO"}, rounds=3, goal="เก่ง")
        self.assertEqual(self.results(), [UNDONE, NOTHING, UNDONE])
        self.assertIn("x * 2", self.app())
        self.assertFalse((self.root / "new.py").exists())
        self.assertIn("The user's goal: เก่ง", self.fake.requests[0]["messages"][1]["content"])
        # The next plan knows what was tried, and the same idea is not done again.
        self.events.clear()
        with mock.patch.object(Loop, "_wait", lambda this, _seconds, _cancel: this.finish()):
            self.loop({"text": "TASK: app.py - สาม จัดหน้าตาโค้ด"})
        self.assertEqual(self.results(), [])
        self.assertIn("เทสต์ไม่ผ่าน", self.fake.requests[-1]["messages"][1]["content"])

    def test_two_models_talk(self):
        self.loop(PLAN, {"text": "ไม่ช้า แต่ลืมกรณีข้อความ"}, {"text": "TASK: app.py double - ข้อความ - รองรับข้อความ"},
                  self.edit("x * 2", "x + x"), {"text": "ทำแล้ว"}, {"text": "ต้องมีคำอธิบายฟังก์ชัน\nFIX"},
                  self.edit("    return", '    """Twice."""\n    return'), {"text": "เพิ่มแล้ว"}, {"text": "ครบ\nKEEP"}, partner="big")
        self.assertEqual(self.results(), [KEPT])
        self.assertIn("Twice", self.app())
        self.assertEqual([r["model"] for r in self.fake.requests if "messages" in r], ["big", "m", "big", "m", "m", "big", "m", "m", "big"])
        self.assertEqual([r["model"] for r in self.fake.requests if r.get("keep_alive") == 0], ["big", "m", "big", "m", "big", "m"])
        asked = [r["messages"][-1]["content"] for r in self.fake.requests if "messages" in r]
        self.assertIn("ลืมกรณีข้อความ", asked[2])
        self.assertIn("รองรับข้อความ", asked[3])
        self.assertIn("ต้องมีคำอธิบาย", asked[6])
        self.assertEqual([value for kind, value in self.events if kind == "speaker"], ["big", "m", "big", "m", "big", "m", "big"])

    def test_endless_corrections_end(self):
        again = [{"text": "ยัง\nFIX"}, self.edit("# a", "# a\n# a"), {"text": "แก้แล้ว"}]
        self.loop(PLAN, self.edit("x * 2", "x * 2  # a"), {"text": "ทำแล้ว"}, *again, {"text": "ยัง\nFIX"}, self.edit("\n# a", "\n# b"), {"text": "แก้"}, {"text": "ยัง\nFIX"})
        self.assertEqual(self.results(), [UNDONE])
        self.assertNotIn("# a", self.app())

    def test_no_commands_and_tests_are_protected(self):
        self.loop(PLAN, {"calls": [call("run_command", command="echo x > made.txt")]}, self.edit("== 4", "== 5", "test_app.py"),
                  {"calls": [call("write_file", path="test_app.py", content=CHECK + "import unittest  # skip\n")]},
                  {"calls": [call("write_file", path="AGENTS.md", content="x")]},
                  {"calls": [call("write_file", path="test_app.py", content=CHECK + "assert app.double(3) == 6\n")]},
                  {"text": "เพิ่มเทสต์"}, {"text": "KEEP"})
        self.assertFalse((self.root / "made.txt").exists())
        self.assertFalse((self.root / "AGENTS.md").exists())
        self.assertEqual((self.root / "test_app.py").read_text(), CHECK + "assert app.double(3) == 6\n")
        self.assertNotIn("run_command", [tool["function"]["name"] for tool in self.fake.requests[1]["tools"]])
        self.assertNotIn("edit_file", [tool["function"]["name"] for tool in self.fake.requests[0]["tools"]])
        self.assertIsNone(self.workspace.guard)

    def test_own_new_test_can_be_repaired(self):
        self.loop(PLAN, self.edit("== 4\n", "== 4\nassert app.double(3) == 7\n", "test_app.py"), {"text": "เพิ่ม"},
                  self.edit("== 7", "== 6", "test_app.py"), {"text": "เพิ่มเทสต์"}, {"text": "KEEP"})
        self.assertEqual(self.results(), [KEPT])
        self.assertTrue((self.root / "test_app.py").read_text().endswith("double(3) == 6\n"))

    def test_stop_now_takes_the_round_back(self):
        self.events = Stopper(self.cancel)
        with self.assertRaises(Cancelled):
            self.loop(PLAN, self.edit("x * 2", "x + x"), {"text": "ok"}, rounds=9)
        self.assertIn("x * 2", self.app())

    def test_needs_green_tests(self):
        (self.root / "test_app.py").write_text("assert False\n")
        with self.assertRaisesRegex(Broken, "ตั้งแต่แรก"):
            self.loop()
        self.assertEqual(self.fake.requests, [])

    def test_waits_for_ollama(self):
        waits = []
        with mock.patch.object(Loop, "_wait", lambda _self, seconds, _cancel: waits.append(seconds)):
            self.loop({"error": "busy"}, {"error": "busy"}, TWO, {"error": "busy"}, {"text": "ไม่มี"}, {"text": "ไม่มี"}, rounds=2)
        self.assertEqual((waits, self.results(), self.now.number), ([10, 20, 10], [NOTHING, NOTHING], 2))

    def test_off_while_planning_ends_at_once(self):
        threading.Timer(1.5, lambda: self.now.finish()).start()
        start = time.monotonic()
        self.loop({"text": "กำลังคิด", "hang": True}, rounds=9)
        self.assertLess(time.monotonic() - start, 6)
        self.assertEqual(self.results(), [])

    def test_nothing_to_do(self):
        waits = []

        def wait(this, seconds, _cancel):
            waits.append(seconds)
            if len(waits) == 8:
                this.finish()
        with mock.patch.object(Loop, "_wait", wait):
            self.loop({"text": "โค้ดดีแล้ว"}, *[NONE] * 8)
        self.assertEqual(waits, [2] * 6 + [300, 300])
        self.assertIn("a real bug", self.fake.requests[0]["messages"][1]["content"])
        self.assertIn("no test covers", self.fake.requests[2]["messages"][1]["content"])

    def test_verdict(self):
        self.assertEqual(verdict("ดี\n\n**KEEP**"), ("KEEP", "ดี"))
        self.assertEqual(verdict("ไม่ดี\nคำตอบ: UNDO"), ("UNDO", "ไม่ดี"))
        for text in ("", "I would keep it", "KEEPING", "KEEP\nbut wrong"):
            self.assertEqual(verdict(text)[0], "UNDO")


class Stopper(list):
    """Presses Stop as soon as a file was changed."""

    def __init__(self, cancel):
        super().__init__()
        self.cancel = cancel

    def append(self, event):
        super().append(event)
        if event[0] == "changed":
            self.cancel.set()


@unittest.skipUnless(git.find_git(), "Git")
class Branch(Base):
    def git(self, *arguments):
        return subprocess.run([git.find_git(), "-c", "user.name=T", "-c", "user.email=t@example.com", *arguments], cwd=self.root, check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout.strip()

    def setUp(self):
        super().setUp()
        self.git("init", "-b", "main")
        self.git("config", "user.name", "T")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "commit.gpgsign", "false")
        self.git("add", ".")
        self.git("commit", "-m", "start")

    def test_own_branch(self):
        (self.root / "private.txt").write_text("not for Git")
        self.loop(PLAN, self.edit("x * 2", "x + x"), {"text": "ดีขึ้น"}, {"text": "KEEP"})
        self.assertTrue(self.git("branch", "--show-current").startswith("ai-loop-"))
        self.assertEqual(self.git("show", "main:app.py"), "def double(x):\n    return x * 2")
        self.assertIn("x + x", self.git("show", "HEAD:app.py"))
        self.assertEqual(self.git("log", "-1", "--format=%s"), "AI loop 1: app.py double - ตอนนี้ช้า - ทำให้เร็ว")
        self.assertEqual(self.git("rev-list", "--count", "main..HEAD"), "1")
        self.assertEqual(self.git("status", "--porcelain"), "?? private.txt")

    def test_ignored_folders_are_left_alone(self):
        (self.root / "other").mkdir()
        (self.root / "other/base.py").write_text("x = 1\n")
        (self.root / ".gitignore").write_text("/other/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-m", "ignore")
        self.loop(PLAN, self.edit("x = 1", "x = 2", "other/base.py"), {"text": "ไม่ได้"})
        self.assertEqual((self.results(), (self.root / "other/base.py").read_text()), ([NOTHING], "x = 1\n"))

    def test_unsaved_work_is_not_mixed_in(self):
        (self.root / "app.py").write_text("def double(x):\n    return 2 * x\n")
        with self.assertRaisesRegex(Broken, "commit"):
            self.loop()
        self.assertEqual(self.git("branch", "--show-current"), "main")


class Guard(Base):
    def test_paths(self):
        self.workspace.guard = loop.guard(self.workspace, "powershell -File tools\\run_tests.ps1")
        (self.root / "tools").mkdir()
        (self.root / "tools/run_tests.ps1").write_text("a\n")
        for path in ("tools/run_tests.ps1", "ai-log/x.md", ".github/workflows/a.yml"):
            with self.assertRaises(ToolError, msg=path):
                self.workspace.prepare_write(path, "b\n")
        self.workspace.prepare_write("latest.py", "b\n")
        self.workspace.prepare_write("tests/test_new.py", "b\n")


if __name__ == "__main__":
    unittest.main()
