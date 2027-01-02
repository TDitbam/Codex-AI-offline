"""What can go wrong during a night. A file of its own, so that both run at the same time."""
import subprocess
import tempfile
import unittest
from unittest import mock

from codex_offline.core import git, night, opencode
from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.workspace import ToolError, Workspace

from .test_night import APP, START, TWO
from .test_night import Base as NightBase


class Trouble(NightBase):
    def test_crash_is_taken_back_and_tried_again(self):
        def crash():
            (self.root / "app.py").write_bytes(b"half")
            return "ses", "", "opencode มีปัญหา: exit code 1"
        self.go(crash, self.write("new.py", "y = 1\n"), jobs=["ก"])
        self.assertEqual((self.states(), self.app()), ([night.DONE], APP))
        self.go(crash, crash, self.write("new2.py", "y = 1\n"), jobs=["พัง", "ดี"])
        self.assertEqual(self.states(), [night.FAILED, night.DONE])

    def test_without_ollama_it_waits_and_the_step_is_not_blamed(self):
        def down():
            (self.root / "app.py").write_bytes(b"half")
            raise opencode.Unready("Ollama ปิดไปกลางงาน")
        self.go(down, down, self.write("new.py", "y = 1\n"), jobs=["ก"])
        self.assertEqual((self.states(), self.plan.steps[0]["tries"], self.app()), ([night.DONE], 1, APP))
        self.assertEqual(self.waited, [10, 20])

    def test_stop(self):
        def stop():
            (self.root / "app.py").write_bytes(b"half")
            self.cancel.set()
            raise Cancelled()
        with self.assertRaises(Cancelled):
            self.go(stop, jobs=["ก"])
        self.assertEqual((self.states(), self.app()), ([night.WAITING], APP))
        self.assertFalse(night.Plan(self.home, self.root).interrupted)

    def test_finish_after_this_step(self):
        def last():
            self.night.finish()
            (self.root / "new.py").write_text("y = 1\n")
        self.go(last, jobs=["ก", "ข"])
        self.assertEqual(self.states(), [night.DONE, night.WAITING])

    def test_power_cut_without_git(self):
        self.go(self.write("app.py", TWO), jobs=["ก"])
        # The PC goes off in the middle of the next step, then the owner writes something.
        self.plan.add("ข")
        self.plan.working(True)
        (self.root / "app.py").write_bytes(b"half")
        (self.root / "junk.py").write_bytes(b"junk")
        (self.root / "test_app.py").unlink()
        self.plan = night.Plan(self.home, self.root)
        self.assertTrue(self.plan.interrupted)
        self.go(self.write("more.py", "y = 2\n"))
        self.assertEqual((self.states(), self.app()), ([night.DONE] * 2, TWO))
        self.assertTrue((self.root / "test_app.py").exists())
        self.assertFalse((self.root / "junk.py").exists())
        aside = next((self.home / "copies").glob("*/*"))
        self.assertEqual(((aside / "app.py").read_bytes(), (aside / "junk.py").read_bytes()), (b"half", b"junk"))     # nothing is lost
        self.assertIn(str(aside), self.notices())


class Copies(NightBase):
    def test_other_branch_and_damaged_copy(self):
        workspace = Workspace(self.root)
        self.assertEqual(self.copy.restore(workspace), ([], ""))
        self.copy.save(workspace, "ai-loop-1")
        (self.root / "app.py").write_bytes(b"new")
        with self.assertRaises(ToolError):
            self.copy.restore(workspace, "main")
        self.copy.path.write_bytes(b"no zip")
        with self.assertRaises(ToolError):
            self.copy.restore(workspace, "ai-loop-1")
        self.assertEqual(self.app(), "new")


@unittest.skipUnless(git.find_git(), "Git is not installed")
class WithGit(NightBase):
    def git(self, *arguments):
        return subprocess.run([git.find_git(), *arguments], cwd=self.root, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()

    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "T")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "core.autocrlf", "false")
        (self.root / ".gitignore").write_text("__pycache__/\n")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "start")

    def test_steps_are_commits_of_their_own(self):
        self.go(self.write("app.py", TWO), jobs=["เพิ่ม two"])
        self.assertTrue(self.git("branch", "--show-current").startswith("ai-loop-"))
        self.assertEqual(self.git("log", "--oneline", "main").count("\n"), 0)
        self.assertEqual(self.git("show", "HEAD:app.py"), TWO.strip())
        self.plan.add("ข")
        self.plan.working(True)
        (self.root / "app.py").write_bytes(b"half")
        self.go(self.write("more.py", "y = 2\n"))
        self.assertEqual((self.app(), self.git("status", "--porcelain")), (TWO, ""))

    def test_work_of_the_owner_is_not_mixed_in(self):
        (self.root / "app.py").write_bytes(TWO.encode())
        with self.assertRaisesRegex(night.Broken, "commit"):
            self.go(jobs=["ก"])
        self.assertEqual(self.app(), TWO)


class Starting(unittest.TestCase):
    def test_ways_a_program_can_end(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        workspace = Workspace(folder.name)
        for code, expected in (("print(1)", night.RUNS), ("x = 1", night.SILENT), ("1 / 0", night.CRASH), ("input('? ')", night.RUNS), ("import sys; sys.exit(3)", night.CRASH),
                               ("print('usage: a b'); import sys; sys.exit(2)", night.RUNS), ("import time; time.sleep(60)", night.RUNS)):
            with self.subTest(code), mock.patch.object(night, "START_SECONDS", 2):
                (workspace.root / "app.py").write_text(code)
                self.assertEqual(night.try_start(workspace, START, CancelToken())[0], expected)


if __name__ == "__main__":
    unittest.main()
