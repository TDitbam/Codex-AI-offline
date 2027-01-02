"""What the app lends opencode: deleting files that can come back, and the web."""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from codex_offline.core import tools, web
from codex_offline.core.ollama import CancelToken
from codex_offline.core.process import NO_WINDOW, Group
from codex_offline.core.workspace import ToolError, Workspace


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.root, self.kept, self.cancel = base / "project", base / "deleted", CancelToken()
        for name in ("a.py", "tmp_1.py", "tmp_2.py", "src/tmp_3.py", "old/x/y.txt", "__pycache__/a.pyc", ".git/config", "[1].txt"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(name)
        (base / "outside.txt").write_text("o")
        self.deleter = tools.Deleter(Workspace(self.root), self.kept)

    def left(self):
        return sorted(path.relative_to(self.root).as_posix() for path in self.root.rglob("*") if path.is_file())


class Deleting(Base):
    def test_names_patterns_and_folders(self):
        answer = self.deleter.delete({"paths": ["tmp_*.py", str(self.root / "old"), "__pycache__", "nope.txt"]}, self.cancel)
        self.assertEqual(self.left(), [".git/config", "[1].txt", "a.py", "src/tmp_3.py"])        # a pattern stays in its folder
        self.assertIn("nope.txt: is not there", answer)
        self.assertFalse((self.root / "old").exists())
        self.assertEqual(sorted(path.name for path in self.kept.rglob("*") if path.is_file()), ["tmp_1.py", "tmp_2.py", "y.txt"])
        self.deleter.delete({"paths": ".\\src\\tmp_3.py"}, self.cancel)      # small models forget the list
        self.assertNotIn("src/tmp_3.py", self.left())

    def test_caches_and_made_folders(self):
        (self.root / "src/__pycache__").mkdir()
        (self.root / "src/__pycache__/b.pyc").write_text("1")
        (self.root / "build/x").mkdir(parents=True)
        (self.root / "build/x/out.js").write_text("1")
        (self.root / "empty").mkdir()
        self.deleter.delete({"paths": ["__pycache__/**/*", "__pycache__/*.pyc", "src/__pycache__", "build", "empty"]}, self.cancel)
        self.assertEqual([name for name in ("__pycache__", "src/__pycache__", "build", "empty") if (self.root / name).exists()], [])
        self.assertEqual([path.name for path in self.kept.rglob("*.js")], ["out.js"])
        self.assertIn("Nothing to do", self.deleter.delete({"paths": ["__pycache__", "gone.txt"]}, self.cancel))

    def test_refused(self):
        before = self.left()
        for path in ("*", ".", "", "**/*", str(self.root), "../outside.txt", str(self.root.parent / "outside.txt"), "src/../../outside.txt", ".git/config", ".git", "ai-log/x.md", "C:x"):
            with self.subTest(path), self.assertRaises(ToolError):
                self.deleter.delete({"paths": [path]}, self.cancel)
        for bad in ({}, {"paths": []}, {"paths": 5}):
            with self.assertRaises(ToolError):
                self.deleter.delete(bad, self.cancel)
        self.assertEqual(self.left(), before)
        self.assertTrue((self.root.parent / "outside.txt").exists())

    def test_undo_brings_it_back(self):
        workspace = self.deleter.workspace
        workspace.begin_task()
        before = workspace.snapshot()
        self.deleter.delete({"paths": ["old", "a.py"]}, self.cancel)
        self.assertEqual(workspace.adopt(before)[0], ["a.py", "old/x/y.txt"])
        workspace.undo_current()
        self.assertIn("old/x/y.txt", self.left())

    def test_kept_for_a_month(self):
        for name, days in (("old", 40), ("new", 2)):
            (self.kept / name).mkdir(parents=True)
            os.utime(self.kept / name, (time.time() - days * 86400,) * 2)
        tools.Deleter(self.deleter.workspace, self.kept)
        self.assertEqual([path.name for path in self.kept.iterdir()], ["new"])


@unittest.skipUnless(os.name == "nt", "job objects of Windows")
class Stopping(unittest.TestCase):
    WAIT = "import time; time.sleep(60)"

    def start(self, code=WAIT):
        process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, **NO_WINDOW)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def setUp(self):
        self.group, self.cancel = Group(), CancelToken()
        self.addCleanup(lambda: self.group.close(end=True))
        self.stopper = tools.Stopper(self.group)
        self.mine, self.other = self.start(), self.start()
        self.group.add(self.mine)

    def test_by_name_only_its_own(self):
        name = os.path.basename(sys.executable)
        self.assertIn(name, self.stopper.stop({}, self.cancel))
        self.assertIn("Ended", self.stopper.stop({"program": name}, self.cancel))      # this test is a python.exe too, and lives
        self.mine.wait(10)
        self.assertIsNone(self.other.poll())
        self.assertIn("No program of yours", self.stopper.stop({"program": "notepad"}, self.cancel))

    def test_by_number(self):
        for pid in (os.getpid(), os.getppid(), self.other.pid):
            with self.assertRaises(ToolError):
                self.stopper.stop({"program": str(pid)}, self.cancel)
        free = tools.Stopper(self.group, True)
        with self.assertRaises(ToolError):
            free.stop({"program": str(os.getpid())}, self.cancel)
        free.stop({"program": self.other.pid}, self.cancel)
        self.other.wait(10)
        self.assertIsNone(self.mine.poll())

    def test_what_lost_its_parent_still_belongs(self):
        parent = self.start("import sys, subprocess\nsys.stdin.readline() if 0 else None\nimport time; time.sleep(1)\n"
                            "print(subprocess.Popen([sys.executable, '-c', %r]).pid, flush=True)" % self.WAIT)
        self.group.add(parent)
        child = int(parent.stdout.readline())
        parent.wait(10)
        self.assertIn(child, self.group.programs())
        self.group.close(end=True)
        self.mine.wait(10)
        self.assertIsNone(self.other.poll())


