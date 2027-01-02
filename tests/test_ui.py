"""The real QML window without a screen, against the fake Ollama. opencode is replaced."""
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

from codex_offline.core import images, night, night_worker, opencode, web  # noqa: E402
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
    need = 0        # bytes of the picture maker that are missing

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
        cls.store.settings["go_on"] = False     # only where a test wants it
        # Whatever this PC has: the tests never start the real opencode.
        cls.patches = [mock.patch.object(opencode, "program", return_value=["x"]), mock.patch.object(opencode, "run", lambda *all, **more: cls.opencode(*all, **more)),
                       mock.patch.object(night.Night, "_ollama", lambda _self, cancel: None), mock.patch.object(night.Night, "_say", lambda *_all: "ครบ\nYES"),
                       mock.patch.object(night_worker, "suggest_start", return_value=""),
                       mock.patch.object(images, "need", lambda: cls.need)]
        for patch in cls.patches:
            patch.start()
        cls.app, cls.engine, cls.backend = create(["test", "--graphics=software"], cls.store)
        cls.window = cls.engine.rootObjects()[0]
        cls.window.setWidth(1200)       # a screen of 800 would hide the sidebar
        cls.backend.refreshModels()
        cls.wait(lambda: cls.backend.state["online"])
        assert cls.backend.state["mode"] == "chat"
        cls.backend.pickWorkspace(QUrl.fromLocalFile(str(cls.project)))
        assert cls.backend.state["mode"] == "code"

    @classmethod
    def tearDownClass(cls):
        cls.backend.shutdown()
        cls.window.close()
        cls.engine.deleteLater()
        cls.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        for patch in cls.patches:
            patch.stop()
        cls.fake.close()
        cls.folder.cleanup()

    @classmethod
    def opencode(cls, question, root, model, num_ctx, think, home, emit, cancel, session="", limit=0, server=None, web=None, free=False, look_only=False):
        cls.lent, cls.free = web, free
        cls.asked.append((question, session, model, num_ctx))
        answer = cls.work(question, root, emit, cancel) or "เสร็จ"
        emit("text", answer)
        return "ses_9", answer, ""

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
        Window.asked, Window.work = [], staticmethod(self.edit)
        (self.project / "a.py").write_bytes(b"x = 1\n")
        self.backend.closeFile()
        (self.project / "made.txt").unlink(missing_ok=True)
        self.backend._project._undo.clear()        # of the test before
        self.mode("code")
        self.backend.newChat()

    def tearDown(self):
        self.app.processEvents()
        self.assertEqual(self.problems.found, [])

    @staticmethod
    def edit(question, root, emit, cancel):
        (root / "a.py").write_bytes(b"x = 5\n")
        (root / "made.txt").write_bytes(b"new")
        emit("tool", {"text": "แก้ไฟล์  a.py", "ok": True, "detail": ""})

    def mode(self, name):
        self.backend.setMode(name)
        self.assertEqual(self.backend.state["mode"], name)

    def item(self, name):
        found = self.window.findChild(QObject, name)
        self.assertIsNotNone(found, name)
        return found

    def inside(self, item, name):
        """Rows of a Repeater are only visual children, so findChild misses them."""
        if item.objectName() == name:
            return item
        return next(filter(None, (self.inside(child, name) for child in item.childItems())), None)

    def click(self, name):
        item = self.inside(self.window.contentItem(), name)
        self.assertTrue(item is not None and item.property("visible") and item.property("enabled"), name)
        item.clicked.emit()

    def ask(self, *replies, text="ช่วยแก้หน่อย"):
        self.fake.replies = list(replies)
        self.item("questionInput").setProperty("text", text)
        self.click("sendButton")
        self.assertTrue(self.backend.state["busy"])

    def idle(self):
        self.wait(lambda: not self.backend.state["busy"])

    def roles(self):
        return [row["role"] for row in self.backend.messages.rows]

    def said(self):
        return [call.args[0] for call in self.say.call_args_list]

    # ----- the three modes -----

    def test_models_that_cannot_work_alone_are_only_for_the_chat(self):
        models = self.backend._models
        like = next(model for model in models if model["name"] == "coder:1b")
        try:
            self.backend._models = [{**like, "name": name} for name in ("qwen2.5-coder:14b", "qwen3.5:4b", "qwen3.5:9b")]
            self.backend._show_model()
            self.assertEqual((self.backend.state["models"], self.backend.state["model"]), (["qwen3.5:4b", "qwen3.5:9b"], "qwen3.5:9b"))
            self.mode("chat")
            self.assertIn("qwen2.5-coder:14b", self.backend.state["models"])
        finally:
            self.backend._models = models
            self.mode("code")
            self.backend._show_model()

    def test_cloud_only_when_switched_on(self):
        names = ["opencode/big-pickle", "opencode/other-free"]
        with mock.patch.object(opencode, "cloud_models", return_value=names) as look:
            self.assertEqual((self.backend.state["cloud"], self.item("cloudButton").property("visible")), (False, False))
            look.assert_not_called()
            try:
                self.backend.setSetting("cloud", True)
                self.assertEqual(self.backend.state["model"], "")       # not a local one meanwhile
                self.wait(lambda: self.backend.state["model"])
                self.assertEqual((self.backend.state["models"], self.backend.state["model"], self.item("cloudButton").property("visible")), (names, names[0], True))
                self.backend.setSetting("model", names[1])
                self.assertTrue(self.backend.send("x"))
                self.idle()
                self.assertEqual(self.asked[-1][2], names[1])
                self.mode("chat")
                self.assertEqual((self.backend.state["model"], self.item("cloudButton").property("visible")), ("coder:1b", False))
                self.mode("code")
            finally:
                self.backend.setSetting("cloud", False)
            self.assertEqual((self.backend.state["models"], self.backend.state["model"]), (["coder:1b"], "coder:1b"))

    def test_modes_have_their_own_models_chats_and_parts(self):
        seen = {}
        for name in ("chat", "code", "night"):
            self.click("mode_" + name)
            state = self.backend.state
            self.assertEqual(state["mode"], name)
            seen[name] = (state["models"], state["model"], bool(self.backend.files.rows), self.item("goalText").property("visible"), self.item("questionInput").property("visible"),
                          self.item("webButton").property("visible"))
        self.assertEqual(seen["chat"], (["coder:1b", "plain:1b"], "coder:1b", False, False, True, True))      # no cloud models
        self.assertEqual(seen["code"], (["coder:1b"], "coder:1b", True, False, True, True))     # only one can use tools
        self.assertEqual(seen["night"], (["coder:1b"], "coder:1b", True, True, False, True))
        self.mode("chat")
        self.backend.setSetting("model", "plain:1b")
        try:
            self.mode("code")
            self.assertEqual(self.backend.state["model"], "coder:1b")
            self.backend.setSetting("model", "plain:1b")
            self.assertEqual(self.backend.state["model"], "coder:1b")
            self.mode("chat")
            self.assertEqual(self.backend.state["model"], "plain:1b")
            self.assertEqual(Store(self.store.folder).settings["mode"], "chat")
        finally:
            self.backend.setSetting("model", "coder:1b")

    def test_chat(self):
        self.mode("chat")
        self.ask({"text": "ดู\n```python\nx = 2  # new\n```\nจบ"})
        self.assertEqual(self.item("questionInput").property("text"), "")
        self.idle()
        self.assertEqual(self.roles(), ["user", "assistant"])
        self.assertEqual([part["code"] for part in self.backend.messages.rows[-1]["segments"]], [False, True, False])
        self.assertEqual((self.asked, self.backend.state["can_undo"]), ([], False))
        self.ask({"error": "out of memory"})
        self.idle()
        self.assertEqual(self.roles()[2:], ["user", "notice"])
        saved = self.backend.state["session"]
        self.mode("code")
        self.assertNotIn(saved, [row["id"] for row in self.backend.sessions.rows])
        self.mode("chat")
        self.assertEqual(self.backend.messages.count, 0)
        self.backend.openSession(saved)
        self.assertEqual([row["text"] for row in self.backend.messages.rows][0], "ช่วยแก้หน่อย")
        self.backend.deleteSession(saved)
        self.assertNotIn(saved, [row["id"] for row in self.backend.sessions.rows])

    def test_delete_button(self):
        self.mode("chat")
        for row in list(self.backend.sessions.rows):
            self.backend.deleteSession(row["id"])
        self.ask({"text": "หนึ่ง"}, text="เก่า")
        self.idle()
        old = self.backend.state["session"]
        self.app.processEvents()
        self.assertTrue(self.inside(self.window.contentItem(), "deleteChat").property("visible"))       # without the mouse over it
        self.backend.newChat()
        self.ask({"text": "ครึ่ง", "hang": True}, text="ใหม่")
        self.wait(lambda: len(self.backend.sessions.rows) == 2)
        now = self.backend.state["session"]
        self.backend.deleteSession(now)         # the AI writes in it
        self.assertEqual(len(self.backend.sessions.rows), 2)
        self.backend.deleteSession(old)
        self.assertEqual([row["id"] for row in self.backend.sessions.rows], [now])
        self.backend.stop()
        self.idle()
        self.app.processEvents()
        self.click("deleteChat")
        self.assertEqual(len(self.backend.sessions.rows), 1)        # asks first
        self.click("deleteChat")
        self.assertEqual(self.backend.sessions.rows, [])

    def test_stop_while_it_answers(self):
        self.mode("chat")
        self.ask({"text": "ครึ่ง", "hang": True})
        self.wait(lambda: self.roles() == ["user", "assistant"])
        self.backend.setMode("code")
        self.assertEqual(self.backend.state["mode"], "chat")        # not while it works
        self.click("sendButton")      # the same button says Stop now
        self.idle()
        self.assertEqual((self.backend.state["status"], self.said()), ("หยุดแล้ว", []))

    def test_code_and_taking_it_back(self):
        self.backend.openFile("a.py")
        self.ask()
        self.idle()
        self.assertEqual(self.roles(), ["user", "tool", "assistant"])
        self.assertEqual((self.backend.state["undo_count"], self.item("editorArea").property("text")), (2, "x = 5\n"))
        self.assertEqual(self.asked[0][1:], ("", "coder:1b", 16384))
        self.assertIn("Answer in Thai", self.asked[0][0])
        self.ask(text="ต่อ")
        self.idle()
        self.assertEqual(self.asked[1][1], "ses_9")
        self.mode("chat")
        self.assertFalse(self.backend.state["can_undo"])
        self.mode("code")           # still there
        (self.project / "b.py").write_bytes(b"")
        self.click("undoButton")
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 1\n")
        self.assertFalse((self.project / "made.txt").exists())
        self.assertFalse(self.backend.state["can_undo"])
        (self.project / "b.py").unlink()

    def test_stopped_code_can_be_taken_back(self):
        def work(question, root, emit, cancel):
            self.edit(question, root, emit, cancel)
            stopped = threading.Event()
            cancel.on_cancel(stopped.set)
            stopped.wait(10)
            cancel.check()
        Window.work = staticmethod(work)
        self.ask()
        self.wait(lambda: "tool" in self.roles())
        self.backend.stop()
        self.idle()
        self.assertEqual(self.backend.state["undo_count"], 2)
        self.backend.undoTask()
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 1\n")

    def test_broken_code_is_told(self):
        Window.work = staticmethod(lambda question, root, emit, cancel: (root / "a.py").write_bytes(b"print(nothing)\n") and "เสร็จสมบูรณ์")
        self.ask()
        self.idle()
        self.assertIn("ยังมีจุดที่พัง", self.backend.state["status"])
        self.assertIn("'nothing' is not defined", self.backend.messages.rows[-2]["detail"])
        self.assertEqual(self.said(), ["work_error"])

    def test_night(self):
        def work(question, root, emit, cancel):
            if "You plan the work" in question:
                return "STEP: เพิ่ม two | CHECK: ได้ 2\nSTEP: เพิ่ม three | CHECK: ได้ 3\nSTEP: ไม่เอา | CHECK: -"
            if "<step>\nเพิ่ม two" in question:
                hold.wait(10)
            (root / ("made%d.py" % len(self.asked))).write_text("x = 1\n")
        hold = threading.Event()
        self.addCleanup(hold.set)
        Window.work = staticmethod(work)
        self.click("mode_night")
        self.assertFalse(self.backend.startNight())
        self.assertFalse(self.backend.makePlan(" "))
        self.assertFalse(self.backend.send("x"))
        self.item("goalText").setProperty("text", "นับเลขได้")
        self.backend._update(status="อย่างอื่นเปลี่ยน")
        self.assertEqual(self.item("goalText").property("text"), "นับเลขได้")
        self.click("planButton")
        self.idle()
        self.assertEqual([step["text"] for step in self.backend.state["steps"]], ["เพิ่ม two", "เพิ่ม three", "ไม่เอา"])
        for index in (2,):
            self.backend.removeStep(self.backend.state["steps"][index]["id"])
        self.assertEqual(len(self.asked), 1)        # nothing starts by itself
        self.click("startButton")
        self.assertEqual(self.backend.state["night"], "on")
        self.wait(lambda: self.backend.state["steps"][0]["state"] == "doing" and len(self.asked) == 2)
        self.item("stepText").setProperty("text", "งานเพิ่ม")
        self.click("stepAdd")
        self.click("startButton")       # says "stop after this step" now
        self.assertEqual(self.backend.state["night"], "ending")
        hold.set()
        self.idle()
        self.assertEqual([step["state"] for step in self.backend.state["steps"]], ["done", "waiting", "waiting"])
        self.assertIn("เสร็จ 1 จาก 3", self.item("nightNote").property("text"))
        self.click("startButton")
        self.idle()
        self.assertEqual([step["state"] for step in self.backend.state["steps"]], ["done"] * 3)
        self.assertEqual(self.said()[-1], "work_done")
        self.assertIn("สรุป: เสร็จ 3 จาก 3", "".join(row["text"] for row in self.backend.messages.rows))
        self.assertFalse(self.backend.startNight())
        self.backend._open_project(str(self.project))       # as after a restart
        self.backend._show_mode()
        self.assertEqual((self.backend.state["goal"], len(self.backend.state["steps"])), ("นับเลขได้", 3))
        for path in self.project.glob("made*.py"):
            path.unlink()

    def test_night_thinks_of_more(self):
        def work(question, root, emit, cancel):
            if "think for yourself" in question:
                return "STEP: เพิ่มอย่างใหม่ | CHECK: ได้"
            (root / ("made%d.py" % len(self.asked))).write_text("x = 1\n")
            if "<step>\nเพิ่มอย่างใหม่" in question:
                self.backend._night.finish()
        Window.work = staticmethod(work)
        self.mode("night")
        self.backend._plan.start("เป้าหมาย", [("งานแรก", "")])
        self.backend._show_steps()
        self.item("goOnSwitch").setProperty("checked", True)
        self.item("goOnSwitch").toggled.emit()
        try:
            self.click("startButton")
            self.idle()
            self.assertEqual([(step["own"], step["state"]) for step in self.backend.state["steps"]], [(False, "done"), (True, "done")])
            self.assertIn("คิดงานต่อ", self.item("startButton").property("label"))      # may be started again
        finally:
            self.backend.setSetting("go_on", False)
            self.backend._plan.start("", [])
            self.backend._show_steps()
            for path in self.project.glob("made*.py"):
                path.unlink()

    def test_push_switch(self):
        self.mode("night")
        self.assertFalse(self.item("pushSwitch").property("checked"))
        self.item("pushSwitch").setProperty("checked", True)
        self.item("pushSwitch").toggled.emit()
        try:
            self.assertTrue(self.backend._worker_for_the_night().push_first)
        finally:
            self.backend.setSetting("push_first", False)

    def test_helper_model(self):
        self.mode("night")
        self.assertEqual(self.backend.state["helper"], "")      # the usual one is not on this PC
        models = self.backend._models
        big = {**next(model for model in models if model["name"] == "coder:1b"), "name": "gemma4:12b"}
        try:
            self.backend._models = models + [big]
            self.backend._show_model()
            self.assertEqual((self.backend.state["model"], self.backend.state["helper"]), ("coder:1b", "gemma4:12b"))
            self.assertEqual(self.backend._worker_for_the_night().helper, "gemma4:12b")
            self.item("helperBox").picked.emit("")
            self.assertEqual((self.backend.state["helper"], self.store.settings["helper"]), ("", "off"))
            self.item("helperBox").picked.emit("gemma4:12b")
            self.assertEqual(self.backend.state["helper"], "gemma4:12b")
            self.mode("code")
            self.assertEqual(self.backend.state["helper"], "")
        finally:
            self.store.set("helper", "")
            self.backend._models = models
            self.backend._show_model()

    def test_opencode_is_asked_for_first(self):
        with mock.patch.object(opencode, "program", return_value=None):
            self.backend.refreshOpencode()
            self.assertFalse(self.backend.send("แก้"))
            self.assertIn("ดาวน์โหลด opencode", self.backend.state["status"])
            with mock.patch.object(opencode, "download", side_effect=OSError("no net")):
                self.click("opencodeGet")
                self.wait(lambda: self.backend.state["opencode_note"])
        self.backend.refreshOpencode()
        self.assertEqual(self.backend.state["opencode"], "ready")
        self.backend._update(opencode_note="")

    def test_commands_of_the_project(self):
        self.mode("night")
        self.item("startCommand").setProperty("text", "python x.py")
        self.item("startCommand").editingFinished.emit()
        self.assertEqual(self.backend.state["start_command"], "python x.py")
        self.mode("code")
        self.mode("night")
        self.assertEqual(self.item("startCommand").property("text"), "python x.py")
        self.backend.setStart("")

    # ----- files -----

    def test_editor_save_and_unsaved_text(self):
        self.backend.openFile("a.py")
        area = self.item("editorArea")
        self.assertFalse(self.backend.state["dirty"])
        area.setProperty("text", "x = 7\n")
        self.assertTrue(self.backend.state["dirty"])
        self.assertFalse(self.backend.send("แก้"))      # the AI would not see it
        (self.project / "a.py").write_bytes(b"x = 9\n")
        self.backend.saveFile("x = 7\n")
        self.assertIn("บันทึกไม่ได้", self.backend.state["file_error"])
        self.backend.openFile("a.py")
        self.backend.saveFile("x = 6\n")
        self.assertEqual((self.project / "a.py").read_bytes(), b"x = 6\n")

    def test_rules_button(self):
        try:
            self.backend.openRules()
            self.assertEqual((self.backend.state["file"], self.backend.state["rules"]), ("CODEX.md", "CODEX.md"))
            self.ask()
            self.idle()
            self.assertIn("Follow the rules in CODEX.md", self.asked[0][0])
            (self.project / "CODEX.md").write_text("mine", encoding="utf-8")
            self.backend.openRules()
            self.assertEqual(self.item("editorArea").property("text"), "mine")     # never overwritten
        finally:
            (self.project / "CODEX.md").unlink()
            self.backend.refreshProject()

    def test_work_log(self):
        self.ask(text="งานในบันทึก")
        self.idle()
        self.backend.openLog()
        self.assertIn("งานในบันทึก", self.item("editorArea").property("text"))
        before = (self.project / self.backend.state["log_file"]).read_bytes()
        self.backend.setLog(False)
        try:
            self.ask()
            self.idle()
            self.assertEqual((self.project / self.backend.state["log_file"]).read_bytes(), before)
        finally:
            self.backend.setLog(True)

    def test_right_mouse_button(self):
        from PySide6.QtGui import QGuiApplication
        clipboard = QGuiApplication.clipboard()
        self.backend.copyPath("a.py")
        self.assertEqual(Path(clipboard.text()), self.project / "a.py")
        with mock.patch("codex_offline.ui.part_pictures.popen") as started:
            self.backend.showInExplorer("src")
            self.assertIn('/select,"%s"' % (self.project / "src"), started.call_args.args[0])
            started.reset_mock()
            for bad in ("../data/settings.json", "missing.py", "C:/Windows/notepad.exe"):
                self.backend.showInExplorer(bad)
            self.backend.showPicture(str(self.project / "a.py"))
            started.assert_not_called()
        self.assertEqual(Path(clipboard.text()), self.project / "a.py")

    def test_folders_open_and_close(self):
        (self.project / "src" / "b.py").write_text("")
        self.backend.toggleFolder("src")
        self.assertIn("src/b.py", [row["path"] for row in self.backend.files.rows])
        self.backend.toggleFolder("src")
        self.assertNotIn("src/b.py", [row["path"] for row in self.backend.files.rows])

    # ----- chat: web and pictures -----

    def test_web(self):
        self.mode("chat")
        page = ("https://news.example/a", "text/html", b"<title>T</title><p>Body</p>")
        with mock.patch.object(web, "mwmbl", return_value=[("Weather news", "https://news.example/a", "x")]), mock.patch.object(web, "wikipedia", return_value=[]), \
                mock.patch.object(web, "hackernews", return_value=[]), mock.patch.object(web, "fetch", return_value=page) as fetch:
            self.ask({"text": "no net"})
            self.idle()
            self.assertEqual([tool["function"]["name"] for tool in self.fake.requests[-1]["tools"]], ["create_image"])
            self.backend.setSetting("web", True)
            try:
                self.ask({"calls": [call("web_search", query="weather")]}, {"text": "[News](https://news.example/a)"})
                self.idle()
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
        with mock.patch("PySide6.QtGui.QDesktopServices.openUrl") as opened:
            for bad in ("file:///c:/windows/notepad.exe", "javascript:x", "ms-settings:"):
                self.backend.openLink(bad)
            opened.assert_not_called()
            self.backend.openLink("https://example.com/")
            opened.assert_called_once()

    def test_web_while_coding(self):
        self.assertTrue(self.backend.state["web"])      # always there, until the user turns it off
        self.ask(text="ดู https://docs.example/x")
        self.idle()
        self.assertIn("https://docs.example/x", self.lent.known)
        self.item("webSwitch").setProperty("checked", False)
        self.item("webSwitch").toggled.emit()
        try:
            self.ask()
            self.idle()
            self.assertIsNone(self.lent)
            self.mode("night")
            self.assertFalse(self.backend.state["web"])
            self.assertIsNone(self.backend._worker_for_the_night().web)
            self.mode("chat")
            self.assertFalse(self.store.settings["web"])
        finally:
            self.mode("code")
            self.backend.setSetting("web", True)
        self.mode("chat")
        self.assertFalse(self.backend.state["web"])      # the chat has its own switch
        self.mode("night")
        self.assertIn("https://goal.example", self.backend._worker_for_the_night("ตาม https://goal.example").web.known)

    def test_without_rules(self):
        switch = self.item("freeSwitch")
        self.assertFalse(switch.property("checked"))        # only the user turns it on
        self.ask()
        self.idle()
        self.assertFalse(self.free or self.item("freeButton").property("visible"))
        switch.setProperty("checked", True)
        switch.toggled.emit()
        try:
            self.assertTrue(Store(self.store.folder).settings["free"])
            self.assertTrue(self.item("freeButton").property("visible"))
            self.ask()
            self.backend.setSetting("free", False)      # not while it works
            self.idle()
            self.assertTrue(self.free and self.backend.state["free"])
            self.mode("night")
            self.assertTrue(self.backend._worker_for_the_night().free)
        finally:
            self.backend.setSetting("free", False)

    def test_making_pictures(self):
        from PySide6.QtGui import QImage
        self.mode("chat")
        made = []

        def draw(prompt, shape, target, cancel, show):
            made.append((prompt, shape))
            show(3)
            target.parent.mkdir(parents=True, exist_ok=True)
            QImage(64, 48, QImage.Format.Format_RGB32).save(str(target))
        with mock.patch.object(images, "draw", draw), mock.patch.object(self.backend, "picture_folder", return_value=self.project.parent / "รูป #1"):
            self.ask({"calls": [call("create_image", prompt="an orange cat", shape="Wide")]}, {"text": "วาดแล้ว"}, text="วาดแมว")
            self.idle()
            self.assertEqual((made, self.roles()), ([("an orange cat", "wide")], ["user", "picture", "assistant"]))
            self.backend.newChat()
            self.ask({"text": '{ "action": "create_image", "action_input": "{ "prompt": "a dog", "shape": "tall" }" } จัดไปครับ วาดแล้ว'}, {"text": "นี่ครับ"}, text="วาดหมา")
            self.idle()
            self.assertEqual((made.pop(), self.roles()), (("a dog", "tall"), ["user", "assistant", "picture", "assistant"]))
            self.assertEqual([row["text"] for row in self.backend.messages.rows if row["role"] == "assistant"], ["", "นี่ครับ"])
            self.assertEqual(self.fake.requests[-1]["messages"][-1]["role"], "tool")
            self.backend.newChat()
            self.ask({"calls": [call("create_image", prompt="an orange cat", shape="Wide")]}, {"text": "วาดแล้ว"}, text="วาดแมว")
            self.idle()
            made.pop()
            unloaded = [request for request in self.fake.requests if request.get("keep_alive") == 0]
            self.assertTrue(unloaded)       # the chat model makes room first
            self.wait(lambda: (shown := self.inside(self.window.contentItem(), "picture")) is not None and shown.property("paintedWidth") > 0)
            path, saved = self.backend.messages.rows[1]["detail"], self.backend.state["session"]
            with mock.patch("os.startfile", create=True) as opened:
                self.backend.openPicture("C:/Windows/notepad.exe")
                self.backend.openPicture(str(self.project / "a.py"))
                opened.assert_not_called()
                self.backend.openPicture(path)
                opened.assert_called_once()
            self.backend.newChat()
            self.backend.openSession(saved)
            self.assertIn("picture", self.roles())
            self.ask({"calls": [call("create_image", prompt="cat %d" % number) for number in range(5)]}, {"text": "พอ"})
            self.idle()
            self.assertEqual(len(made), 5)      # one, and four for the second question
        try:
            Window.need = 24_000_000
            self.backend.refreshDraw()
            self.assertEqual((self.backend.state["draw"], self.backend.state["draw_size"]), ("missing", "24 MB"))
            self.ask({"text": "ยังวาดไม่ได้"})
            self.idle()
            self.assertNotIn("tools", self.fake.requests[-1])
            with mock.patch.object(images, "download", side_effect=OSError("no net")):
                self.item("imageGet").clicked.emit()
                self.assertEqual(self.backend.state["draw"], "loading")
                self.wait(lambda: self.backend.state["draw_note"])
            self.assertEqual(self.backend.state["draw"], "missing")
        finally:
            Window.need = 0
            self.backend.refreshDraw()
            self.backend._update(draw_note="")

    def test_picture(self):
        from PySide6.QtGui import QImage
        self.mode("chat")
        picture = QImage(2000, 100, QImage.Format.Format_RGB32)
        picture.fill(0xFF0000)
        self.assertTrue(picture.save(str(self.project / "p.png")))
        self.backend.attachImage(QUrl.fromLocalFile(str(self.project / "p.png")))
        self.assertEqual(QImage(self.backend.state["images"][0]).width(), 1280)
        self.backend.setSetting("model", "plain:1b")
        self.assertFalse(self.backend.send("ดูรูป"))
        self.backend.setSetting("model", "coder:1b")
        self.ask({"text": "สีแดง"})
        self.idle()
        self.assertEqual(len(self.fake.requests[-1]["messages"][-1]["images"]), 1)
        self.assertEqual(self.backend.state["images"], [])
        self.assertIn("แนบรูป 1", self.backend.messages.rows[0]["text"])

    # ----- the app itself -----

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
        with mock.patch("PySide6.QtGui.QDesktopServices.openUrl") as opened:
            button.clicked.emit()
            self.assertEqual(opened.call_args.args[0].toString(), update.PAGE + "/tag/v99.0.0")
        self.backend._update(update="", update_note="")
        self.item("settingsPanel").setProperty("visible", False)

    def test_tray(self):
        from PySide6.QtGui import QGuiApplication
        from codex_offline.ui import tray as module
        with mock.patch.object(module.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True), mock.patch.object(module.QSystemTrayIcon, "showMessage") as told, \
                mock.patch("PySide6.QtGui.QGuiApplication.quit") as leave:
            tray = module.Tray(self.backend, self.window)
            try:
                self.window.close()
                self.assertFalse(self.window.isVisible())
                leave.assert_not_called()
                told.assert_called_once()
                self.assertTrue(self.backend.send("แก้"))
                tray.refresh()
                self.assertTrue(tray._stop.isEnabled())
                self.assertFalse(tray._new.isEnabled())
                self.idle()
                self.assertEqual(told.call_args.args[0], "AI ทำงานเสร็จแล้ว")
                tray._switches["web_toggle"].trigger()
                self.assertFalse(self.backend.state["web"])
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
            self.assertTrue(self.backend.state["web"])
            self.backend.setCapturing(False)
            listener.set.return_value = {"web_toggle"}
            self.backend._register_keys()
            self.assertEqual(self.backend.state["keys_refused"], ["web_toggle"])
            listener.set.return_value = set()
            self.backend._on_key("web_toggle")
            self.assertFalse(self.backend.state["web"])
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

    def test_ollama_address_and_notices(self):
        self.backend.setOllamaUrl("http://example.com:11434")
        self.assertTrue(self.backend.state["url_note"])
        self.assertEqual(self.store.settings["url"], self.fake.url)
        self.store.settings["url"] = "http://127.0.0.1:9"
        try:
            self.backend.refreshModels()
            self.wait(lambda: not self.backend.state["online"])
        finally:
            self.backend.setOllamaUrl(self.fake.url.replace("http://", "") + "/")
        self.assertEqual((self.backend.state["url"], self.backend.state["url_note"]), (self.fake.url, ""))
        self.wait(lambda: self.backend.state["online"])
        self.assertEqual(self.said(), ["ollama_lost", "ollama_ready"])

    def test_tts_switches(self):
        state = lambda: (self.backend.state["tts_on"], self.backend.state["tts_mic"])
        self.backend.setTts("", True, False)
        self.assertEqual(state(), (["work", "ollama", "app"], []))
        self.assertIn("3/3", self.item("ttsButton").property("label"))
        with mock.patch("codex_offline.ui.part_app.find_cable", return_value=None):
            self.backend.setTts("app", True, True)
        self.backend.setTts("work", False, False)
        self.assertEqual(state(), (["ollama", "app"], ["app"]))
        self.assertIn("VB-CABLE", self.backend.state["tts_note"] or "VB-CABLE")
        saved = Store(self.store.folder).settings
        self.assertEqual((saved["tts_off"], saved["tts_mic"]), (["work"], ["app"]))
        self.backend.setTts("", False, True)
        self.assertEqual(state()[1], [])

    def test_admin_switch(self):
        switch = self.item("adminSwitch")

        def toggle(on, allowed=True):
            with mock.patch("codex_offline.ui.part_app.start_as_admin", return_value=allowed) as start, \
                    mock.patch("PySide6.QtGui.QGuiApplication.quit") as leave:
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
