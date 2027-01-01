import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import commands, git
from codex_offline.core.workspace import ToolError, Workspace


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "src").mkdir()
        (self.root / "src/shop.py").write_text("class Shop:\n    def total(self):\n        return {1}\n", encoding="utf-8")
        self.workspace = Workspace(self.root)

    def expand(self, text):
        return commands.expand(self.workspace, text)


class Typed(Base):
    def test_plain_text_and_files(self):
        self.assertEqual(self.expand("สวัสดี").prompt, "สวัสดี")
        self.assertIn("return {1}", self.expand("แก้ @src/shop.py ให้หน่อย").prompt)
        for text in ("ถาม a@src/shop.py", "@nobody", "@../secret.txt"):
            self.assertEqual(self.expand(text).prompt, text)

    def test_commands(self):
        request = self.expand("/explain @src/shop.py")
        self.assertTrue(request.plan_only)
        self.assertIn("class Shop", request.prompt)
        self.assertEqual(self.expand("/help").kind, "help")
        self.assertEqual((self.expand("/plan ย้าย {x}").prompt, self.expand("/plan x").plan_only), ("ย้าย {x}", True))
        self.assertFalse(self.expand("/fix x").plan_only)
        for text in ("/nothing", "/plan"):
            with self.assertRaises(ToolError):
                self.expand(text)

    def test_own_commands(self):
        folder = self.root / commands.CUSTOM
        folder.mkdir(parents=True)
        (folder / "ship.md").write_text("ตรวจ $ARGUMENTS ก่อนส่ง", encoding="utf-8")
        (folder / "help.md").write_text("x", encoding="utf-8")       # cannot replace a built-in one
        self.assertEqual(self.expand("/ship v2").prompt, "ตรวจ v2 ก่อนส่ง")
        self.assertEqual(self.expand("/help").kind, "help")
        self.assertIn("/ship", commands.help_text(self.workspace))

    def test_suggestions(self):
        self.assertEqual([item["text"] for item in commands.suggest(self.workspace, "/re")], ["/review "])
        self.assertEqual(commands.suggest(self.workspace, "ดู @sho"), [{"text": "ดู @src/shop.py ", "label": "@src/shop.py"}])
        self.assertEqual(commands.suggest(self.workspace, "a@sho"), [])
        self.assertEqual(commands.suggest(self.workspace, "/review x"), [])


class Git(Base):
    def setUp(self):
        super().setUp()
        self.program = git.find_git()
        if not self.program:
            self.skipTest("no git here")

    def git(self, *arguments):
        subprocess.run([self.program, "-c", "user.name=t", "-c", "user.email=t@example.com", *arguments], cwd=self.root, check=True,
                       capture_output=True)

    def test_review(self):
        with self.assertRaisesRegex(ToolError, "ไม่ได้ใช้ Git"):
            self.expand("/review")
        self.git("init", "-q")
        self.assertIn("src/shop.py", self.expand("/review").prompt)     # nothing committed yet
        self.git("add", ".")
        self.git("commit", "-q", "-m", "a")
        with self.assertRaisesRegex(ToolError, "ไม่มีการแก้"):
            self.expand("/review")
        (self.root / "src/shop.py").write_text("class Shop: {args}\n", encoding="utf-8")
        (self.root / "ใหม่.py").write_text("", encoding="utf-8")
        prompt = self.expand("/commit").prompt
        self.assertIn("+class Shop: {args}", prompt)
        self.assertIn("ใหม่.py", prompt)
        self.assertIn("diff cut", git.changes(self.workspace, 20))

    def test_without_git(self):
        with mock.patch.object(git, "find_git", return_value=None), self.assertRaisesRegex(ToolError, "ไม่พบ Git"):
            self.expand("/review")


if __name__ == "__main__":
    unittest.main()