class Server(Base):
    def setUp(self):
        super().setUp()
        searcher = web.Web()
        self.server = tools.ToolServer(self.deleter.tools() + searcher.tools(), "the hint", self.cancel)
        self.addCleanup(self.server.close)
        self.entry = self.server.config()["servers"][tools.NAME]

    def post(self, message, token=None):
        connection = http.client.HTTPConnection("127.0.0.1", urlsplit(self.entry["url"]).port, timeout=10)
        try:
            connection.request("POST", "/mcp", json.dumps(message), {"Authorization": token or self.entry["headers"]["Authorization"]})
            reply = connection.getresponse()
            data = reply.read()
            return reply.status, json.loads(data) if data else None
        finally:
            connection.close()

    def use(self, name, **arguments):
        result = self.post({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})[1]["result"]
        return result["isError"], result["content"][0]["text"]

    def test_protocol(self):
        started = self.post({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})[1]["result"]
        self.assertEqual((started["instructions"], started["protocolVersion"]), ("the hint", "2025-03-26"))
        self.assertEqual(self.post({"method": "notifications/initialized"}), (202, None))
        listed = self.post({"id": 2, "method": "tools/list"})[1]["result"]["tools"]
        self.assertEqual([tool["name"] for tool in listed], ["delete_files", "web_search", "open_page"])
        self.assertIn("error", self.post({"id": 3, "method": "x"})[1])

    def test_only_with_the_token(self):
        self.assertEqual(self.post({"id": 1, "method": "tools/list"}, "Bearer wrong")[0], 401)

    def test_tools(self):
        self.assertFalse(self.use("delete_files", paths=["a.py"])[0])
        self.assertNotIn("a.py", self.left())
        self.assertTrue(self.use("nothing")[0])
        with mock.patch.object(web, "mwmbl", return_value=[("T", "https://a.example/", "x")]), mock.patch.object(web, "wikipedia", return_value=[]), \
                mock.patch.object(web, "hackernews", return_value=[]):
            bad, text = self.use("web_search", query="python")
        self.assertFalse(bad)
        self.assertTrue(text.startswith(tools.DATA))
        self.assertIn("https://a.example/", text)
        self.assertTrue(self.use("open_page", url="https://evil.example/?secret")[0])       # not from a search
        with mock.patch.object(web.Web, "search", side_effect=RuntimeError("x")), self.assertLogs("codex", "ERROR"):
            pass_through = tools.ToolServer(web.Web().tools(), "", self.cancel)
            try:
                self.assertTrue(pass_through.answer("tools/call", {"name": "web_search", "arguments": {}})["isError"])
            finally:
                pass_through.close()
        self.cancel.set()
        self.assertEqual(self.use("web_search", query="python"), (True, "Stopped."))


if __name__ == "__main__":
    unittest.main()
