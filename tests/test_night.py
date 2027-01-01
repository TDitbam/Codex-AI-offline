"""The night without opencode and Ollama: both are replaced, Git and the tests of the project are real."""
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import git, night, opencode
from codex_offline.core.loop import KEPT, NOTHING, UNDONE
from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.workspace import Workspace

TEST = "import unittest, app\n\nclass T(unittest.TestCase):\n    def test_one(self):\n        self.assertEqual(app.one(), 1)\n"
COMMAND = '& "%s" -m unittest' % sys.executable


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.root = Path(folder.name).resolve() / "data", Path(folder.name).resolve() / "project"
        self.root.mkdir()
        (self.root / "app.py").write_bytes(b"def one():\n    return 1\n")
        (self.root / "test_app.py").write_bytes(TEST.encode())
        self.queue, self.cancel, self.events, self.asked, self.steps = night.Queue(self.home, self.root), CancelToken(), [], [], []
        for where, name, value in ((opencode, "run", self.opencode), (night.Night, "_judge", lambda *_all: ("KEEP", "ดี")),
                                   (night, "suggest_test", lambda w: COMMAND if (w.root / "test_app.py").is_file() else ""),
                                   (night.Loop, "_wait", lambda _self, seconds, cancel: (self.waited.append(seconds), cancel.check()))):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.waited = []

    def opencode(self, text, root, model, num_ctx, think, home, emit, cancel, session="", limit=0):
        """Each step is a function; its text is the answer. After the last one the night ends."""
        self.asked.append(text)
        step = self.steps.pop(0) if self.steps else None
        if not self.steps:
            self.night.finish()
        answer = step() if step else "เสร็จ"
        if isinstance(answer, tuple):
            return answer
        return "ses", answer or "เสร็จ", ""

    def write(self, name, text, answer="เสร็จ"):
        def step():
            (self.root / name).write_bytes(text.encode("utf-8"))
            return answer
        return step

    def go(self, *steps, command="", jobs=()):
        self.steps = list(steps)
        for job in jobs:
            self.queue.add(job)
        client = mock.Mock()
        self.night = night.Night(client, Workspace(self.root), lambda kind, value=None: self.events.append((kind, value)), "m", 8192, command, False, "", self.queue, self.home)
        self.night.run(self.cancel)
        return self.night

    def states(self):
        return [job["state"] for job in self.queue.shown()]

    def notices(self):
        return "\n".join(value for kind, value in self.events if kind == "notice")

    def app(self):
        return (self.root / "app.py").read_text()


class Jobs(Base):
    def test_jobs_one_after_the_other(self):
        ran = self.go(self.write("app.py", "def one():\n    return 1\n\n\ndef two():\n    return 2\n"), None,
                      self.write("three.py", "x = 3\n"), None, jobs=["เพิ่ม two", "เพิ่ม three"])
        self.assertEqual((self.states(), ran.counts[KEPT]), ([night.DONE, night.DONE], 2))
        self.assertIn("เพิ่ม two", self.asked[0])
        self.assertIn("Check your own work", self.asked[1])
        self.assertIn("งานของคุณที่เสร็จ", self.notices())
        self.assertEqual(night.Queue(self.home, self.root).jobs[0]["state"], night.DONE)
        self.assertIn("เพิ่ม three", (self.root / "ai-log/LOOP.md").read_text(encoding="utf-8"))

    def test_broken_work_is_sent_back_then_taken_back(self):
        bad = self.write("app.py", "def one():\n    return 7\n")
        self.go(bad, self.write("app.py", "def one():\n    return 1\n\n\nz = 1\n"), None, jobs=["ก"])
        self.assertEqual(self.states(), [night.DONE])
        self.assertIn("The tests fail", self.asked[1])
        self.assertIn("z = 1", self.app())
        before = self.app()
        ran = self.go(bad, self.write("app.py", "def one():\n    return 8\n"), self.write("app.py", "def one():\n    return 9\n"), jobs=["ข"])
        self.assertEqual((self.app(), ran.counts[UNDONE]), (before, 1))
        self.assertEqual(self.states(), [night.DONE, night.WAITING])      # tried again later

    def test_tests_cannot_be_weakened(self):
        self.go(self.write("test_app.py", "import unittest\n"), self.write("test_app.py", TEST + "\n\nx = 1\n"), None, jobs=["ก"])
        self.assertIn("fewer tests", self.asked[1])
        self.assertEqual(self.states(), [night.DONE])

    def test_job_that_changes_nothing(self):
        ran = self.go(None, lambda: "ทำไว้แล้ว", jobs=["ก"])
        self.assertEqual((self.states(), ran.counts[NOTHING]), ([night.FAILED], 1))
        self.assertEqual(self.queue.jobs[0]["note"], "ทำไว้แล้ว")


    def test_scratch_files_and_chinese(self):
        def work():
            for name, text in (("app2.py", "a = 1\n"), ("try_it.py", "print(1)\n"), ("__init__.py", "")):
                (self.root / name).write_text(text)
        self.go(work, self.write("try_it.py", "", "已完成所有测试"), jobs=["ก"])
        self.assertEqual({p.name for p in self.root.glob("*.py")}, {"app.py", "app2.py", "test_app.py", "__init__.py"})
        self.assertEqual(self.queue.jobs[0]["note"], "เสร็จแล้ว แก้ไฟล์: __init__.py, app2.py, try_it.py")


