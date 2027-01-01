import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.store import Store, new_session
from codex_offline.core.workspace import ToolError, Workspace


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.outside = Path(folder.name).resolve()
        self.root = self.outside / "project"
        self.root.mkdir()
        self.ws = Workspace(self.root)

    def write(self, name, raw):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path


class Paths(Base):
    def test_outside_is_refused(self):
        (self.outside / "secret.txt").write_text("x")
        (self.outside / "project2").mkdir()
        for path in ("../secret.txt", str(self.outside / "secret.txt"), "a/../../secret.txt", "../project2/a", "C:/Windows/win.ini"):
            with self.subTest(path), self.assertRaises(ToolError):
                self.ws.load(path)
            with self.subTest(path), self.assertRaises(ToolError):
                self.ws.prepare_write(path, "x")

    def test_git_streams_and_odd_names_are_refused(self):
        for path in (".git/config", ".GIT/hooks/pre-commit", "sub/.git/config", ".git./config", "a.txt:hidden", ".git /x"):
            with self.subTest(path), self.assertRaises(ToolError):
                self.ws.prepare_write(path, "x")

    @unittest.skipUnless(os.name == "nt", "junctions are a Windows feature")
    def test_junction_cannot_lead_outside(self):
        import _winapi
        (self.outside / "other").mkdir()
        (self.outside / "other" / "a.txt").write_text("needle")
        _winapi.CreateJunction(str(self.outside / "other"), str(self.root / "link"))
        with self.assertRaises(ToolError):
            self.ws.load("link/a.txt")
        self.assertEqual(self.ws.search_text("needle"), "No matches.")

    def test_absolute_path_inside_is_fine(self):
        path = self.write("a.txt", b"hi")
        self.assertEqual(self.ws.load(str(path)).text, "hi")


class Looking(Base):
    def test_read_in_parts(self):
        self.write("long.txt", "\n".join("line %d" % i for i in range(1, 1001)).encode())
        first = self.ws.read_file("long.txt")
        self.assertIn("lines 1-400 of 1000 (continue with start_line=401)", first)
        self.assertTrue(self.ws.read_file("long.txt", 999).endswith("line 999\nline 1000"))
        with self.assertRaises(ToolError):
            self.ws.read_file("long.txt", 2000)

    def test_read_empty_and_binary(self):
        self.write("empty.txt", b"")
        self.write("x.bin", b"\0\1\2")
        self.assertIn("lines 0-0 of 0", self.ws.read_file("empty.txt"))
        with self.assertRaises(ToolError):
            self.ws.read_file("x.bin")

    def test_list_and_search_skip_big_folders(self):
        self.write("src/main.py", "สวัสดี = 'Needle'".encode())
        self.write("node_modules/x.js", b"needle")
        self.assertEqual(self.ws.list_files(), "node_modules/ (contents not listed)\nsrc/main.py")
        self.assertEqual(self.ws.search_text("needle"), "src/main.py:1: สวัสดี = 'Needle'")
        self.assertIn("main.py:1", self.ws.search_text("needle", "src/main.py"))


class Changing(Base):
    def test_edit_keeps_line_ends_and_encoding(self):
        crlf = self.write("a.py", b"\xef\xbb\xbfa = 1\r\nb = 2\r\n")
        self.ws.apply(self.ws.prepare_edit("a.py", "a = 1\nb", "a = 3\nb"))
        self.assertEqual(crlf.read_bytes(), b"\xef\xbb\xbfa = 3\r\nb = 2\r\n")
        thai = self.write("old.txt", "ไทย 1".encode("cp874"))
        self.ws.apply(self.ws.prepare_edit("old.txt", "1", "2"))
        self.assertEqual(thai.read_bytes(), "ไทย 2".encode("cp874"))

    def test_edit_needs_one_match(self):
        self.write("a.txt", b"x\nx\n")
        for old in ("x", "missing", ""):
            with self.subTest(old), self.assertRaises(ToolError):
                self.ws.prepare_edit("a.txt", old, "y")

    def test_nothing_is_written_before_apply(self):
        change = self.ws.prepare_write("new/a.txt", "hi\n")
        self.assertFalse((self.root / "new").exists())
        self.assertIn("+hi", change.diff)
        self.ws.apply(change)
        self.assertEqual((self.root / "new/a.txt").read_bytes(), b"hi\n")

    def test_apply_refuses_if_file_changed_meanwhile(self):
        path = self.write("a.txt", b"one")
        change = self.ws.prepare_edit("a.txt", "one", "two")
        path.write_bytes(b"mine")
        with self.assertRaises(ToolError):
            self.ws.apply(change)
        self.assertEqual(path.read_bytes(), b"mine")

    def test_undo(self):
        path = self.write("a.txt", b"one")
        self.ws.apply(self.ws.prepare_edit("a.txt", "one", "two"))
        self.ws.apply(self.ws.prepare_write("b.txt", "new"))
        self.ws.undo()
        self.assertFalse((self.root / "b.txt").exists())
        self.ws.undo()
        self.assertEqual(path.read_bytes(), b"one")
        self.assertFalse(self.ws.can_undo)

    def test_undo_never_loses_user_edits(self):
        path = self.write("a.txt", b"one")
        self.ws.apply(self.ws.prepare_edit("a.txt", "one", "two"))
        path.write_bytes(b"two and mine")
        with self.assertRaises(ToolError):
            self.ws.undo()
        self.assertEqual(path.read_bytes(), b"two and mine")

    def test_save_refuses_when_disk_changed(self):
        path = self.write("a.txt", b"one\r\n")
        loaded = self.ws.load("a.txt")
        loaded = self.ws.save("a.txt", "two\n", loaded)
        self.assertEqual(path.read_bytes(), b"two\r\n")
        path.write_bytes(b"other")
        with self.assertRaises(ToolError):
            self.ws.save("a.txt", "three", loaded)


