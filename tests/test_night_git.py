"""The night in a project with Git."""
import subprocess
import unittest

from codex_offline.core import git, night
from codex_offline.core.workspace import ToolError, Workspace

from .test_night import APP, TWO
from .test_night import Base as NightBase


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
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertTrue(self.git("log", "-1", "--format=%s").startswith("AI: "))
        self.assertTrue(self.git("describe", "--tags", "HEAD~1").startswith("before-ai-"))       # the way back
        self.assertEqual(self.git("show", "HEAD:app.py"), TWO.strip())
        self.plan.add("ข")
        self.plan.working(True)
        (self.root / "app.py").write_bytes(b"half")
        self.go(self.write("more.py", "y = 2\n"))
        self.assertEqual((self.app(), self.git("status", "--porcelain")), (TWO, ""))

    def test_work_of_the_owner_is_put_away_first(self):
        (self.root / "app.py").write_bytes(TWO.encode())
        (self.root / "ใหม่ ๆ.txt").write_text("x", encoding="utf-8")
        self.go(self.write("more.py", "y = 2\n"), jobs=["ก"])
        self.assertIn("commit งานที่ค้างให้แล้ว 2 ไฟล์", self.notices())
        self.assertEqual(self.git("show", "main:app.py"), TWO.strip())       # on the branch of the owner
        self.assertIn("ใหม่ ๆ.txt", self.git("-c", "core.quotepath=false", "ls-tree", "--name-only", "main"))
        self.assertNotIn("more.py", self.git("ls-tree", "--name-only", "main~1"))
        self.assertIn("more.py", self.git("ls-tree", "--name-only", "main"))

    def test_go_back_and_forth_loses_nothing(self):
        workspace = Workspace(self.root)
        self.assertEqual(git.backups(workspace), [])
        self.go(self.write("app.py", TWO), self.write("more.py", "y = 2\n"), jobs=["ก", "ข"])
        (self.root / "mine.txt").write_text("not in a commit")
        point = git.backups(workspace)[0]
        self.assertEqual(point["later"], 2)
        count, saved = git.go_back(workspace, point["key"])
        self.assertEqual((count, self.app(), (self.root / "more.py").exists(), (self.root / "mine.txt").exists()), (3, APP, False, False))
        self.assertEqual((self.git("status", "--porcelain"), self.git("branch", "--show-current")), ("", "main"))
        with self.assertRaises(ToolError):
            git.go_back(workspace, point["key"])        # already there
        with self.assertRaises(ToolError):
            git.go_back(workspace, "main")
        git.go_back(workspace, saved)
        self.assertEqual((self.app(), (self.root / "more.py").exists(), (self.root / "mine.txt").read_text()), (TWO, True, "not in a commit"))

    def test_goes_on_from_a_branch_of_older_versions(self):
        self.git("switch", "-q", "-c", "ai-loop-20270101-000000")
        self.copy.save(Workspace(self.root), "ai-loop-20270101-000000")
        self.plan.start("x", [("ข", "")])
        self.plan.working(True)         # stopped in the middle there
        self.go(self.write("other.py", "y = 3\n"))
        self.assertIn("เริ่มต่อจากตรงนี้", self.notices())
        self.assertEqual((self.git("branch", "--show-current"), self.states(), (self.root / "other.py").exists()), ("main", [night.DONE], True))

    def test_new_commits_of_the_owner_are_never_undone(self):
        self.go(self.write("more.py", "y = 2\n"), jobs=["ก"])
        self.plan.add("ข")
        self.plan.working(True)
        (self.root / "app.py").write_bytes(TWO.encode())
        self.git("commit", "-q", "-am", "mine")
        self.go(self.write("other.py", "y = 3\n"))
        self.assertEqual(self.app(), TWO)

    def test_secrets_are_not_committed(self):
        (self.root / ".env").write_text("KEY=1")
        with self.assertRaisesRegex(night.Broken, r"\.env"):
            self.go(jobs=["ก"])
        self.assertEqual(self.git("log", "--oneline").count("\n"), 0)
        (self.root / ".gitignore").write_text(".env\n")
        self.go(self.write("more.py", "y = 2\n"), jobs=["ก"])
        self.assertNotIn(".env", self.git("ls-tree", "-r", "--name-only", "HEAD").split())
        for name, secret in (("a/.env.local", True), (".env.example", False), ("server.pem", True), ("keyboard.py", False), ("config/secrets.yml", True)):
            self.assertEqual(bool(git.SECRET.search(name)), secret, name)

    def test_push_only_when_wanted_and_never_what_the_ai_did(self):
        there = self.home / "there.git"
        subprocess.run([git.find_git(), "init", "-q", "--bare", str(there)], check=True)
        self.git("remote", "add", "origin", str(there))
        self.git("push", "-q", "-u", "origin", "main")
        before = self.git("rev-parse", "origin/main")
        (self.root / "app.py").write_bytes(TWO.encode())
        self.plan.start("x", [("ก", "")])
        self.plan.approve()
        self.steps = [self.write("more.py", "y = 2\n")]
        self.worker().run(self.cancel)
        self.assertEqual(self.git("ls-remote", "origin", "main").split()[0], before)      # off
        self.plan.add("ข")
        self.steps, worker = [self.write("other.py", "y = 2\n")], self.worker()
        worker.push_first = True
        worker.run(self.cancel)
        self.assertEqual(self.git("ls-remote", "origin", "main").split()[0], before)      # a step of the AI waits for the owner
        self.assertIn("ดูก่อนแล้ว push เอง", self.notices())
        self.git("push", "-q")
        (self.root / "app.py").write_bytes(APP.encode())
        self.plan.add("ค")
        self.steps, worker = [self.write("third.py", "y = 2\n")], self.worker()
        worker.push_first = True
        worker.run(self.cancel)
        self.assertEqual(self.git("ls-remote", "origin", "main").split()[0], self.git("rev-parse", "main~1"))      # the owner's work, without the new step
        self.git("push", "-q")
        self.git("remote", "set-url", "origin", str(self.home / "gone.git"))
        self.plan.add("ง")
        self.steps, worker = [self.write("fourth.py", "y = 2\n")], self.worker()
        worker.push_first = True
        worker.run(self.cancel)
        self.assertEqual(self.states()[-1], night.DONE)       # no internet does not stop the night
        self.assertIn("push ไม่ได้", self.notices())


if __name__ == "__main__":
    unittest.main()