class Trouble(Base):
    def test_crash_is_taken_back_and_tried_again(self):
        def crash():
            (self.root / "app.py").write_bytes(b"half")
            return "ses", "", "opencode มีปัญหา: exit code 1"
        self.go(crash, self.write("new.py", "y = 1\n"), None, jobs=["ก"])
        self.assertEqual((self.states(), self.queue.jobs[0]["tries"]), ([night.DONE], 2))
        self.assertEqual(self.app(), "def one():\n    return 1\n")
        self.assertIn("จะเปิดใหม่", self.notices())

    def test_a_job_that_always_crashes_does_not_hold_up_the_others(self):
        crash = lambda: ("ses", "", "ค้าง")
        self.go(crash, crash, crash, self.write("new.py", "y = 1\n"), None, jobs=["พัง", "ดี"])
        self.assertEqual(self.states(), [night.FAILED, night.DONE])

    def test_without_ollama_it_waits_and_the_job_is_not_blamed(self):
        def down():
            (self.root / "app.py").write_bytes(b"half")
            raise opencode.Unready("Ollama ปิดไปกลางงาน")
        self.go(down, down, self.write("new.py", "y = 1\n"), None, jobs=["ก"])
        self.assertEqual((self.states(), self.queue.jobs[0]["tries"]), ([night.DONE], 1))
        self.assertTrue(self.waited)
        self.assertEqual(self.app(), "def one():\n    return 1\n")

    def test_stop_takes_the_job_back_and_keeps_it_waiting(self):
        def stop():
            (self.root / "app.py").write_bytes(b"half")
            self.cancel.set()
            raise Cancelled()
        with self.assertRaises(Cancelled):
            self.go(stop, None, jobs=["ก"])
        self.assertEqual((self.states(), self.app()), ([night.WAITING], "def one():\n    return 1\n"))
        self.assertFalse(night.Queue(self.home, self.root).interrupted)


class Tests(Base):
    def test_missing_tests_are_the_first_job(self):
        (self.root / "test_app.py").unlink()
        ran = self.go(self.write("test_app.py", TEST), self.write("new.py", "y = 1\n"), None, jobs=["ก"])
        self.assertIn("ยังไม่มีเทสต์", self.asked[0])
        self.assertEqual((self.states(), ran.counts[KEPT], ran.test_command), ([night.DONE], 2, COMMAND))

    def test_red_tests_are_the_first_job(self):
        (self.root / "app.py").write_bytes(b"def one():\n    return 5\n")
        self.go(self.write("app.py", "def one():\n    return 1\n"), self.write("new.py", "y = 1\n"), None, jobs=["ก"])
        self.assertIn("เทสต์ของโปรเจกต์ไม่ผ่าน", self.asked[0])
        self.assertEqual(self.states(), [night.DONE])

    def test_tests_that_cannot_be_repaired_do_not_stop_the_jobs(self):
        (self.root / "app.py").write_bytes(b"def one():\n    return 5\n")
        bad = self.write("app.py", "def one():\n    return 6\n")
        self.go(bad, None, None, self.write("new.py", "y = 1\n"), None, jobs=["ก"])
        self.assertEqual((self.states(), self.app()), ([night.DONE], "def one():\n    return 5\n"))


class Ideas(Base):
    def test_finds_work_when_there_are_no_jobs(self):
        ran = self.go(self.write("app.py", "changed while planning", "TASK: app.py one - ไม่มีค่าเริ่มต้น - เพิ่มค่าเริ่มต้น"),
                      self.write("app.py", "def one(start=0):\n    return start + 1\n"), None)
        self.assertEqual(ran.counts[KEPT], 1)
        self.assertIn("start=0", self.app())
        self.assertIn("Do not change any file", self.asked[0])


@unittest.skipUnless(git.find_git(), "Git is not installed")
class WithGit(Base):
    def git(self, *arguments):
        return subprocess.run([git.find_git(), *arguments], cwd=self.root, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()

    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "T")
        self.git("config", "user.email", "t@example.com")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "start")

    def test_kept_jobs_are_commits_of_their_own(self):
        def move():
            (self.root / "app.py").rename(self.root / "main_app.py")
            (self.root / "test_app.py").write_bytes(TEST.replace("app.one", "main_app.one").replace(", app", ", main_app").encode())
        self.go(move, None, jobs=["ย้ายไฟล์"])
        self.assertTrue(self.git("branch", "--show-current").startswith("ai-loop-"))
        self.assertEqual(self.git("ls-files", "*.py").split(), ["main_app.py", "test_app.py"])
        self.assertEqual(self.git("log", "--oneline", "main").count("\n"), 0)

    def test_after_a_power_cut(self):
        self.go(self.write("new.py", "y = 1\n"), None, jobs=["ก"])
        self.queue.working(True)
        (self.root / "app.py").write_bytes(b"half")
        self.queue = night.Queue(self.home, self.root)
        self.assertTrue(self.queue.interrupted)
        self.go(self.write("more.py", "y = 2\n"), None, jobs=["ข"])
        self.assertEqual((self.states(), self.app()), ([night.DONE, night.DONE], "def one():\n    return 1\n"))
        self.assertIn("ai-loop", self.git("stash", "list"))


class Lists(unittest.TestCase):
    def test_queue(self):
        with tempfile.TemporaryDirectory() as folder:
            queue = night.Queue(Path(folder), "P")
            self.assertFalse(queue.add("  "))
            queue.add("ก")
            queue.add("ข")
            first = queue.next()
            queue.mark(first["id"], state=night.DOING)
            queue.remove(first["id"])       # it is being done
            self.assertEqual([job["text"] for job in queue.shown()], ["ก", "ข"])
            again = night.Queue(Path(folder), "P")
            self.assertEqual([job["state"] for job in again.jobs], [night.WAITING] * 2)
            again.remove(first["id"])
            self.assertEqual(again.next()["text"], "ข")
            self.assertEqual(night.Queue(Path(folder), "Q").jobs, [])
            self.assertTrue(threading.Lock)


if __name__ == "__main__":
    unittest.main()
