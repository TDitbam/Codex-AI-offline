"""opencode and its Ollama are replaced by small programs."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from codex_offline.core import opencode
from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.workspace import ToolError, Workspace

FAKE = '''import json, os, sys, time
def say(kind, **part):
    print(json.dumps({"type": kind, "sessionID": "ses_1", "part": part}), flush=True)
json.dump({"argv": sys.argv[1:], "proxy": os.environ.get("HTTPS_PROXY"), "home": os.environ["XDG_CONFIG_HOME"]}, open(os.environ["XDG_STATE_HOME"] + ".json", "w"))
question = sys.argv[-1]
print("no json")
open("a.py", "w").write("x = 2\\n")
say("tool_use", tool="edit", state={"status": "completed", "input": {"path": os.path.join(os.getcwd(), "a.py"), "oldString": "x = 1", "newString": "x = 2"}})
say("tool_use", tool="shell", state={"status": "error", "input": {"command": "rm b.txt"}, "error": "Permission denied: shell"})
if question == "hang":
    time.sleep(60)
if question == "break":
    sys.exit(3)
os.remove("b.txt")
open("new.txt", "w").write("n")
say("text", text="เสร็จแล้ว")
'''


class FakeServer:
    def __init__(self, num_ctx, cancel):
        self.url, self.num_ctx = "http://127.0.0.1:1", num_ctx
        FakeServer.last, self.closed = self, False

    def alive(self):
        return not getattr(self, "dead", False)

    def close(self):
        self.closed = True


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.root = Path(folder.name).resolve() / "home", Path(folder.name).resolve() / "project"
        self.root.mkdir()
        (self.root / "a.py").write_bytes(b"x = 1\n")
        (self.root / "b.txt").write_bytes(b"b")
        fake = Path(folder.name) / "fake.py"
        fake.write_text(FAKE, encoding="utf-8")
        for name, value in (("program", lambda: [sys.executable, "-X", "utf8", str(fake)]), ("Server", FakeServer)):
            patch = mock.patch.object(opencode, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.events, self.cancel = [], CancelToken()

    def run_it(self, question="go", session=""):
        return opencode.run(question, self.root, "m:1b", 131072, False, self.home, lambda *event: self.events.append(event), self.cancel, session)


class Running(Base):
    def test_a_job(self):
        self.assertEqual(self.run_it("--do -it"), ("ses_1", "เสร็จแล้ว", ""))
        rows = [value for kind, value in self.events if kind == "tool"]
        self.assertEqual([(r["text"], r["ok"]) for r in rows], [("แก้ไฟล์  a.py", True), ("run_command  rm b.txt", False)])
        self.assertIn("+ x = 2", rows[0]["detail"])
        self.assertIn("Permission denied", rows[1]["detail"])
        self.assertIn("โปรแกรมไม่ให้", rows[1]["detail"])
        self.assertIn(("text", "เสร็จแล้ว\n\n"), self.events)
        seen = json.loads((self.home / "state.json").read_text())
        self.assertEqual((seen["proxy"], seen["argv"][-2:]), (opencode.DEAD_PROXY, ["--", "--do -it"]))
        self.assertNotIn("--session", seen["argv"])
        self.assertTrue(FakeServer.last.closed)
        self.assertEqual(FakeServer.last.num_ctx, opencode.MAX_CONTEXT)
        mine = FakeServer(1, None)
        opencode.run("go", self.root, "m", 8192, False, self.home, lambda *_event: None, self.cancel, "", 0, mine)
        self.assertFalse(mine.closed)       # the caller goes on using it
        self.run_it(session="ses_1")
        self.assertIn("--session", json.loads((self.home / "state.json").read_text())["argv"])

    def test_in_the_cloud(self):
        FakeServer.last = None
        ask = lambda: opencode.run("go", self.root, "opencode/a-free", 8192, False, self.home, lambda *_event: None, self.cancel)
        ask()
        seen = json.loads((self.home / "state.json").read_text())
        self.assertIsNone(FakeServer.last)      # nothing is loaded on this PC
        self.assertEqual(seen["argv"][seen["argv"].index("--model") + 1], "opencode/a-free")
        self.assertEqual(seen["proxy"], opencode.DEAD_PROXY)        # commands stay off the internet
        made = json.loads((self.home / "config/opencode/opencode.json").read_text())
        self.assertEqual([rule["resource"] for rule in made["policies"] if rule["effect"] == "allow"], ["opencode"])
        self.assertNotIn("providers", made)
        local = opencode.config("m", "http://127.0.0.1:5", 8192, False)
        self.assertEqual([rule["resource"] for rule in local["policies"] if rule["effect"] == "allow"], ["ollama"])     # never by accident
        for text, waits in (("429 Too Many Requests", True), ("Free usage limit reached", True), ("fetch failed", True), ("invalid tool input", False), ("line 1500 is wrong", False)):
            self.assertEqual(bool(opencode.CLOUD_TROUBLE.search(text)), waits, text)

    def test_stop(self):
        threading.Timer(1.5, self.cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(Cancelled):
            self.run_it("hang")
        self.assertLess(time.monotonic() - started, 15)
        self.assertTrue(FakeServer.last.closed)

    def test_problems(self):
        self.assertIn("exit code 3", self.run_it("break")[2])
        with mock.patch.object(opencode, "SILENCE", 1):
            self.assertIn("เงียบ", self.run_it("hang")[2])
        self.assertIn("เกิน", opencode.run("hang", self.root, "m", 8192, False, self.home, lambda *_event: None, self.cancel, "", 1)[2])
        threading.Timer(1.5, lambda: setattr(FakeServer.last, "dead", True)).start()
        with self.assertRaises(opencode.Unready):       # Ollama was closed in the middle
            self.run_it("hang")
        with mock.patch.object(opencode, "program", return_value=None), self.assertRaises(ToolError):
            self.run_it()

    def test_rules(self):
        made = opencode.config("m", "http://127.0.0.1:5", 8192, False)
        last = {}
        for rule in made["permissions"]:
            last[rule["action"], rule["resource"]] = rule["effect"]
        self.assertEqual((last["shell", "git *"], last["shell", "git diff *"], last["external_directory", "*"]), ("deny", "allow", "deny"))
        self.assertIn("/h/data/opencode/shell/*", [rule["resource"] for rule in opencode.config("m", "u", 8192, False, Path("/h"))["permissions"] if rule["effect"] == "allow"])
        order = [rule["resource"] for rule in made["permissions"]]
        self.assertGreater(order.index("git diff *"), order.index("git *"))      # the last match wins
        self.assertNotIn("mcp", made)
        self.run_it()
        lent = json.loads((self.home / "config/opencode/opencode.json").read_text(encoding="utf-8"))["mcp"]["servers"]["app"]
        self.assertIs(lent["codemode"], False)
        self.assertEqual(made["providers"]["ollama"]["settings"]["baseURL"], "http://127.0.0.1:5/v1")


    def test_without_rules(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("HTTPS_PROXY", None)
            opencode.run("go", self.root, "m", 8192, False, self.home, lambda *_event: None, self.cancel, free=True)
        self.assertIsNone(json.loads((self.home / "state.json").read_text())["proxy"])
        made = json.loads((self.home / "config/opencode/opencode.json").read_text(encoding="utf-8"))
        self.assertEqual({rule["action"] for rule in made["permissions"] if rule["effect"] == "deny"}, {"question", "opencode_*", "execute", "shell", "websearch"})
        self.assertEqual({rule["resource"].split()[0].removesuffix(".exe") for rule in made["permissions"] if rule["action"] == "shell"}, set(opencode.ENDING))
        self.assertIn("app", made["mcp"]["servers"])
        (self.root / "b.txt").write_bytes(b"b")
        self.run_it()       # and back again
        made = json.loads((self.home / "config/opencode/opencode.json").read_text(encoding="utf-8"))
        self.assertIn("del *", [rule["resource"] for rule in made["permissions"]])

    def test_only_looking(self):
        for free in (False, True):
            opencode.run("go", self.root, "m", 8192, False, self.home, lambda *_event: None, self.cancel, free=free, look_only=True)
            made = json.loads((self.home / "config/opencode/opencode.json").read_text(encoding="utf-8"))
            self.assertEqual([(rule["action"], rule["effect"]) for rule in made["permissions"][-2:]], [("edit", "deny"), ("shell", "deny")])       # the last match wins

    def test_it_knows_its_own_source(self):
        with mock.patch.object(opencode, "ToolServer", side_effect=opencode.ToolServer) as server:
            self.run_it()
            self.assertNotIn("the same program", server.call_args.args[1])
            (self.root / "codex_offline").mkdir()
            (self.root / "codex_offline/__init__.py").write_text("")
            (self.root / "main.py").write_text("")
            self.run_it()
        self.assertIn("NOT an error", server.call_args.args[1])

    def test_rows_of_our_tools(self):
        def shown(tool, **given):
            return opencode.row({"tool": tool, "state": {"status": "completed", "input": given, "output": "o"}}, self.root)["text"]
        self.assertEqual(shown("app_delete_files", paths=["a", "b"]), "ลบไฟล์  a, b")
        self.assertEqual(shown("app_stop_program", program="python.exe"), "ปิดโปรแกรม  python.exe")
        self.assertEqual(shown("app_web_search", query="qt 6"), "web_search  qt 6")
        self.assertEqual(shown("app_open_page", url="https://a.b"), "open_page  https://a.b")


class TakingBack(Base):
    def test_everything_comes_back(self):
        workspace = Workspace(self.root)
        workspace.begin_task()
        before = workspace.snapshot()
        self.run_it()
        self.assertEqual(workspace.adopt(before), (["a.py", "b.txt", "new.txt"], []))
        self.assertEqual(workspace.task_changes, 3)
        self.assertEqual(workspace.undo_current()[1], "")
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, {"a.py": b"x = 1\n", "b.txt": b"b"})

    def test_deleted_folder_and_large_files(self):
        (self.root / "sub").mkdir()
        (self.root / "sub/c.txt").write_bytes(b"c")
        (self.root / "big.bin").write_bytes(b"1" * 50)
        workspace = Workspace(self.root)
        workspace.begin_task()
        before = workspace.snapshot(largest=40)
        (self.root / "sub/c.txt").unlink()
        (self.root / "sub").rmdir()
        (self.root / "big.bin").write_bytes(b"2" * 51)
        self.assertEqual(workspace.adopt(before), (["sub/c.txt"], ["big.bin"]))
        workspace.undo()
        self.assertEqual((self.root / "sub/c.txt").read_bytes(), b"c")


class Download(unittest.TestCase):
    def test_only_the_program_is_kept(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(opencode, "program_folder", return_value=Path(folder)):
            self.assertIsNone(opencode.program())

            def fetch(entry, place, progress, cancel):
                with zipfile.ZipFile(place / entry[0], "w") as archive:
                    archive.writestr("opencode.exe", b"program")
                progress(entry[2])
            percent = []
            with mock.patch.object(opencode, "fetch", fetch):
                opencode.download(percent.append, CancelToken())
            self.assertEqual(percent, [100])
            self.assertEqual([p.name for p in opencode.folder().iterdir()], ["opencode.exe"])
            self.assertEqual(opencode.program(), [str(opencode.folder() / "opencode.exe")])


if __name__ == "__main__":
    unittest.main()
