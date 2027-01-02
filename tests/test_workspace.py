import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.project import suggest_start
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

    def change(self, **files):
        """As another program does it, then taken over. Keys use _ for the dot; None deletes."""
        before = self.ws.snapshot()
        for name, raw in files.items():
            path = self.root / name.replace("_", ".")
            path.unlink() if raw is None else path.write_bytes(raw)
        return self.ws.adopt(before)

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
                self.ws.resolve(path, writing=True)

    def test_git_streams_and_odd_names_are_refused(self):
        for path in (".git/config", ".GIT/hooks/pre-commit", "sub/.git/config", ".git./config", "a.txt:hidden", ".git /x"):
            with self.subTest(path), self.assertRaises(ToolError):
                self.ws.resolve(path, writing=True)

    @unittest.skipUnless(os.name == "nt", "junctions are a Windows feature")
    def test_junction_cannot_lead_outside(self):
        import _winapi
        (self.outside / "other").mkdir()
        (self.outside / "other" / "a.txt").write_text("needle")
        _winapi.CreateJunction(str(self.outside / "other"), str(self.root / "link"))
        with self.assertRaises(ToolError):
            self.ws.load("link/a.txt")
        self.assertEqual(self.ws.snapshot(), {})

    def test_absolute_path_inside_is_fine(self):
        path = self.write("a.txt", b"hi")
        self.assertEqual(self.ws.load(str(path)).text, "hi")


class Looking(Base):
    def test_binary_and_big_folders(self):
        self.write("x.bin", b"\0\1\2")
        self.write("node_modules/x.js", b"x")
        self.assertEqual(self.ws.file_names(), ["x.bin"])
        with self.assertRaises(ToolError):
            self.ws.load("x.bin")


class Changing(Base):
    def test_undo(self):
        path = self.write("a.txt", b"one")
        self.assertEqual(self.change(a_txt=b"two", b_txt=b"new"), (["a.txt", "b.txt"], []))
        self.ws.undo()
        self.assertFalse((self.root / "b.txt").exists())
        self.ws.undo()
        self.assertEqual(path.read_bytes(), b"one")
        self.assertFalse(self.ws.can_undo)

    def test_undo_never_loses_user_edits(self):
        path = self.write("a.txt", b"one")
        self.change(a_txt=b"two")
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
        session = new_session("X", "code")
        session.update(title="งาน", rows=[{"role": "user", "text": "a"}])
        store.save_session(session)
        again = Store(self.outside / "data")
        self.assertEqual(again.settings["num_ctx"], 8192)
        self.assertEqual([s["title"] for s in again.list_sessions("X", "code")], ["งาน"])
        self.assertEqual(again.list_sessions("Y", "code") + again.list_sessions("X", "night"), [])
        self.assertEqual(again.load_session(session["id"])["rows"], session["rows"])
        with self.assertRaises(ValueError):
            again.delete_session("../settings")

    def test_damaged_files_are_ignored(self):
        data = self.outside / "data"
        (data / "sessions").mkdir(parents=True)
        (data / "settings.json").write_text('{"num_ctx": "big", "think": true, "loop_goals": {"a": "b"}}')
        (data / "sessions" / "abcdef12.json").write_text("{")
        store = Store(data)
        self.assertEqual((store.settings["num_ctx"], store.settings["think"]), (16384, True))
        self.assertEqual(store.list_sessions("X", "chat"), [])
        store.set("think", False)
        self.assertIn("loop_goals", (data / "settings.json").read_text())     # of an older version: kept


class Project(Base):
    def test_how_to_start_it(self):
        for files, expected in (({}, ""), ({"a.py": "x = 1", "b.py": "y = 1"}, ""), ({"b.py": "if __name__ == '__main__': pass"}, 'python "b.py"'),
                                ({"project.py": ""}, 'python "project.py"'), ({"main.py": ""}, 'python "main.py"'), ({"package.json": '{"scripts": {"start": "x"}}'}, "npm start")):
            for name, text in files.items():
                self.write(name, text.encode())
            self.assertEqual(suggest_start(self.ws), expected)

    def test_edits_within_one_second_are_seen(self):
        for number in range(1, 5):
            (self.root / "value.py").write_text("x = %d\n" % number)
            code, output = self.ws.run_command('& "%s" -c "import value; print(value.x)"' % sys.executable)
            self.assertEqual((code, output), (0, str(number)))

    def test_project_with_its_own_python(self):
        from codex_offline.core.project import about_itself, suggest_test
        (self.root / ".venv/Scripts").mkdir(parents=True)
        (self.root / ".venv/Scripts/python.exe").write_text("")
        for path in self.root.glob("*.py"):
            path.unlink()
        (self.root / "main.py").write_text("x")
        (self.root / "test_x.py").write_text("x")
        self.assertEqual((suggest_start(self.ws), suggest_test(self.ws)), ('& ".venv\\Scripts\\python.exe" "main.py"', '& ".venv\\Scripts\\python.exe" -m unittest'))
        self.assertEqual(about_itself(self.root), "")
        (self.root / "codex_offline").mkdir()
        (self.root / "codex_offline/__init__.py").write_text("")
        self.assertEqual(suggest_start(self.ws), '& ".venv\\Scripts\\python.exe" main.py --self-test')       # never a second window of itself
        self.assertIn(suggest_start(self.ws), about_itself(self.root))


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