class Commands(Base):
    def test_output_code_and_folder(self):
        self.write("hello.py", "import os; print('สวัสดี', os.path.basename(os.getcwd())); raise SystemExit(3)".encode())
        code, output = self.ws.run_command('& "%s" hello.py' % sys.executable if os.name == "nt" else '"%s" hello.py' % sys.executable)
        self.assertEqual((code, output), (3, "สวัสดี project"))

    @unittest.skipUnless(os.name == "nt", "PowerShell")
    def test_failed_cmdlet_is_a_failure(self):
        self.assertEqual(self.ws.run_command("Get-Item missing-file")[0], 1)
        self.assertEqual(self.ws.run_command('Write-Output "a b"  # note'), (0, "a b"))

    def test_timeout_and_stop(self):
        sleep = "Start-Sleep 30" if os.name == "nt" else "sleep 30"
        self.assertIn("stopped after", self.ws.run_command(sleep, timeout=1)[1])
        cancel = CancelToken()
        threading.Timer(0.5, cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(Cancelled):
            self.ws.run_command(sleep, cancel)
        self.assertLess(time.monotonic() - started, 10)


class Storing(Base):
    def test_settings_and_sessions(self):
        store = Store(self.outside / "data")
        store.set("num_ctx", 8192)
        session = new_session("X")
        session.update(title="งาน", rows=[{"role": "user", "text": "a"}])
        store.save_session(session)
        again = Store(self.outside / "data")
        self.assertEqual(again.settings["num_ctx"], 8192)
        self.assertEqual([s["title"] for s in again.list_sessions("X")], ["งาน"])
        self.assertEqual(again.list_sessions("Y"), [])
        self.assertEqual(again.load_session(session["id"])["rows"], session["rows"])
        with self.assertRaises(ValueError):
            again.delete_session("../settings")

    def test_damaged_files_are_ignored(self):
        data = self.outside / "data"
        (data / "sessions").mkdir(parents=True)
        (data / "settings.json").write_text('{"num_ctx": "big", "think": true}')
        (data / "sessions" / "abcdef12.json").write_text("{")
        store = Store(data)
        self.assertEqual((store.settings["num_ctx"], store.settings["think"]), (16384, True))
        self.assertEqual(store.list_sessions("X"), [])


class Outline(unittest.TestCase):
    def test_outline(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "a.py").write_text("class A(B):\n    async def go(self):\n        return 1\ndefault = 2\n")
            (root / "b.ts").write_text("export default function main() {}\nconst add = (a, b) => a\nlet classy = 1\n")
            (root / "c.txt").write_text("def no(): pass\n")
            text = Workspace(root).outline()
        self.assertEqual(text, "a.py (5 lines)\n  1: class A(B):\n  2:     async def go(self):\n"
                               "b.ts (4 lines)\n  1: export default function main() {}\n  2: const add = (a, b) => a")


class Git(unittest.TestCase):
    def test_commands_find_git_outside_the_path(self):
        from codex_offline.core import git
        with mock.patch.object(git.shutil, "which", return_value=None), mock.patch.object(git, "find_git", return_value=str(Path("X:/desk/git/cmd/git.exe"))):
            env = git.environment()
        self.assertTrue(env["PATH"].endswith(str(Path("X:/desk/git/cmd"))))
        self.assertIn(os.environ["PATH"].split(os.pathsep)[0], env["PATH"])
        with mock.patch.object(git.shutil, "which", return_value="git"):
            self.assertNotIn("PATH", git.environment())

    def test_git_runs_in_a_command(self):
        from codex_offline.core import git
        if not git.find_git():
            self.skipTest("Git")
        with tempfile.TemporaryDirectory() as folder:
            code, output = Workspace(folder).run_command("git --version")
        self.assertEqual((code, output[:11]), (0, "git version"))


if __name__ == "__main__":
    unittest.main()
