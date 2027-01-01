import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from codex_offline.core import git, loop
from codex_offline.core.loop import KEPT, NOTHING, RECORD, UNDONE, Broken, Loop, verdict
from codex_offline.core.ollama import CancelToken, Cancelled, OllamaClient
from codex_offline.core.workspace import ToolError, Workspace

from .fake_ollama import FakeOllama, call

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
        self.loop(self.edit("x * 2", "x + x"), {"text": "เร็วขึ้น"}, {"text": "ดี\nKEEP"})
        self.assertEqual(self.results(), [KEPT])
        self.assertIn("x + x", self.app())
        self.assertIn("เก็บไว้ | เร็วขึ้น | app.py", (self.root / RECORD).read_text(encoding="utf-8"))

    def test_bad_changes_are_taken_back_and_remembered(self):
        broken = self.edit("x * 2", "x * 3")
        self.loop({"calls": [call("write_file", path="new.py", content="y")]}, broken, {"text": "แก้"}, {"text": "ไม่รู้"}, {"text": "ไม่มีอะไร"}, self.edit("x * 2", "x+x"), {"text": "สวยขึ้น"}, {"text": "แค่หน้าตา\nUNDO"}, rounds=3, goal="เร็ว")
        self.assertEqual(self.results(), [UNDONE, NOTHING, UNDONE])
        self.assertIn("x * 2", self.app())
        self.assertFalse((self.root / "new.py").exists())
        question = self.fake.requests[-2]["messages"][1]["content"]
        self.assertIn("เทสต์ไม่ผ่าน", question)
        self.assertIn("The user's goal: เร็ว", question)

    def test_no_commands_and_tests_are_protected(self):
        self.loop({"calls": [call("run_command", command="echo x > made.txt")]}, self.edit("== 4", "== 5", "test_app.py"),
                  {"calls": [call("write_file", path="test_app.py", content=CHECK + "import unittest  # skip\n")]},
                  {"calls": [call("write_file", path="AGENTS.md", content="x")]},
                  {"calls": [call("write_file", path="test_app.py", content=CHECK + "assert app.double(3) == 6\n")]},
                  {"text": "เพิ่มเทสต์"}, {"text": "KEEP"})
        self.assertFalse((self.root / "made.txt").exists())
        self.assertFalse((self.root / "AGENTS.md").exists())
        self.assertEqual((self.root / "test_app.py").read_text(), CHECK + "assert app.double(3) == 6\n")
        self.assertNotIn("run_command", [tool["function"]["name"] for tool in self.fake.requests[0]["tools"]])
        self.assertIsNone(self.workspace.guard)

    def test_own_new_test_can_be_repaired(self):
        self.loop(self.edit("== 4\n", "== 4\nassert app.double(3) == 7\n", "test_app.py"), {"text": "เพิ่ม"},
                  self.edit("== 7", "== 6", "test_app.py"), {"text": "เพิ่มเทสต์"}, {"text": "KEEP"})
        self.assertEqual(self.results(), [KEPT])
        self.assertTrue((self.root / "test_app.py").read_text().endswith("double(3) == 6\n"))

    def test_stop_now_takes_the_round_back(self):
        self.events = Stopper(self.cancel)
        with self.assertRaises(Cancelled):
            self.loop(self.edit("x * 2", "x + x"), {"text": "ok"}, rounds=9)
        self.assertIn("x * 2", self.app())

    def test_needs_green_tests(self):
        (self.root / "test_app.py").write_text("assert False\n")
        with self.assertRaisesRegex(Broken, "ตั้งแต่แรก"):
            self.loop()
        self.assertEqual(self.fake.requests, [])

    def test_waits_for_ollama(self):
        waits = []
        from unittest import mock
        with mock.patch.object(Loop, "_wait", lambda _self, seconds, _cancel: waits.append(seconds)):
            self.loop({"error": "busy"}, {"error": "busy"}, {"text": "ไม่มี"}, {"text": "ไม่มี"}, rounds=2)
        self.assertEqual((waits, self.results()), ([10, 20], [NOTHING, NOTHING]))

    def test_verdict(self):
        self.assertEqual(verdict("ดี\n\n**KEEP**"), (True, "ดี"))
        self.assertEqual(verdict("ไม่ดี\nคำตอบ: UNDO"), (False, "ไม่ดี"))
        for text in ("", "I would keep it", "KEEPING", "KEEP\nbut wrong"):
            self.assertFalse(verdict(text)[0])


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
        self.loop(self.edit("x * 2", "x + x"), {"text": "ดีขึ้น"}, {"text": "KEEP"})
        self.assertTrue(self.git("branch", "--show-current").startswith("ai-loop-"))
        self.assertEqual(self.git("show", "main:app.py"), "def double(x):\n    return x * 2")
        self.assertIn("x + x", self.git("show", "HEAD:app.py"))
        self.assertEqual(self.git("log", "-1", "--format=%s"), "AI loop 1: ดีขึ้น")
        self.assertEqual(self.git("rev-list", "--count", "main..HEAD"), "1")
        self.assertEqual(self.git("status", "--porcelain"), "?? private.txt")

    def test_ignored_folders_are_left_alone(self):
        (self.root / "other").mkdir()
        (self.root / "other/base.py").write_text("x = 1\n")
        (self.root / ".gitignore").write_text("/other/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-m", "ignore")
        self.loop(self.edit("x = 1", "x = 2", "other/base.py"), {"text": "ไม่ได้"})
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
