"""Everything QML talks to: chat, project files, editor, settings.

Worker threads never touch QML. They add events to one ordered queue that the
GUI thread empties a few times per second, so streamed text stays cheap.
"""
import logging
import shutil
import subprocess
import sys
import threading
from collections import deque

from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from .. import __version__
from ..core.agent import Agent
from ..core.elevation import is_admin, start_as_admin
from ..core.ollama import CancelToken, Cancelled, OllamaClient, OllamaError, OllamaUnavailable
from ..core.process import NO_WINDOW, popen
from ..core.project import create_rules, rules_file, suggest_test
from ..core.remote import PORT, Pairing, RemoteServer, own_addresses
from ..core.store import Store, new_session
from ..core.voice import SYSTEMS, Voice, find_cable
from ..core.workspace import ToolError, Workspace
from .models import RowsModel
from .text import Highlighter, segments

log = logging.getLogger("codex")
CONTEXT_SIZES = (8192, 16384, 32768, 65536, 131072)
PREFERRED_MODELS = ("qwen3.5:4b",)
OFFLINE = "ติดต่อ Ollama ไม่ได้ กด \"เปิด Ollama\" หรือเปิดโปรแกรม Ollama เอง"


class Backend(QObject):
    stateChanged = Signal()
    editorLoaded = Signal(str)      # new text for the editor
    _wake = Signal()

    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.store = store or Store()
        self._messages = RowsModel(["role", "text", "segments", "thinking", "ok", "detail"], self)
        self._files = RowsModel(["name", "path", "depth", "folder", "open"], self)
        self._sessions = RowsModel(["id", "title", "updated"], self)
        self._events, self._cancel, self._worker, self._answer = deque(), None, None, None
        self._timer = QTimer(self, singleShot=True, interval=50)
        self._timer.timeout.connect(self._drain)
        self._wake.connect(self._schedule, Qt.ConnectionType.QueuedConnection)
        self.workspace, self.session, self._loaded, self._models = None, None, None, []
        self._expanded = set()
        settings = self.store.settings
        self.voice = Voice(lambda system: system not in settings["tts_off"], lambda system: system in settings["tts_mic"])
        self._reached = None    # was Ollama there at the last look?
        self._state = {
            "version": __version__, "busy": False, "status": "", "stats": "", "online": False, "models": [],
            "model": settings["model"], "num_ctx": settings["num_ctx"], "think": settings["think"],
            "auto_edit": settings["auto_edit"], "run_as_admin": settings["run_as_admin"],
            "is_admin": is_admin(), "tts_on": self._tts_on(), "tts_mic": settings["tts_mic"], "tts_note": "",
            "contexts": list(CONTEXT_SIZES), "can_think": False,
            "workspace": "", "workspace_name": "", "session": "", "permission": None, "can_undo": False,
            "file": "", "file_error": "", "dirty": False,
            "plan": None, "rules": "", "test_command": "", "test_on": False, "test_suggestion": "",
            "remote_on": False, "remote_urls": [], "remote_note": "", "remote_code": "", "remote_phones": 0,
        }
        self._remote, self._asked = None, 0
        self.pairing = Pairing([phone for phone in settings["remote_phones"] if isinstance(phone, str)],
                               lambda: self._post("phones"))
        self._show_phones()
        if settings["workspace"]:
            self._open_workspace(settings["workspace"])

    # ----- state -----

    def _get_state(self):
        return self._state

    state = Property("QVariantMap", _get_state, notify=stateChanged)
    messages = Property(QObject, lambda self: self._messages, constant=True)
    files = Property(QObject, lambda self: self._files, constant=True)
    sessions = Property(QObject, lambda self: self._sessions, constant=True)

    def _update(self, **values):
        if any(self._state.get(key) != value for key, value in values.items()):
            self._state = {**self._state, **values}
            self.stateChanged.emit()

    def _post(self, kind, value=None):
        """Any thread."""
        self._events.append((kind, value))
        self._wake.emit()

    def _schedule(self):
        if not self._timer.isActive():
            self._timer.start()

    def _drain(self):
        # Join streamed pieces first: one redraw for many tokens.
        merged = []
        while self._events:
            kind, value = self._events.popleft()
            if merged and kind in ("text", "thinking") and merged[-1][0] == kind:
                merged[-1][1] += value
            else:
                merged.append([kind, value])
        for kind, value in merged:
            try:
                getattr(self, "_on_" + kind)(value)
            except Exception:
                log.exception("UI event %s failed", kind)

    def _background(self, work, done):
        """Run ``work`` on a thread; ``done(result, error)`` in the GUI."""
        def task():
            try:
                result, error = work(), None
            except Exception as failure:
                result, error = None, failure
            self._post("call", lambda: done(result, error))
        threading.Thread(target=task, daemon=True).start()

    def _on_call(self, callback):
        callback()

    # ----- Ollama -----

    @Slot()
    def refreshModels(self):
        def done(models, error):
            before, self._reached = self._reached, error is None
            if error is not None:
                if before is not False:
                    self.voice.say("ollama_lost")
                self._update(online=False, models=[], status=OFFLINE if isinstance(error, OllamaUnavailable) else str(error))
                return
            if before is False:
                self.voice.say("ollama_ready")
            self._models = models
            names = [model["name"] for model in models]
            current = self._state["model"]
            if names and current not in names:
                current = next((name for name in PREFERRED_MODELS if name in names), names[0])
                self.setSetting("model", current)
            self._update(online=True, models=names, can_think=self._ability("thinking"),
                         status="" if names else "Ollama ยังไม่มีโมเดล ต้องโหลดไว้ก่อน เช่น ollama pull qwen3.5:4b")

        self._background(lambda: OllamaClient(self.store.settings["url"]).models(), done)

    def _ability(self, name):
        return any(m["name"] == self._state["model"] and m[name] for m in self._models)

    @Slot()
    def startOllama(self):
        program = shutil.which("ollama")
        if not program:
            self._update(status="ไม่พบ Ollama ในเครื่อง ติดตั้งจาก ollama.com ก่อน")
            return
        try:
            popen([program, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL, **NO_WINDOW)
        except OSError as error:
            self._update(status="เปิด Ollama ไม่ได้: %s" % error)
            return
        self._update(status="กำลังเปิด Ollama...")
        QTimer.singleShot(3000, self, self.refreshModels)

    @Slot(str, "QVariant")
    def setSetting(self, key, value):
        if key == "num_ctx":
            value = int(value)
        elif key in ("think", "auto_edit"):
            value = bool(value)
        elif key != "model" or not value:
            return
        self.store.set(key, value)
        self._update(**{key: value})
        if key == "model":
            self._update(can_think=self._ability("thinking"))

    @Slot(bool)
    def setRunAsAdmin(self, wanted):
        """Turning it on restarts the app at once; turning it off counts from the next start."""
        if self._state["busy"] or self._state["dirty"]:
            return
        self.store.set("run_as_admin", wanted)  # before the new copy reads it
        if wanted and not self._state["is_admin"]:
            if start_as_admin(sys.argv[1:]):
                QGuiApplication.quit()
                return
            self.store.set("run_as_admin", False)
            self.voice.say("app_refused")
            self._update(status="ไม่ได้รับสิทธิ์ admin โปรแกรมทำงานแบบปกติต่อ")
            return
        self._update(run_as_admin=wanted, status="" if wanted or not self._state["is_admin"] else
                     "ปิดแล้ว จะกลับเป็นสิทธิ์ปกติเมื่อเปิดโปรแกรมครั้งหน้า")

    # ----- System TTS -----

    # Constant, so the rows are not made anew at every change.
    ttsSystems = Property("QVariantList", lambda self: [{"key": key, "title": title} for key, title in SYSTEMS.items()],
                          constant=True)

    def _tts_on(self):
        return [key for key in SYSTEMS if key not in self.store.settings["tts_off"]]

    @Slot(str, bool, bool)
    def setTts(self, system, on, to_mic):
        """One system, or all of them for ""; ``to_mic`` is the second switch."""
        systems = set(SYSTEMS) if not system else {system} & set(SYSTEMS)
        name = "tts_mic" if to_mic else "tts_off"
        listed = set(self.store.settings[name]) & set(SYSTEMS)
        listed = listed | systems if on == to_mic else listed - systems
        self.store.set(name, sorted(listed))
        missing = to_mic and on and find_cable() is None
        self._update(tts_on=self._tts_on(), tts_mic=self.store.settings["tts_mic"],
                     tts_note="ไม่พบ VB-CABLE (CABLE Input) ในเครื่องนี้ จะได้ยินแค่ออกลำโพง" if missing else "")

    # ----- phone in the home network -----

    def _show_phones(self):
        self._update(remote_code=self.pairing.code, remote_phones=len(self.pairing.phones))

    def _on_phones(self, _value):
        if self.store.settings["remote_phones"] != self.pairing.phones:
            self.store.set("remote_phones", list(self.pairing.phones))
        self._show_phones()

    @Slot(bool)
    def setRemote(self, on):
        if on and self._remote is None:
            try:
                self._remote = RemoteServer(self.pairing, lambda: self._in_gui(self._remote_state),
                                            lambda data: self._in_gui(lambda: self._remote_act(data)))
            except OSError as error:
                log.warning("Remote could not start: %s", error)
                self._update(remote_note="เปิดไม่ได้ พอร์ต %d อาจถูกโปรแกรมอื่นใช้อยู่ หรือเปิดโปรแกรมนี้ซ้อนกันสองหน้าต่าง" % PORT)
                return
        elif not on and self._remote is not None:
            self._remote.close()
            self._remote = None
        self.store.set("remote", on)
        self._update(remote_on=on)
        self._show_addresses()

    def _show_addresses(self):
        urls = ["http://%s:%d" % (address, self._remote.port) for address in own_addresses()] if self._remote else []
        self._update(remote_urls=urls, remote_note="ไม่พบ Wi-Fi หรือสายแลนในบ้าน ต่อเครือข่ายก่อน" if self._remote and not urls else "")

    @Slot(bool)
    def remotePairing(self, open_):
        self.pairing.open = open_
        if open_ and self._remote is not None:
            self._show_addresses()

    @Slot()
    def forgetPhones(self):
        self.pairing.forget()

    def _in_gui(self, work):
        """From a server thread: run ``work`` where the rest of the app lives and wait for it."""
        done, box = threading.Event(), {}

        def run():
            try:
                box["value"] = work()
            finally:
                done.set()
        self._post("call", run)
        if not done.wait(10):
            raise TimeoutError("The window did not answer")
        return box["value"]

    def _remote_state(self):
        state, rows = self._state, self._messages.rows
        return {
            "project": state["workspace_name"], "model": state["model"], "busy": state["busy"], "status": state["status"],
            "admin": state["is_admin"], "plan": state["plan"], "permission": state["permission"], "session": state["session"],
            "chats": [{"id": row["id"], "title": row["title"]} for row in self._sessions.rows[:30]],
            "answers": sum(row["role"] in ("assistant", "notice") for row in rows),
            "rows": [{"role": row["role"], "text": "" if row["role"] == "assistant" else row["text"], "ok": row["ok"],
                      "detail": row["detail"][:4000],
                      # The page shows plain text, so the protection for Markdown is taken off again.
                      "segments": [part if part["code"] else {**part, "body": part["body"].replace("&lt;", "<")}
                                   for part in row["segments"]]} for row in rows[-80:]],
        }

    def _remote_act(self, data):
        """What a paired phone may do. Settings, folders and files stay on the PC."""
        what, state = data.get("do"), self._state
        if what == "send" and isinstance(data.get("text"), str):
            return self.send(data["text"])
        if what == "answer" and isinstance(data.get("allowed"), bool):
            # Only the question the phone really shows, never a newer one.
            if not state["permission"] or state["permission"]["id"] != data.get("id"):
                return False
            self.answer(data["allowed"])
            return True
        if what == "stop":
            self.stop()
        elif what == "new":
            self.newChat()
        elif what == "open" and data.get("id") in [row["id"] for row in self._sessions.rows]:
            self.openSession(data["id"])
        else:
            return False
        return True

    # ----- project -----

    @Slot(QUrl)
    def pickWorkspace(self, url):
        if not self._state["busy"]:
            self._open_workspace(url.toLocalFile())

    def _open_workspace(self, path):
        try:
            self.workspace = Workspace(path)
        except (ToolError, OSError) as error:
            self._update(status=str(error))
            return
        root = str(self.workspace.root)
        self.store.set("workspace", root)
        self._expanded.clear()
        self._loaded = None
        self.editorLoaded.emit("")
        self._update(workspace=root, workspace_name=self.workspace.root.name or root, file="", file_error="",
                     dirty=False, can_undo=False, status="")
        self.refreshFiles()
        self.refreshProject()
        self._show_session(new_session(root))

    @Slot()
    def refreshProject(self):
        """Rules file and tests of this project."""
        if self.workspace is not None:
            tests = self.store.settings["tests"].get(str(self.workspace.root))
            tests = tests if isinstance(tests, dict) else {}
            self._update(rules=rules_file(self.workspace), test_command=str(tests.get("command") or ""),
                         test_on=bool(tests.get("on") and tests.get("command")), test_suggestion=suggest_test(self.workspace))

    @Slot(str, bool)
    def setTest(self, command, on):
        command = command.strip()
        if self.workspace is None or self._state["busy"]:
            return
        # A suggestion that was never turned on is not worth keeping.
        if not on and not self._state["test_command"] and command in ("", self._state["test_suggestion"]):
            return
        entry = {"command": command, "on": bool(on and command)}
        self.store.set("tests", {**self.store.settings["tests"], str(self.workspace.root): entry})
        self._update(test_command=command, test_on=entry["on"])

    @Slot()
    def openRules(self):
        if self.workspace is None:
            return
        try:
            name = create_rules(self.workspace)
        except (ToolError, OSError) as error:
            self._update(status="สร้างไฟล์กติกาไม่ได้: %s" % error)
            return
        self.refreshFiles()
        self.refreshProject()
        self.openFile(name)

    @Slot()
    def refreshFiles(self):
        rows = []

        def add(folder, depth):
            try:
                children = self.workspace.children(folder or ".")
            except ToolError:
                return
            for name, is_folder in children:
                path = folder + "/" + name if folder else name
                rows.append({"name": name, "path": path, "depth": depth, "folder": is_folder,
                             "open": path in self._expanded})
                if is_folder and path in self._expanded:
                    add(path, depth + 1)

        if self.workspace is not None:
            add("", 0)
        self._files.set_rows(rows)

    @Slot(str)
    def toggleFolder(self, path):
        self._expanded ^= {path}
        self.refreshFiles()

    # ----- editor -----

    @Slot(str)
    def openFile(self, path):
        if self.workspace is None:
            return
        try:
            self._loaded = self.workspace.load(path)
        except (ToolError, OSError) as error:
            self._loaded = None
            self.editorLoaded.emit("")
            self._update(file=path, file_error="เปิดไฟล์นี้ไม่ได้: %s" % error, dirty=False)
            return
        self._update(file=path, file_error="")
        self.editorLoaded.emit(self._loaded.text)
        self._update(dirty=False)

    @Slot()
    def closeFile(self):
        self._loaded = None
        self._update(file="", file_error="", dirty=False)

    @Slot(str)
    def editorChanged(self, text):
        self._update(dirty=self._loaded is not None and text != self._loaded.text)

    @Slot(str)
    def saveFile(self, text):
        if self._loaded is None:
            return
        try:
            self._loaded = self.workspace.save(self._state["file"], text, self._loaded)
        except (ToolError, OSError) as error:
            self._update(file_error="บันทึกไม่ได้: %s" % error)
            return
        self._update(dirty=False, file_error="")

    def _file_changed(self, path):
        self.refreshFiles()
        self._update(can_undo=self.workspace.can_undo)
        if path == self._state["file"]:
            if self._state["dirty"]:
                self._update(file_error="ไฟล์นี้ถูกแก้บนดิสก์ แต่คุณมีข้อความที่ยังไม่บันทึก กดโหลดใหม่เพื่อดูของล่าสุด")
            else:
                self.openFile(path)

    @Slot()
    def undo(self):
        if self._state["busy"] or self.workspace is None or not self.workspace.can_undo:
            return
        try:
            path = self.workspace.undo()
        except (ToolError, OSError) as error:
            self._update(status=str(error), can_undo=self.workspace.can_undo)
            return
        self._file_changed(path)
        self._add_row("tool", text="ย้อนการแก้  " + path)
        # The model must know, or it believes its change is still there.
        self.session["history"].append({"role": "user", "content": "(I undid your last change to %s.)" % path})
        self._save()

    @Slot(QObject, str)
    def highlight(self, quick_document, language):
        """Colour a QML text; the highlighter lives as long as its document."""
        document = quick_document.textDocument()
        old = document.findChild(Highlighter)
        if old is not None:
            old.set_language(language)
        else:
            Highlighter(document, language)

    @Slot(str)
    def copy(self, text):
        QGuiApplication.clipboard().setText(text)

    # ----- chats -----

    def _show_session(self, session):
        self.session = session
        self._messages.set_rows([self._row(**row) for row in session["rows"]])
        plan = session.get("plan")
        valid = isinstance(plan, dict) and isinstance(plan.get("steps"), list) and plan["steps"] and type(plan.get("current")) is int
        session["plan"] = plan if valid else None
        self._update(session=session["id"], stats="", plan=session["plan"])
        self._list_sessions()

    def _list_sessions(self):
        self._sessions.set_rows(self.store.list_sessions(str(self.workspace.root)))

    @staticmethod
    def _row(role="assistant", text="", thinking="", ok=True, detail=""):
        return {"role": role, "text": text, "thinking": thinking, "ok": ok, "detail": detail,
                "segments": segments(text) if role == "assistant" else []}

    def _add_row(self, role, **values):
        self._messages.append(self._row(role, **values))

    def _save(self):
        session = self.session
        if not session["title"]:
            first = next((row["text"] for row in self._messages.rows if row["role"] == "user"), "")
            session["title"] = " ".join(first.split())[:60]
        session["rows"] = [{key: row[key] for key in ("role", "text", "thinking", "ok", "detail")}
                           for row in self._messages.rows]
        try:
            self.store.save_session(session)
        except OSError as error:
            self._update(status="บันทึกแชทไม่ได้: %s" % error)
        self._list_sessions()

    @Slot()
    def newChat(self):
        if self.workspace is not None and not self._state["busy"]:
            self._show_session(new_session(str(self.workspace.root)))

    @Slot(str)
    def openSession(self, session_id):
        if self._state["busy"]:
            return
        session = self.store.load_session(session_id)
        if session is None:
            self._update(status="เปิดแชทนี้ไม่ได้ ไฟล์อาจเสีย")
        else:
            self._show_session(session)

    @Slot(str)
    def deleteSession(self, session_id):
        if self._state["busy"]:
            return
        self.store.delete_session(session_id)
        if self.session and self.session["id"] == session_id:
            self.newChat()
        else:
            self._list_sessions()

    # ----- asking the AI -----

    @Slot(str, result=bool)
    def send(self, question):
        question = question.strip()
        state = self._state
        if not question or state["busy"] or self.workspace is None:
            return False
        if not state["online"] or not state["model"]:
            self._update(status=OFFLINE)
            return False
        plan = self.session["plan"]
        if plan and plan["current"] > len(plan["steps"]):  # finished: a new task starts
            plan = self.session["plan"] = None
            self._update(plan=None)
        self._add_row("user", text=question)
        history = self.session["history"]
        history.append({"role": "user", "content": question})
        self._cancel = cancel = CancelToken()
        tools = self._ability("tools")
        think = state["think"] if self._ability("thinking") else None
        agent = Agent(OllamaClient(self.store.settings["url"]), self.workspace, self._post,
                      lambda request: self._ask(request, cancel),
                      plan, state["test_command"] if state["test_on"] else "")

        def work():
            status = ""
            try:
                status = agent.run(history, state["model"], state["num_ctx"], cancel, think, tools, state["auto_edit"], state["file"])
            except Cancelled:
                status = "หยุดแล้ว"
            except OllamaUnavailable:
                status = OFFLINE
            except OllamaError as error:
                status = "AI ผิดพลาด: %s" % error
            except Exception as error:
                log.exception("Agent failed")
                status = "ผิดพลาด: %s" % error
            self._post("finished", status)

        self._update(busy=True, stats="", status="กำลังคิด..." if tools else
                     "กำลังคิด... (โมเดลนี้ใช้เครื่องมือไม่ได้ จึงอ่านหรือแก้ไฟล์ให้ไม่ได้)")
        self._save()
        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()
        return True

    def _ask(self, request, cancel):
        """Worker thread: show the question and wait for the answer."""
        request["done"], request["allowed"] = threading.Event(), False
        cancel.on_cancel(request["done"].set)
        self._post("ask", request)
        request["done"].wait()
        cancel.forget(request["done"].set)
        cancel.check()
        return request["allowed"]

    def _on_ask(self, request):
        if not request["done"].is_set():
            self._answer = request
            self._asked += 1
            self._update(permission={"id": self._asked, **{key: request[key] for key in ("kind", "title", "target", "diff")}},
                         status="รอคุณอนุญาต")
            self.voice.say("ask_command" if request["kind"] == "command" else "ask_edit")

    @Slot(bool)
    def answer(self, allowed):
        request, self._answer = self._answer, None
        if request is not None:
            self._update(permission=None, status="กำลังทำงาน...")
            request["allowed"] = allowed
            request["done"].set()

    @Slot()
    def stop(self):
        if self._cancel is not None and self._state["busy"]:
            self._answer = None
            self._update(permission=None, status="กำลังหยุด...")
            self._cancel.set()

    def _stream(self, key, piece):
        rows = self._messages.rows
        if not rows or rows[-1]["role"] != "assistant":
            self._add_row("assistant")
        number = len(rows) - 1
        values = {key: rows[number][key] + piece}
        if key == "text":
            values["segments"] = segments(values["text"])
        self._messages.change(number, **values)

    def _on_text(self, piece):
        self._stream("text", piece)

    def _on_thinking(self, piece):
        self._stream("thinking", piece)

    def _on_tool(self, row):
        self._add_row("tool", **row)

    def _on_plan(self, plan):
        self.session["plan"] = plan
        self._update(plan=plan)

    def _on_notice(self, text):
        self._add_row("notice", text=text)

    def _on_changed(self, path):
        self._file_changed(path)

    def _on_stats(self, stats):
        count, duration = stats.get("eval_count") or 0, stats.get("eval_duration") or 0
        used = (stats.get("prompt_eval_count") or 0) + count
        speed = "%.0f โทเค็น/วินาที" % (count / duration * 1e9) if duration else ""
        self._update(stats="Context %s / %s   %s" % (format(used, ","), format(self._state["num_ctx"], ","), speed))

    def _on_finished(self, status):
        self._answer = None
        if status and status != "หยุดแล้ว":
            self._add_row("notice", text=status)
        if status != "หยุดแล้ว":  # the user who pressed Stop knows
            self.voice.say("work_error" if status else "work_done")
        self._update(busy=False, permission=None, status=status, can_undo=self.workspace.can_undo)
        self.refreshFiles()  # commands may have made files
        self._save()

    def shutdown(self):
        """Stop the worker and keep the conversation."""
        if self._remote is not None:
            self._remote.close()
        if self._state["busy"]:
            self.stop()
            self._worker.join(5)
            self._drain()
        self.voice.close()
