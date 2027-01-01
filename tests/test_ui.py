"""The real QML window without a screen, against the fake Ollama."""
import http.client
import json
import logging
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QObject, QUrl  # noqa: E402

from codex_offline.core.remote import RemoteServer  # noqa: E402
from codex_offline.core.store import Store  # noqa: E402
from codex_offline.ui.app import create  # noqa: E402
from codex_offline.ui.text import safe_markdown, segments  # noqa: E402

from .fake_ollama import FakeOllama, call  # noqa: E402


class Problems(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.found = []

    def emit(self, record):
        self.found.append(record.getMessage())


class Window(unittest.TestCase):
    # One window for all tests: QML singletons can be registered only once.
    @classmethod
    def setUpClass(cls):
        cls.problems = Problems()
        logging.getLogger("codex").addHandler(cls.problems)
        cls.folder = tempfile.TemporaryDirectory()
        base = Path(cls.folder.name).resolve()
        cls.project = base / "โปรเจกต์"
        (cls.project / "src").mkdir(parents=True)
        cls.fake = FakeOllama()
        cls.store = Store(base / "data")
        cls.store.settings["url"] = cls.fake.url
        cls.store.settings["tts_off"] = ["ollama"]
        # Whatever this PC has: the tests never start the real opencode.
        cls.no_opencode = mock.patch("codex_offline.core.opencode.program", return_value=None)
        cls.no_opencode.start()
        cls.app, cls.engine, cls.backend = create(["test", "--graphics=software"], cls.store)
        cls.window = cls.engine.rootObjects()[0]
        cls.backend.refreshModels()
        cls.wait(lambda: cls.backend.state["online"])
        cls.backend.pickWorkspace(QUrl.fromLocalFile(str(cls.project)))

    @classmethod
    def tearDownClass(cls):
        cls.no_opencode.stop()
        cls.backend.shutdown()
        cls.window.close()
        cls.engine.deleteLater()
        cls.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        cls.fake.close()
        cls.folder.cleanup()

    @classmethod
    def wait(cls, ready, seconds=10):
        end = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > end:
                raise AssertionError("timed out; state: %s" % cls.backend.state)
            cls.app.processEvents()
            time.sleep(0.005)

    def setUp(self):
        said = mock.patch.object(self.backend.voice, "say")     # no noise while testing
        self.say = said.start()
        self.addCleanup(said.stop)
        self.problems.found.clear()
        (self.project / "a.py").write_bytes(b"x = 1\n")
        self.backend.closeFile()
        self.backend.newChat()

    def tearDown(self):
        self.app.processEvents()
        self.assertEqual(self.problems.found, [])

    def item(self, name):
        found = self.window.findChild(QObject, name)
        self.assertIsNotNone(found, name)
        return found

    def inside(self, item, name):
        """Rows of a Repeater are only visual children, so findChild misses them."""
        if item.objectName() == name:
            return item
        return next(filter(None, (self.inside(child, name) for child in item.childItems())), None)

    def ask(self, *replies):
        self.fake.replies = list(replies)
        self.item("questionInput").setProperty("text", "ช่วยแก้หน่อย")
        self.item("sendButton").clicked.emit()
        self.assertTrue(self.backend.state["busy"])

    def idle(self):
        self.wait(lambda: not self.backend.state["busy"])

    def roles(self):
        return [row["role"] for row in self.backend.messages.rows]

    def test_models_without_cloud(self):
        self.assertEqual(self.backend.state["models"], ["coder:1b", "plain:1b"])
        self.assertEqual(self.backend.state["model"], "coder:1b")

    def test_change_with_permission_then_undo(self):
        self.backend.openFile("a.py")
        self.ask({"text": "ดู", "calls": [call("edit_file", path="a.py", old_text="1", new_text="2")]},
                 {"text": "เสร็จ\n```python\nx = 2  # new\n```\nจบ"})
        self.assertEqual(self.item("questionInput").property("text"), "")
        self.wait(lambda: self.backend.state["permission"])
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 1\n")
        self.assertEqual(self.item("permissionTarget").property("text"), "a.py")
        self.item("allowButton").clicked.emit()
        self.idle()
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 2\n")
        self.assertEqual(self.item("editorArea").property("text"), "x = 2\n")
        self.assertEqual(self.roles(), ["user", "assistant", "tool", "assistant"])
        self.assertEqual([part["code"] for part in self.backend.messages.rows[-1]["segments"]], [False, True, False])
        self.backend.undo()
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 1\n")
        self.assertEqual(self.item("editorArea").property("text"), "x = 1\n")

    def test_deny(self):
        self.ask({"calls": [call("write_file", path="a.py", content="bad")]}, {"text": "ok"})
        self.wait(lambda: self.backend.state["permission"])
        self.item("denyButton").clicked.emit()
        self.idle()
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 1\n")

    def test_stop_while_streaming_and_while_asking(self):
        self.ask({"text": "ครึ่ง", "hang": True})
        self.wait(lambda: self.roles() == ["user", "assistant"])
        self.item("sendButton").clicked.emit()      # the same button says Stop now
        self.idle()
        self.assertEqual(self.backend.state["status"], "หยุดแล้ว")
        self.ask({"calls": [call("run_command", command="echo hi")]})
        self.wait(lambda: self.backend.state["permission"])
        self.backend.stop()
        self.idle()
        self.assertIsNone(self.backend.state["permission"])

    def test_error_is_shown(self):
        self.ask({"error": "out of memory"})
        self.idle()
        self.assertEqual(self.roles(), ["user", "notice"])

    def test_editor_save_and_unsaved_text(self):
        self.backend.openFile("a.py")
        area = self.item("editorArea")
        self.assertFalse(self.backend.state["dirty"])
        area.setProperty("text", "x = 5\n")
        self.assertTrue(self.backend.state["dirty"])
        self.ask({"calls": [call("write_file", path="a.py", content="x = 9\n")]}, {"text": "ok"})
        self.wait(lambda: self.backend.state["permission"])
        self.backend.answer(True)
        self.idle()
        self.assertEqual(area.property("text"), "x = 5\n")      # my text is still there
        self.backend.saveFile("x = 5\n")
        self.assertIn("บันทึกไม่ได้", self.backend.state["file_error"])
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 9\n")
        self.backend.openFile("a.py")
        self.backend.saveFile("x = 6\n")
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 6\n")

    def test_chats_are_saved_and_reopened(self):
        self.ask({"text": "คำตอบ"})
        self.idle()
        saved = self.backend.state["session"]
        self.backend.newChat()
        self.assertEqual(self.backend.messages.count, 0)
        self.backend.openSession(saved)
        self.assertEqual([row["text"] for row in self.backend.messages.rows], ["ช่วยแก้หน่อย", "คำตอบ"])
        self.backend.deleteSession(saved)
        self.assertNotIn(saved, [row["id"] for row in self.backend.sessions.rows])

    def said(self):
        return [call.args[0] for call in self.say.call_args_list]

    def test_plan_is_saved_and_cleared(self):
        self.ask({"calls": [call("update_plan", steps=["หนึ่ง", "สอง"], current=2)]}, {"text": "ok"})
        self.idle()
        self.assertIn("1/2", self.item("planTitle").property("text"))
        saved = self.backend.state["session"]
        self.backend.newChat()
        self.assertIsNone(self.backend.state["plan"])
        self.backend.openSession(saved)
        self.ask({"calls": [call("update_plan", current=3)]}, {"text": "ok"})
        self.idle()
        self.assertIn("เสร็จครบ", self.item("planTitle").property("text"))
        self.ask({"text": "ใหม่"})
        self.idle()
        self.assertIsNone(self.backend.state["plan"])

    def test_rules_button(self):
        try:
            self.backend.openRules()
            self.assertEqual((self.backend.state["file"], self.backend.state["rules"]), ("CODEX.md", "CODEX.md"))
            self.assertIn("กติกา", self.item("editorArea").property("text"))
            (self.project / "CODEX.md").write_text("mine", encoding="utf-8")
            self.backend.openRules()
            self.assertEqual(self.item("editorArea").property("text"), "mine")     # never overwritten
        finally:
            (self.project / "CODEX.md").unlink()
            self.backend.refreshProject()

    def test_automatic_tests(self):
        (self.project / "test_a.py").write_text("")
        self.item("projectButton").clicked.emit()
        self.wait(lambda: self.item("projectPanel").property("opened"))
        field = self.item("testCommand")
        self.assertEqual(field.property("text"), "python -m unittest")
        self.assertFalse(self.backend.state["test_on"])     # only a suggestion
        field.setProperty("text", "exit 1")
        switch = self.item("testSwitch")
        switch.setProperty("checked", True)
        switch.toggled.emit()
        self.item("projectPanel").setProperty("visible", False)
        try:
            self.assertEqual(Store(self.store.folder).settings["tests"], {str(self.project): {"command": "exit 1", "on": True}})
            self.ask({"calls": [call("write_file", path="a.py", content="x = 3\n")]}, {"text": "done"}, {"text": "give up"})
            self.wait(lambda: self.backend.state["permission"])
            self.backend.answer(True)
            self.wait(lambda: (self.backend.state["permission"] or {}).get("target") == "exit 1")
            self.backend.answer(True)
            self.idle()
            self.assertIn("เทสต์ยังไม่ผ่าน", self.backend.state["status"])
            self.assertEqual(self.said()[-1], "work_error")
        finally:
            self.backend.setTest("", False)
            (self.project / "test_a.py").unlink()

    def test_phone(self):
        act = self.backend._remote_act
        self.fake.replies = [{"calls": [call("write_file", path="a.py", content="x = 7")]}, {"text": "a < b"}]
        self.assertTrue(act({"do": "send", "text": "แก้"}))
        self.wait(lambda: self.backend.state["permission"])
        number = self.backend._remote_state()["permission"]["id"]
        self.assertFalse(act({"do": "answer", "id": number - 1, "allowed": True}))     # an older question
        self.assertFalse(act({"do": "answer", "id": number, "allowed": "yes"}))
        self.assertIsNotNone(self.backend.state["permission"])
        self.assertTrue(act({"do": "answer", "id": number, "allowed": True}))
        self.idle()
        state = self.backend._remote_state()
        self.assertEqual(state["rows"][-1]["segments"][0]["body"], "a < b")
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 7")
        self.assertFalse(act({"do": "setRunAsAdmin", "on": True}))
        self.assertFalse(act({"do": "open", "id": "settings"}))
        self.assertTrue(act({"do": "new"}))
        self.assertEqual(self.backend.messages.count, 0)

    def test_phone_switch_and_pairing(self):
        with mock.patch("codex_offline.ui.backend.RemoteServer",
                        lambda pairing, state, act, picture: RemoteServer(pairing, state, act, picture, 0, "127.0.0.1")):
            self.backend.setRemote(True)
        try:
            self.item("remoteButton").clicked.emit()
            self.wait(lambda: self.item("remotePanel").property("opened"))
            answers = []

            def phone(code, port):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
                connection.request("POST", "/api/pair", json.dumps({"code": code}), {"Content-Type": "application/json"})
                token = json.loads(connection.getresponse().read())["token"]
                connection.request("GET", "/api/state", headers={"X-Token": token})
                answers.append(json.loads(connection.getresponse().read())["state"]["project"])
                connection.close()
            code = self.item("remoteCode").property("text")
            threading.Thread(target=phone, args=(code, self.backend._remote.port), daemon=True).start()
            self.wait(lambda: answers and self.backend.state["remote_phones"] == 1)
            self.assertEqual(answers, ["โปรเจกต์"])
            self.assertEqual(len(Store(self.store.folder).settings["remote_phones"]), 1)
            self.item("remotePanel").setProperty("visible", False)
            self.assertFalse(self.backend.pairing.open)
            self.backend.forgetPhones()
            self.wait(lambda: self.backend.state["remote_phones"] == 0)
        finally:
            self.backend.setRemote(False)
        self.assertEqual((self.backend.state["remote_on"], self.backend.state["remote_urls"]), (False, []))

    def test_work_log(self):
        self.backend.openLog(True)
        self.assertEqual(self.backend.state["file"], "ai-log/MEMORY.md")
        self.ask({"text": "ตอบเรื่องแรก"})
        self.idle()
        self.ask({"text": "ต่อ"})
        self.idle()
        self.assertNotIn("ตอบเรื่องแรก", self.fake.requests[-1]["messages"][0]["content"])     # it is in the history
        self.backend.newChat()
        self.ask({"text": "x"})
        self.idle()
        self.assertIn("ตอบเรื่องแรก", self.fake.requests[-1]["messages"][0]["content"])
        self.backend.openLog(False)
        self.assertIn("ตอบเรื่องแรก", self.item("editorArea").property("text"))
        self.ask({"text": "ยังเปิดอยู่"})
        self.idle()
        self.assertIn("ยังเปิดอยู่", self.item("editorArea").property("text"))
        before = (self.project / self.backend.state["log_file"]).read_bytes()
        self.backend.setLog(False)
        try:
            self.backend.newChat()
            self.ask({"text": "เงียบ"})
            self.idle()
            self.assertNotIn("<log>", self.fake.requests[-1]["messages"][0]["content"])
            self.assertEqual((self.project / self.backend.state["log_file"]).read_bytes(), before)
        finally:
            self.backend.setLog(True)

    def test_commands_and_suggestions(self):
        field = self.item("questionInput")
        field.setProperty("text", "/he")
        self.assertEqual([item["text"] for item in field.property("found")], ["/help "])
        field.setProperty("text", "/help")
        self.item("sendButton").clicked.emit()
        self.assertEqual(self.roles(), ["notice"])
        self.assertFalse(self.backend.state["busy"])
        self.assertFalse(self.backend.send("/wrong"))
        self.assertIn("/help", self.backend.state["status"])
        self.ask({"text": "จำได้"})
        self.idle()
        self.fake.replies = [{"text": "สรุปสั้น"}]
        self.assertTrue(self.backend.send("/compact"))
        self.idle()
        self.assertEqual((self.backend.session["history"], self.backend.session["summary"]), ([], "สรุปสั้น"))
        self.ask({"text": "ต่อ"})
        self.idle()
        self.assertIn("สรุปสั้น", self.fake.requests[-1]["messages"][0]["content"])

    def test_general_chat_makes_a_picture(self):
        from PySide6.QtGui import QImage

        from codex_offline.core import images

        def draw(prompt, shape, target, cancel, show):
            target.parent.mkdir(parents=True, exist_ok=True)
            picture = QImage(64, 32, QImage.Format.Format_RGB32)
            picture.fill(0xFF0000)
            self.assertTrue(picture.save(str(target)))
        pictures = self.project.parent / "รูป #1"
        with mock.patch.object(images, "draw", draw), mock.patch.object(self.backend, "picture_folder", lambda: pictures), \
                mock.patch.object(self.backend.reader, "say") as read:
            self.backend.openTalk()
            try:
                self.assertEqual((self.backend.state["talk"], self.backend.state["log_on"], self.backend.files.rows), (True, False, []))
                self.backend._update(draw="model")
                self.assertFalse(self.backend.send("/image แมว"))
                self.assertFalse(self.backend.send("/review"))
                self.backend._update(draw="ready")
                self.backend.setReadAloud(True)
                self.ask({"calls": [call("create_image", prompt="a cat")]}, {"text": "แมวครับ"})
                self.idle()
                self.assertEqual(self.roles(), ["user", "picture", "assistant"])
                read.assert_called_once_with("แมวครับ")
                self.wait(lambda: (item := self.inside(self.window.contentItem(), "picture")) is not None and item.property("paintedWidth") > 0)
                name = Path(self.backend.messages.rows[1]["detail"]).name
                self.assertEqual(self.backend._remote_state()["rows"][1]["picture"], name)
                self.assertIsNotNone(next(r for r in self.fake.requests if r.get("keep_alive") == 0))
            finally:
                self.backend.setReadAloud(False)
                self.backend.openProject()
        self.assertEqual((self.backend.state["talk"], self.backend.state["workspace"]), (False, str(self.project)))

    def test_loop(self):
        self.backend._update(is_admin=True)     # allowed, with a warning in the panel
        self.addCleanup(lambda: self.backend._update(is_admin=False))
        self.item("loopButton").clicked.emit()
        self.backend.setLoop(True, "", " ")
        self.assertIn("คำสั่งเทสต์", self.backend.state["loop_note"])
        self.fake.replies = [{"calls": [call("edit_file", path="a.py", old_text="1", new_text="7")]}, {"text": "ดีขึ้น", "hang": False}, {"text": "KEEP"}]
        self.item("loopGoal").setProperty("text", "เก่งขึ้น")
        self.item("loopTest").setProperty("text", "exit 0")
        switch = self.item("loopSwitch")
        switch.setProperty("checked", True)
        switch.toggled.emit()
        self.assertEqual((self.backend.state["loop"], self.backend.state["busy"]), ("on", True))
        self.assertFalse(self.backend.send("hi"))
        self.backend.setLoop(False, "", "")
        self.assertEqual(self.backend.state["loop"], "ending")
        self.idle()
        self.assertEqual(self.backend.state["loop"], "off")
        self.assertFalse(switch.property("checked"))
        self.assertEqual(self.backend.state["permission"], None)
        # Off before or during round 1: either way nothing is half done.
        self.fake.replies = [{"calls": [call("edit_file", path="a.py", old_text="1", new_text="7")]}, {"text": "ดีขึ้น"}, {"text": "KEEP"}] + \
            [{"text": "ไม่มีอะไร"}] * 3 + [{"text": "x", "hang": True}]
        self.fake.replies.insert(0, {"text": "\n".join("TASK: a.py - งานที่ %s" % (name * 9) for name in "กขคง")})
        (self.project / "a.py").write_bytes(b"x = 1\n")
        self.backend.setLoop(True, "เก่งขึ้น", "exit 0")
        self.wait(lambda: "ทำแล้ว 4 รอบ: เก็บ 1" in self.backend.state["loop_note"])
        self.backend.stop()
        self.idle()
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 7\n")
        self.assertEqual((self.backend.state["loop_goal"], self.backend.state["loop"]), ("เก่งขึ้น", "off"))

    def test_library(self):
        from codex_offline.core import library, web
        self.addCleanup(self.backend.library.forget)
        self.ask({"text": "ok"})
        self.idle()
        self.assertNotIn("library_search", str(self.fake.requests[-1]["tools"]))     # nothing in it yet
        self.item("libraryButton").clicked.emit()
        self.wait(lambda: self.item("libraryPanel").property("opened"))
        self.assertFalse(self.item("collectButton").property("enabled"))
        self.item("collectAddress").setProperty("text", "https://docs.example/a/")
        hold = threading.Event()
        self.addCleanup(hold.set)

        def fetch(url, body=None, headers=None):
            if url.endswith("robots.txt"):
                return url, "text/plain", b""
            if url.endswith("/a/"):
                return url, "text/html", "<title>คู่มือ</title><p>วิธีตั้งค่าเครื่องพิมพ์</p><a href='b'>b</a>".encode()
            hold.wait(10)
            return url, "text/html", b"<p>b</p>"
        with mock.patch.object(web, "fetch", fetch), mock.patch.object(library, "PAUSE", 0):
            self.item("collectButton").clicked.emit()
            self.wait(lambda: "1 จาก" in self.backend.state["collect_note"])
            self.item("collectButton").clicked.emit()       # the same button stops
            self.assertEqual(self.backend.state["collect"], "ending")
            hold.set()
            self.wait(lambda: self.backend.state["collect"] == "off")
        self.assertIn("หยุดแล้ว", self.backend.state["collect_note"])
        self.assertEqual(self.backend.state["library_sites"][0]["label"], "https://docs.example/a/")
        self.item("libraryPanel").setProperty("visible", False)
        self.ask({"calls": [call("library_search", query="ตั้งค่าเครื่องพิมพ์")]}, {"calls": [call("library_read", url="https://docs.example/a/")]}, {"text": "ok"})
        self.idle()
        self.assertIn("วิธีตั้งค่าเครื่องพิมพ์", str(self.fake.requests[-1]["messages"][-1]))
        self.backend.setSetting("library", False)
        try:
            self.ask({"text": "ok"})
            self.idle()
            self.assertNotIn("library_search", str(self.fake.requests[-1]["tools"]))
        finally:
            self.backend.setSetting("library", True)
        self.backend.forgetSite("https://docs.example/a/")
        self.wait(lambda: not any(row["site"] for row in self.backend.state["library_sites"]))

    def test_web(self):
        from codex_offline.core import web
        page = ("https://news.example/a", "text/html", b"<title>T</title><p>Body</p>")
        with mock.patch.object(web, "mwmbl", return_value=[("News", "https://news.example/a", "x")]), mock.patch.object(web, "wikipedia", return_value=[]), \
                mock.patch.object(web, "hackernews", return_value=[]), mock.patch.object(web, "stackoverflow", return_value=[]), \
                mock.patch.object(web, "github", return_value=[]), mock.patch.object(web, "fetch", return_value=page) as fetch:
            self.ask({"text": "no net"})
            self.idle()
            self.assertNotIn("web_search", str(self.fake.requests[-1]["tools"]))
            self.backend.setSetting("web", True)
            try:
                self.ask({"calls": [call("web_search", query="weather")]}, {"text": "[News](https://news.example/a)"})
                self.idle()
                self.assertIn("web_search", str(self.fake.requests[-1]["tools"]))
                self.ask({"calls": [call("open_page", url="https://news.example/a")]}, {"text": "ok"})      # found by the question before
                self.idle()
                fetch.assert_called_once()
                self.assertTrue(self.backend.messages.rows[-2]["ok"])
            finally:
                self.backend.setSetting("web", False)
        self.backend.setWebKey(" abc ")
        self.assertTrue(self.backend.state["web_key"])
        self.assertNotIn("abc", self.store.settings["web_key"])
        self.backend.setWebKey("")
        self.assertFalse(self.backend.state["web_key"])
        with mock.patch("codex_offline.ui.backend.QDesktopServices.openUrl") as opened:
            for bad in ("file:///c:/windows/notepad.exe", "javascript:x", "ms-settings:"):
                self.backend.openLink(bad)
            opened.assert_not_called()
            self.backend.openLink("https://example.com/")
            opened.assert_called_once()

    def test_code_completion(self):
        self.backend.openFile("a.py")
        area, found = self.item("editorArea"), []
        self.backend.codeSuggested.connect(found.append)
        self.fake.replies = [{"text": "```py\nx = 1 + 2\n```"}]
        self.backend.completeCode("x = 1", 5)
        self.wait(lambda: found)
        self.assertEqual(found, [" + 2"])
        self.fake.replies = [{"text": "late"}]
        self.backend.completeCode(area.property("text"), 0)
        self.backend.stopCompleting()
        time.sleep(0.2)
        self.app.processEvents()
        self.assertEqual(len(found), 1)

    def test_settings_version_and_update(self):
        from codex_offline import __version__
        from codex_offline.core import update
        from codex_offline.core.workspace import ToolError
        self.assertIn(__version__, self.item("sidebarVersion").property("text"))
        self.item("settingsButton").clicked.emit()
        self.wait(lambda: self.item("settingsPanel").property("opened"))
        self.assertIn(__version__, self.item("versionText").property("text"))
        button, state = self.item("updateButton"), lambda: self.backend.state["update"]
        for answer, expected in ((ToolError("no net"), "error"), (None, "latest"), ((__version__, update.PAGE), "latest"), (("99.0.0", update.PAGE + "/tag/v99.0.0"), "new")):
            with self.subTest(expected), mock.patch.object(update, "newest", side_effect=[answer]):
                button.clicked.emit()
                self.assertEqual(state(), "checking")
                self.wait(lambda: state() != "checking")
                self.assertEqual(state(), expected)
        self.assertIn("99.0.0", self.item("updateNote").property("text"))
        self.assertIn("มีรุ่นใหม่", self.item("sidebarVersion").property("text"))
        with mock.patch("codex_offline.ui.backend.QDesktopServices.openUrl") as opened:
            button.clicked.emit()
            self.assertEqual(opened.call_args.args[0].toString(), update.PAGE + "/tag/v99.0.0")
        self.backend._update(update="", update_note="")
        self.item("settingsPanel").setProperty("visible", False)

    def test_tray(self):
        from PySide6.QtGui import QGuiApplication
        from codex_offline.ui import tray as module
        with mock.patch.object(module.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True), mock.patch.object(module.QSystemTrayIcon, "showMessage") as told, \
                mock.patch("codex_offline.ui.backend.QGuiApplication.quit") as leave:
            tray = module.Tray(self.backend, self.window)
            try:
                self.window.close()
                self.assertFalse(self.window.isVisible())
                leave.assert_not_called()
                told.assert_called_once()
                self.ask({"calls": [call("write_file", path="a.py", content="x = 5\n")]}, {"text": "ok"})
                self.wait(lambda: self.backend.state["permission"])
                self.assertEqual(told.call_args.args[0], "AI ขออนุญาต")
                tray.refresh()
                self.assertTrue(tray._stop.isEnabled())
                self.assertFalse(tray._new.isEnabled())
                self.backend.answer(True)
                self.idle()
                self.assertEqual(told.call_args.args[0], "AI ทำงานเสร็จแล้ว")
                tray._switches["web_toggle"].trigger()
                self.assertTrue(self.backend.state["web"])
                tray._switches["web_toggle"].trigger()
                tray.restore()
                self.assertTrue(self.window.isVisible())
                # Leaving with unsaved text asks first.
                self.backend.openFile("a.py")
                self.item("editorArea").setProperty("text", "mine")
                self.wait(lambda: self.backend.state["dirty"])
                self.backend.requestExit()
                leave.assert_not_called()
                self.backend.stay()
                self.assertTrue(self.window.property("pending"))
                self.backend.closeFile()
                self.backend.requestExit()
                leave.assert_called_once()
            finally:
                tray.close()
                self.backend.stay()
                self.backend.set_tray(False)
                QGuiApplication.setQuitOnLastWindowClosed(True)
                for signal in (self.backend.showRequested, self.backend.hideRequested, self.backend.toggleRequested, self.backend.notified):
                    signal.disconnect()
                self.window.show()
        self.problems.found[:] = [text for text in self.problems.found if "raise()" not in text]       # there is no real screen here
        for popup in self.window.findChildren(QObject):
            if popup.inherits("QQuickDialog"):
                popup.setProperty("visible", False)

    def test_keys(self):
        with mock.patch.object(self.backend, "_listener") as listener:
            listener.set.return_value = set()
            self.assertEqual(self.backend.setKey("web_toggle", "ctrl+alt+w"), "")
            listener.set.assert_called_with({"web_toggle": "Ctrl+Alt+W"})
            self.assertIn("ค้นเว็บ", self.backend.setKey("ai_stop", "Ctrl+Alt+W"))
            self.assertTrue(self.backend.setKey("ai_stop", "Ctrl+C"))
            self.assertEqual(self.store.settings["keys"], {"web_toggle": "Ctrl+Alt+W"})
            self.backend.setCapturing(True)
            listener.set.assert_called_with({})
            self.backend._on_key("web_toggle")
            self.assertFalse(self.backend.state["web"])
            self.backend.setCapturing(False)
            listener.set.return_value = {"web_toggle"}
            self.backend._register_keys()
            self.assertEqual(self.backend.state["keys_refused"], ["web_toggle"])
            listener.set.return_value = set()
            self.backend._on_key("web_toggle")
            self.assertTrue(self.backend.state["web"])
            self.backend._on_key("web_toggle")
            self.assertEqual(self.backend.setKey("web_toggle", ""), "")
            self.assertEqual(self.backend.state["keys"], {})
        self.assertEqual(self.backend.readKeys(0x41, 0x04000000 | 0x08000000, 0), {"hotkey": "Ctrl+Alt+A", "error": ""})
        self.assertTrue(self.backend.readKeys(0x41, 0, 0)["error"])

    def test_daily_update_check(self):
        from codex_offline.core import update
        self.store.set("update_last", "")
        with mock.patch.object(update, "newest", side_effect=OSError("no net")) as asked:
            self.backend.check_update_daily()
            asked.assert_not_called()       # off until the user turns it on
            self.backend.setSetting("update_auto", True)
            try:
                self.backend.check_update_daily()
                self.wait(lambda: self.backend.state["update"] != "checking")
                self.assertEqual((asked.call_count, self.backend.state["update"]), (1, ""))      # quiet, and tried again next time
                asked.side_effect = [None]
                self.backend.check_update_daily()
                self.wait(lambda: self.backend.state["update"] != "checking")
                self.backend.check_update_daily()
                self.assertEqual(asked.call_count, 2)       # once a day
            finally:
                self.backend.setSetting("update_auto", False)
                self.backend._update(update="", update_note="")

    def test_ollama_address(self):
        self.backend.setOllamaUrl("http://example.com:11434")
        self.assertTrue(self.backend.state["url_note"])
        self.assertEqual(self.store.settings["url"], self.fake.url)
        self.backend.setOllamaUrl(self.fake.url.replace("http://", "") + "/")
        self.assertEqual((self.backend.state["url"], self.backend.state["url_note"]), (self.fake.url, ""))

    def test_commands_without_asking(self):
        switch, panel = self.item("autoRunSwitch"), self.item("autoRunDialog")
        switch.setProperty("checked", True)
        switch.toggled.emit()
        self.wait(lambda: panel.property("opened"))
        self.assertFalse(self.backend.state["auto_run"])        # not before the user confirmed
        self.item("autoRunYes").clicked.emit()
        self.assertTrue(self.backend.state["auto_run"])
        self.assertTrue(switch.property("checked"))
        try:
            self.ask({"calls": [call("run_command", command="Write-Output hello")]}, {"text": "ok"})
            self.idle()
            self.assertIn("hello", next(row["detail"] for row in self.backend.messages.rows if row["role"] == "tool"))
            self.ask({"calls": [call("run_command", command="Remove-Item a.py")]}, {"text": "ok"})
            self.wait(lambda: self.backend.state["permission"])
            self.assertIn("ลบไฟล์", self.backend.state["permission"]["title"])
            self.backend.answer(False)
            self.idle()
            self.assertTrue((self.project / "a.py").exists())
            self.ask({"calls": [call("write_file", path="a.py", content="x = 2\n")]}, {"text": "ok"})      # files have a switch of their own
            self.wait(lambda: self.backend.state["permission"])
            self.backend.answer(False)
            self.idle()
            self.backend._update(is_admin=True)
            self.ask({"calls": [call("run_command", command="Write-Output again")]}, {"text": "ok"})
            self.idle()
            self.assertIn("again", next(row["detail"] for row in self.backend.messages.rows[-3:] if row["role"] == "tool"))
            self.backend._update(is_admin=False)
        finally:
            switch.setProperty("checked", False)
            switch.toggled.emit()
        self.assertFalse(self.backend.state["auto_run"])
        self.ask({"calls": [call("run_command", command="Write-Output hello")]}, {"text": "ok"})
        self.wait(lambda: self.backend.state["permission"])
        self.backend.answer(False)
        self.idle()

    def test_opencode(self):
        from codex_offline.core import opencode

        def work(question, root, model, num_ctx, think, home, emit, cancel, session):
            asked.append((question, session))
            (root / "a.py").write_bytes(b"x = 5\n")
            (root / "made.txt").write_bytes(b"new")
            emit("tool", {"text": "แก้ไฟล์  a.py", "ok": True, "detail": ""})
            if "ค้าง" in question:
                cancel.on_cancel(stopped.set)
                stopped.wait(10)
                cancel.check()
            emit("text", "เสร็จ")
            return "ses_9", "เสร็จ", ""
        asked, stopped = [], threading.Event()
        self.backend.setSetting("opencode", True)
        self.assertFalse(self.backend.state["opencode_on"])        # not downloaded
        with mock.patch.object(opencode, "program", return_value=["x"]), mock.patch.object(opencode, "run", work):
            self.backend.refreshOpencode()
            switch = self.item("opencodeSwitch")
            switch.setProperty("checked", True)
            switch.toggled.emit()
            self.assertTrue(self.backend.state["opencode_on"])
            try:
                self.ask()
                self.idle()
                self.assertEqual(self.roles(), ["user", "tool", "assistant"])
                self.assertEqual(self.backend.state["undo_count"], 2)
                self.backend.undoTask()
                self.assertEqual((self.project / "a.py").read_bytes(), b"x = 1\n")
                self.assertFalse((self.project / "made.txt").exists())
                self.assertTrue(self.backend.send("ค้าง"))
                self.assertEqual(asked[0][1], "")
                self.wait(lambda: len(asked) == 2)
                self.assertEqual(asked[1][1], "")       # after undo it starts afresh
                self.backend.stop()
                self.idle()
                self.assertEqual(self.backend.state["undo_count"], 2)       # what was done before Stop can be taken back
                self.backend.undoTask()
                self.assertEqual((self.project / "a.py").read_bytes(), b"x = 1\n")
                self.fake.replies = [{"text": "แผน"}]
                self.backend.setSetting("plan_only", True)
                self.assertTrue(self.backend.send("วางแผน"))
                self.idle()
                self.assertEqual(len(asked), 2)     # our own agent
            finally:
                self.backend.setSetting("plan_only", False)
                self.backend.setSetting("opencode", False)
        self.backend.refreshOpencode()

    def test_who_talks(self):
        models = self.backend._models
        self.backend._models = [{"name": name, "size": size, "tools": tools} for name, size, tools in (("coder:1b", 3, True), ("big:9b", 9, True), ("dumb:20b", 20, False))]
        try:
            self.assertEqual(self.backend._pair(""), ["big:9b", "coder:1b"])
            self.assertEqual(self.backend._pair("big:9b"), ["big:9b", "coder:1b"])
            self.assertEqual(self.backend._pair("-"), [])
        finally:
            self.backend._models = models

    def test_jobs_for_the_night(self):
        from codex_offline.core import night, opencode
        seen, release = [], threading.Event()

        def work(question, root, model, num_ctx, think, home, emit, cancel, session="", limit=0):
            seen.append(question)
            if "งานแรก" in question and len(seen) == 1:
                release.wait(10)
                (root / "made.py").write_bytes(b"y = 1\n")
            return "ses", "เสร็จ", ""
        with mock.patch.object(opencode, "program", return_value=["x"]), mock.patch.object(opencode, "run", work), mock.patch.object(night, "suggest_test", return_value="exit 0"):
            self.backend.refreshOpencode()
            self.backend.setSetting("opencode", True)
            try:
                self.item("jobText").setProperty("text", "งานแรก")
                self.item("jobAdd").clicked.emit()
                self.assertEqual([job["state"] for job in self.backend.state["jobs"]], ["waiting"])
                self.backend.setPartner("-")
                self.addCleanup(self.backend.setPartner, "")
                self.assertEqual(self.backend.state["loop_talk"], [])
                self.backend.setLoop(True, "", "")      # no test command needed
                self.wait(lambda: seen and self.backend.state["jobs"][0]["state"] == "doing")
                self.assertTrue(self.backend.addJob("งานที่สอง"))
                self.backend.setLoop(False, "", "")     # completes the running job first
                release.set()
                self.idle()
                self.assertEqual([job["state"] for job in self.backend.state["jobs"]], ["done", "waiting"])
                self.assertTrue((self.project / "made.py").exists())
                self.assertIn("งานของคุณที่เสร็จ", "".join(row["text"] for row in self.backend.messages.rows))
                for job in list(self.backend.state["jobs"]):
                    self.backend.removeJob(job["id"])
                self.assertEqual(self.backend.state["jobs"], [])
            finally:
                release.set()
                self.backend.setSetting("opencode", False)
                (self.project / "made.py").unlink(missing_ok=True)
        self.backend.refreshOpencode()

    def test_hooks(self):
        self.backend.setHooks("Add-Content -LiteralPath {file} -Value '# formatted'", "echo finished > done.txt")
        self.backend.setSetting("auto_edit", True)
        try:
            self.ask({"calls": [call("write_file", path="a'b.py", content="x = 1\n")]}, {"text": "ok"})
            self.idle()
            self.assertIn("# formatted", (self.project / "a'b.py").read_text())
            self.assertTrue((self.project / "done.txt").exists())
            self.backend.undoTask()
            self.assertFalse((self.project / "a'b.py").exists())
        finally:
            self.backend.setSetting("auto_edit", False)
            self.backend.setHooks("", "")

    def test_finding_by_meaning(self):
        (self.project / "zebra.py").write_text("zzz = 'zebra zoo'\n")
        self.ask({"calls": [call("find_code", query="zebra zoo zzz")]}, {"text": "ok"})
        self.idle()
        row = self.backend.messages.rows[1]
        self.assertTrue(row["ok"], row)
        self.assertTrue(row["detail"].startswith("zebra.py"), row["detail"])

    def test_picture(self):
        from PySide6.QtGui import QImage
        picture = QImage(2000, 100, QImage.Format.Format_RGB32)
        picture.fill(0xFF0000)
        self.assertTrue(picture.save(str(self.project / "p.png")))
        self.backend.attachImage(QUrl.fromLocalFile(str(self.project / "p.png")))
        self.assertEqual(len(self.backend.state["images"]), 1)
        self.assertEqual(QImage(self.backend.state["images"][0]).width(), 1280)
        self.backend.setSetting("model", "plain:1b")
        self.assertFalse(self.backend.send("ดูรูป"))
        self.backend.setSetting("model", "coder:1b")
        self.ask({"text": "สีแดง"})
        self.idle()
        self.assertEqual(len(self.fake.requests[-1]["messages"][-1]["images"]), 1)
        self.assertEqual(self.backend.state["images"], [])
        self.assertIn("แนบรูป 1", self.backend.messages.rows[0]["text"])

    def test_undo_whole_task(self):
        self.backend.setSetting("auto_edit", True)
        try:
            self.ask({"calls": [call("write_file", path="a.py", content="x = 2")]}, {"text": "ok"})
            self.idle()
            self.ask({"calls": [call("write_file", path="a.py", content="x = 3"), call("write_file", path="new.py", content="n"),
                                call("write_file", path="a.py", content="x = 4")]}, {"text": "ok"})
            self.idle()
            self.assertEqual(self.backend.state["undo_count"], 3)
            self.backend.undoTask()
            self.assertEqual((self.project / "a.py").read_bytes(), b"x = 2")
            self.assertFalse((self.project / "new.py").exists())
            self.assertEqual(self.backend.state["undo_count"], 1)
        finally:
            self.backend.setSetting("auto_edit", False)

    def test_spoken_notices(self):
        self.ask({"calls": [call("run_command", command="echo hi")]}, {"text": "ok"})
        self.wait(lambda: self.backend.state["permission"])
        self.backend.answer(False)
        self.idle()
        self.assertEqual(self.said(), ["ask_command", "work_done"])
        self.ask({"error": "out of memory"})
        self.idle()
        self.ask({"text": "x", "hang": True})
        self.backend.stop()
        self.idle()
        self.assertEqual(self.said()[2:], ["work_error"])

    def test_notice_when_ollama_goes_and_returns(self):
        url = self.store.settings["url"]
        self.store.settings["url"] = "http://127.0.0.1:9"
        try:
            self.backend.refreshModels()
            self.wait(lambda: not self.backend.state["online"])
        finally:
            self.store.settings["url"] = url
        self.backend.refreshModels()
        self.wait(lambda: self.backend.state["online"])
        self.assertEqual(self.said(), ["ollama_lost", "ollama_ready"])

    def test_tts_switches(self):
        state = lambda: (self.backend.state["tts_on"], self.backend.state["tts_mic"])
        self.backend.setTts("", True, False)
        self.assertEqual(state(), (["ask", "work", "ollama", "app"], []))
        self.assertIn("4/4", self.item("ttsButton").property("label"))
        self.item("ttsButton").clicked.emit()
        self.wait(lambda: self.item("ttsPanel").property("opened"))
        switch = self.inside(self.item("ttsPanel").property("contentItem"), "tts_work")
        switch.setProperty("checked", False)
        switch.toggled.emit()
        with mock.patch("codex_offline.ui.backend.find_cable", return_value=None):
            self.backend.setTts("ask", True, True)
        self.assertEqual(state(), (["ask", "ollama", "app"], ["ask"]))
        self.assertIn("VB-CABLE", self.backend.state["tts_note"])
        saved = Store(self.store.folder).settings
        self.assertEqual((saved["tts_off"], saved["tts_mic"]), (["work"], ["ask"]))
        self.backend.setTts("", False, True)
        self.assertEqual(state()[1], [])
        self.item("ttsPanel").setProperty("visible", False)

    def test_admin_switch(self):
        switch = self.item("adminSwitch")

        def toggle(on, allowed=True):
            with mock.patch("codex_offline.ui.backend.start_as_admin", return_value=allowed) as start, \
                    mock.patch("codex_offline.ui.backend.QGuiApplication.quit") as leave:
                switch.setProperty("checked", on)
                switch.toggled.emit()
            return start.call_count, leave.call_count, self.store.settings["run_as_admin"], switch.property("checked")

        self.backend._update(is_admin=False)
        self.assertEqual(toggle(True, allowed=False), (1, 0, False, False))
        self.assertIn("ไม่ได้รับสิทธิ์", self.backend.state["status"])
        self.assertEqual(toggle(True)[:3], (1, 1, True))
        self.backend._update(is_admin=True)
        self.assertIn("(Admin)", self.window.title())
        self.assertEqual(toggle(True), (0, 0, True, True))
        self.assertEqual(toggle(False), (0, 0, False, False))
        self.backend._update(is_admin=False)

    def test_folders_open_and_close(self):
        (self.project / "src" / "b.py").write_text("")
        self.backend.toggleFolder("src")
        self.assertIn("src/b.py", [row["path"] for row in self.backend.files.rows])
        self.backend.toggleFolder("src")
        self.assertNotIn("src/b.py", [row["path"] for row in self.backend.files.rows])

    def test_qml_has_no_network(self):
        from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
        manager = self.engine.offline_network.create(self.app)
        reply = manager.get(QNetworkRequest(QUrl("http://example.com/")))
        self.wait(reply.isFinished)
        self.assertEqual(reply.error(), QNetworkReply.NetworkError.ProxyConnectionRefusedError)


class Text(unittest.TestCase):
    def test_segments(self):
        parts = segments("a\n```py\nx = '```'\n```\n\nb\n~~~\nopen")
        self.assertEqual([(p["code"], p["lang"], p["body"]) for p in parts],
                         [(False, "", "a"), (True, "py", "x = '```'"), (False, "", "b"), (True, "", "open")])

    def test_markdown_loads_nothing(self):
        self.assertEqual(safe_markdown("![x](http://a/b.png) <img src='http://a'> `a < b`"),
                         "[x](http://a/b.png) &lt;img src='http://a'> `a < b`")


if __name__ == "__main__":
    unittest.main()
