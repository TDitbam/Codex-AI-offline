"""Everything QML talks to: the three modes, project files, editor, settings.

chat    an ordinary chat with a model of Ollama, which can make pictures; it sees no files
code    opencode does one job in the project while the user watches
night   opencode does a whole list of steps alone, see core/night.py

Worker threads never touch QML. They add events to one ordered queue that the
GUI thread empties a few times per second, so streamed text stays cheap.

The class is put together from parts: part_app, part_project, part_chats, part_pictures and part_night.
"""
import logging
import re
import shutil
import subprocess
import threading
from collections import deque
from pathlib import Path

from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from .. import __version__
from ..core import hotkeys, opencode, update
from ..core.chat import Chat
from ..core.check import new_problems
from ..core.elevation import is_admin
from ..core.night import Broken, keep_awake
from ..core.ollama import Cancelled, CancelToken, OllamaClient, OllamaError, OllamaUnavailable, parse_url
from ..core.process import NO_WINDOW, popen
from ..core.store import Store
from ..core.voice import SYSTEMS, Voice
from ..core.web import unlock_key, Web
from ..core.workspace import ToolError
from .common import CLOUD_FIRST, CONTEXT_SIZES, HELPER, KEY_ACTIONS, LEAST_CONTEXT, MODES, NO_AGENT, OFFLINE, PREFERRED, WEB
from .models import RowsModel
from .part_app import AppPart
from .part_chats import ChatPart
from .part_night import NightPart
from .part_pictures import PicturePart
from .part_project import ProjectPart
from .text import segments

log = logging.getLogger("codex")


class Backend(QObject, AppPart, PicturePart, ProjectPart, ChatPart, NightPart):
    stateChanged = Signal()
    editorLoaded = Signal(str)      # new text for the editor
    showRequested = Signal()        # these five are for the icon beside the clock and for QML
    hideRequested = Signal()
    toggleRequested = Signal()
    settingsRequested = Signal()
    exitRequested = Signal()
    notified = Signal(str, str)
    _wake = Signal()

    # ----- state -----

    def _get_state(self):
        return self._state

    state = Property("QVariantMap", _get_state, notify=stateChanged)
    messages = Property(QObject, lambda self: self._messages, constant=True)
    files = Property(QObject, lambda self: self._files, constant=True)
    sessions = Property(QObject, lambda self: self._sessions, constant=True)
    keyActions = Property("QVariantList", lambda self: [{"key": key, "title": title} for key, title in KEY_ACTIONS.items()], constant=True)
    # Constant, so the rows are not made anew at every change.
    ttsSystems = Property("QVariantList", lambda self: [{"key": key, "title": title} for key, title in SYSTEMS.items()],
                          constant=True)

    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.store = store or Store()
        self._messages = RowsModel(["role", "text", "segments", "thinking", "ok", "detail"], self)
        self._files = RowsModel(["name", "path", "depth", "folder", "open"], self)
        self._sessions = RowsModel(["id", "title", "updated"], self)
        self._events, self._cancel, self._worker = deque(), None, None
        self._timer = QTimer(self, singleShot=True, interval=50)
        self._timer.timeout.connect(self._drain)
        self._wake.connect(self._schedule, Qt.ConnectionType.QueuedConnection)
        # ``_project`` stays while the user looks at the chat, so its changes can still be taken back.
        self.workspace, self._project, self.session, self._loaded, self._models = None, None, None, None, []
        self._plan, self._night, self._web, self._download, self._images_download = None, None, None, None, None
        self._expanded, self._update_page = set(), update.PAGE
        settings = self.store.settings
        self.voice = Voice(lambda system: system not in settings["tts_off"], lambda system: system in settings["tts_mic"])
        self._cloud = []        # names of the free models in the cloud
        self._reached = None    # was Ollama there at the last look?
        self._state = {
            "version": __version__, "mode": settings["mode"] if settings["mode"] in MODES else "chat",
            "busy": False, "status": "", "stats": "", "online": False, "models": [], "model": "", "helper": "",
            "num_ctx": settings["num_ctx"], "contexts": list(CONTEXT_SIZES), "think": settings["think"], "can_think": False, "can_see": False, "images": [],
            "free": settings["free"], "cloud": settings["cloud"], "cloud_note": "", "run_as_admin": settings["run_as_admin"], "is_admin": is_admin(),
            "tts_on": self._tts_on(), "tts_mic": settings["tts_mic"], "tts_note": "",
            "workspace": "", "project_name": Path(settings["workspace"]).name, "session": "", "can_undo": False, "undo_count": 0,
            "file": "", "file_error": "", "dirty": False, "rules": "", "log_on": False, "log_file": "",
            "web": False, "web_key": bool(settings["web_key"]),
            "opencode": "missing", "opencode_percent": 0, "opencode_note": "",      # missing | loading | ready
            "draw": "missing", "draw_percent": 0, "draw_note": "", "draw_size": "", "can_draw": False,     # as opencode
            "go_on": settings["go_on"], "push_first": settings["push_first"], "night": "off", "night_note": "", "goal": "", "steps": [], "backups": [], "start_command": "", "start_guess": "",     # off | planning | on | ending
            "ui_scale": settings["ui_scale"], "to_tray": settings["to_tray"], "notify": settings["notify"], "tray": False, "keys": {}, "keys_refused": [],
            "url": settings["url"], "url_note": "", "data_folder": str(self.store.folder),
            "update": "", "update_note": "", "update_auto": settings["update_auto"],     # "" | checking | new | latest | error
        }
        self._leaving, self._capturing = False, False
        self._listener = hotkeys.HotkeyListener(lambda name: self._post("key", name))
        self._register_keys()
        self.refreshOpencode()
        self.refreshDraw()
        if settings["workspace"]:
            self._open_project(settings["workspace"])
        self._show_mode()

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
        """Run ``work`` on a thread, which is returned; ``done(result, error)`` in the GUI."""
        def task():
            try:
                result, error = work(), None
            except Exception as failure:
                result, error = None, failure
            self._post("call", lambda: done(result, error))
        thread = threading.Thread(target=task, daemon=True)
        thread.start()
        return thread

    def _on_call(self, callback):
        callback()

    # ----- Ollama -----

    @Slot()
    def refreshModels(self):
        client = OllamaClient(self.store.settings["url"])

        def done(models, error):
            before, self._reached = self._reached, error is None
            if error is not None:
                if before is not False:
                    self.voice.say("ollama_lost")
                self._update(online=False, models=[], status=OFFLINE if isinstance(error, OllamaUnavailable) else str(error))
                if self._in_cloud():
                    self._show_model()
                return
            if before is False:
                self.voice.say("ollama_ready")
            self._models = models
            self._update(online=True, status="" if models else "Ollama ยังไม่มีโมเดล ต้องโหลดไว้ก่อน เช่น ollama pull qwen3.5:4b")
            self._show_model()

        self._background(client.models, done)
        if self._state["cloud"]:
            self.refreshCloud()

    def _in_cloud(self):
        return self._state["cloud"] and self._state["mode"] != "chat"

    @Slot()
    def refreshCloud(self):
        """Ask opencode which free models there are. Nothing of the user is sent for that."""
        def done(names, error):
            self._cloud = names or []
            self._update(cloud_note=str(error) if error is not None else "")
            self._show_model()
        self._update(cloud_note="กำลังดูรายชื่อโมเดล cloud...")
        self._background(lambda: opencode.cloud_models(self.store.folder / "opencode-models"), done)

    def _show_model(self):
        """The model of this mode: the one the user picked, else a good guess. opencode needs one that can use tools."""
        mode = self._state["mode"]
        if self._in_cloud():        # never a local one instead without a word, and never the other way round
            saved = self.store.settings["cloud_model"]
            name = saved if saved in self._cloud else next((name for name in CLOUD_FIRST if name in self._cloud), self._cloud[0] if self._cloud else "")
            self._update(models=self._cloud, model=name, can_think=False, can_see=False, can_draw=False, helper="")
            return
        sizes = {model["name"]: model["size"] for model in self._models if mode == "chat" or model["tools"] and not model["name"].startswith(NO_AGENT)}
        saved = self.store.settings[MODES[mode]]
        name = saved if saved in sizes else next((name for name in PREFERRED[mode] if name in sizes), "")
        if not name and sizes:
            name = next(iter(sizes)) if mode == "chat" else max(sizes, key=sizes.get)
        self._update(models=list(sizes), model=name)
        self._update(can_think=self._ability("thinking"), can_see=self._ability("vision"), can_draw=self._ability("tools"))
        wanted = self.store.settings["helper"] or HELPER
        self._update(helper=wanted if mode == "night" and wanted in sizes and wanted != name else "")

    def _ability(self, name):
        return any(model["name"] == self._state["model"] and model[name] for model in self._models)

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
        if key == "model":
            if value in self._state["models"] and self._in_cloud():
                self.store.set("cloud_model", value)
                self._show_model()
            elif value in self._state["models"]:
                self.store.set(MODES[self._state["mode"]], value)
                self._show_model()
            return
        if key == "helper":
            if not self._state["busy"] and not self._in_cloud() and (value == "off" or value in self._state["models"]):
                self.store.set("helper", value)
                self._show_model()
            return
        if key == "num_ctx":
            value = int(value)
        elif key == "ui_scale":
            value = min(max(int(value), 80), 250) if int(value) else 0
        elif key in ("free", "cloud") and self._state["busy"]:
            return
        elif key in ("think", "web", "free", "cloud", "go_on", "push_first", "update_auto", "to_tray", "notify"):
            value = bool(value)
        else:
            return
        self.store.set(WEB[self._state["mode"]] if key == "web" else key, value)
        self._update(**{key: value})
        if key == "cloud":
            self._cloud = []
            self._update(cloud_note="")
            self._show_model()
            if value:
                self.refreshCloud()
        if key == "go_on" and self._night is not None:
            self._night.go_on = value

    @Slot(str)
    def setOllamaUrl(self, url):
        """Only an address on this PC is taken; the same address just looks again."""
        if self._state["busy"]:
            return
        try:
            host, port = parse_url(url)
        except ValueError as error:
            self._update(url_note=str(error))
            return
        url = "http://%s:%d" % ("[%s]" % host if ":" in host else host, port)
        self.store.set("url", url)
        self._update(url=url, url_note="")
        self.refreshModels()

    @Slot()
    def openDataFolder(self):
        self.store.folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.folder)))

    # ----- asking the AI -----

    def _problem(self):
        """Why opencode cannot start now, or ""."""
        state = self._state
        return OFFLINE if not state["online"] and not self._in_cloud() else \
            "เลือกโฟลเดอร์โปรเจกต์ก่อน" if self.workspace is None else \
            "ต้องดาวน์โหลด opencode ก่อน" if state["opencode"] != "ready" else \
            state["cloud_note"] or "ยังไม่มีโมเดล cloud ให้ใช้" if not state["model"] and self._in_cloud() else \
            "ไม่มีโมเดลที่ใช้เครื่องมือได้ ลงได้ด้วย ollama pull qwen3.5:9b" if not state["model"] else \
            "บันทึกไฟล์ที่เปิดแก้อยู่ก่อน" if state["dirty"] else ""

    def _begin(self, work, **shown):
        """Run ``work(cancel)`` on the worker thread; it returns the status."""
        self._cancel = cancel = CancelToken()

        def run():
            status = ""
            try:
                status = work(cancel) or ""
            except Cancelled:
                status = "หยุดแล้ว"
            except OllamaUnavailable:
                status = OFFLINE
            except (OllamaError, ToolError, Broken) as error:
                status = str(error)
            except Exception as error:
                log.exception("Worker failed")
                status = "ผิดพลาด: %s" % error
            self._post("finished", status)
        self._update(**{"busy": True, "stats": "", "images": [], "status": "กำลังคิด...", **shown})
        self._worker = threading.Thread(target=run, daemon=True)
        self._worker.start()

    @Slot(str, result=bool)
    def send(self, question):
        question, state = question.strip(), self._state
        attached = state["images"]
        if not (question or attached) or state["busy"] or state["mode"] == "night":
            return False
        chat = state["mode"] == "chat"
        problem = self._problem() if not chat else OFFLINE if not state["online"] or not state["model"] else \
            "โมเดลนี้ดูรูปไม่ได้ เลือกโมเดลที่รองรับรูปก่อน หรือเอารูปออก" if attached and not state["can_see"] else ""
        if problem:
            self._update(status=problem)
            return False
        self._add_row("user", text=(question + "\n[แนบรูป %d รูป]" % len(attached)).strip() if attached else question)
        if chat:
            self._talk(question, attached)
        else:
            self.workspace.begin_task()
            if state["web"]:
                said = "\n".join(row["text"] for row in self._messages.rows if row["role"] == "user")
                self._web = self._new_web(said)
            self._begin(lambda cancel: self._job(question, state, cancel))
        self._save()
        return True

    def _talk(self, question, attached):
        state, history = self._state, self.session["history"]
        history.append({"role": "user", "content": question or "(ดูรูปที่แนบ)", **({"image_files": attached} if attached else {})})
        if state["web"] and self._ability("tools"):
            self._web = self._new_web("\n".join(message["content"] for message in history if message["role"] == "user"))
        client = OllamaClient(self.store.settings["url"])
        self.refreshDraw()
        draw = (lambda prompt, shape, cancel: self._draw(client, state["model"], prompt, shape, cancel)) if self._state["draw"] == "ready" and self._ability("tools") else None
        chat = Chat(client, self._post, self._web, self.session.get("summary") or "", state["can_see"], draw)
        think = state["think"] if self._ability("thinking") else None
        self._begin(lambda cancel: chat.run(history, state["model"], state["num_ctx"], cancel, think))

    def _new_web(self, said):
        """Addresses the user gave or that were found earlier in this chat may be opened."""
        return Web(unlock_key(self.store.settings["web_key"]), min(self._state["num_ctx"] // 3, 8000), said, self.session.get("urls") or () if self.session else (), self._state["mode"] != "chat")

    def _job(self, question, state, cancel):
        """Worker thread: opencode does one job in the project."""
        workspace, session = self.workspace, self.session
        # opencode reads AGENTS.md by itself.
        asked = question + ("\n\n(Follow the rules in CODEX.md.)" if (workspace.root / "CODEX.md").is_file() else "") + "\n\n(Answer in %s, in a few short lines.)" % ("Thai language (ภาษาไทย)" if re.search("[\u0e00-\u0e7f]", question) else "the language of this request")
        before = workspace.snapshot(cancel)
        try:
            if not opencode.is_cloud(state["model"]):
                OllamaClient(self.store.settings["url"]).unload(state["model"])       # a second copy of the model does not fit beside it
        except OllamaError as error:
            log.info("Could not unload the model: %s", error)
        try:
            session["opencode"], _answer, problem = opencode.run(asked, workspace.root, state["model"], max(state["num_ctx"], LEAST_CONTEXT), state["think"] and self._ability("thinking"),
                                                                 self.store.folder / "opencode", self._post, cancel, str(session.get("opencode") or ""), web=self._web, free=state["free"])
        finally:
            paths, lost = workspace.adopt(before)       # also after Stop: what was done until then can be taken back
            self._post("opencode_changed", paths)
            if lost:
                self._post("notice", "ไฟล์ใหญ่ที่เปลี่ยนไปและย้อนไม่ได้: " + ", ".join(lost[:10]))
        broken = new_problems(workspace, cancel) if paths else []
        if broken:
            self._post("tool", {"text": "ตรวจโค้ด  พบ %d จุดที่พัง" % len(broken), "ok": False, "detail": "\n".join(broken)})
        return problem or ("โค้ดที่แก้ยังมีจุดที่พัง กดที่แถวตรวจโค้ดเพื่อดูรายละเอียด" if broken else "")

    # ----- what the worker tells -----

    @Slot()
    def stop(self):
        if self._cancel is not None and self._state["busy"]:
            self._update(status="กำลังหยุด...")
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

    def _on_retract(self, _value=None):
        """The model wrote a call as text; what the call brings comes next."""
        number = len(self._messages.rows) - 1
        if number >= 0 and self._messages.rows[number]["role"] == "assistant":
            self._messages.change(number, text="", segments=[])

    def _on_thinking(self, piece):
        self._stream("thinking", piece)

    def _on_tool(self, row):
        self._add_row("tool", **row)

    def _on_summary(self, summary):
        self.session["summary"] = summary

    def _on_notice(self, text):
        self._add_row("notice", text=text)

    def _on_stats(self, stats):
        count, duration = stats.get("eval_count") or 0, stats.get("eval_duration") or 0
        used = (stats.get("prompt_eval_count") or 0) + count
        speed = "%.0f โทเค็น/วินาที" % (count / duration * 1e9) if duration else ""
        self._update(stats="Context %s / %s   %s" % (format(used, ","), format(self._state["num_ctx"], ","), speed))

    def _on_finished(self, status):
        night, stopped = self._state["night"], status == "หยุดแล้ว"
        if self._web is not None:
            self.session["urls"] = ((self.session.get("urls") or []) + self._web.found)[-300:]
            self._web = None
        if night != "off":
            if night != "planning":
                keep_awake(False)
            self._night = None
            note = status or ("แตกงานแล้ว ดูรายการ ลบข้อที่ไม่เอา แล้วกดเริ่มทำ" if night == "planning" else
                              "เสร็จ %d จาก %d ขั้น" % (sum(there == "done" for _text, there in self._plan.known()), len(self._plan.known())))
            self._update(night="off", night_note=note)
            self._show_steps()
            self.refreshProject()
        if status and not stopped:
            self._add_row("notice", text=status)
        if not stopped:  # the user who pressed Stop knows
            self.voice.say("work_error" if status else "work_done")
            self.notified.emit("AI ทำงานมีปัญหา" if status else "AI ทำงานเสร็จแล้ว", status or self._state["night_note"] if night != "off" else status or self._messages.rows[-1]["text"][:100])
        if self._state["mode"] == "code" and self._state["log_on"]:
            self._write_log(status)
        self._update(busy=False, status=status)
        self._show_undo()
        self.refreshFiles()  # commands may have made files
        self._save()

    def shutdown(self):
        """Stop the worker and keep the conversation."""
        self._listener.stop()
        self.stopDownload()
        self.stopImages()
        if self._state["busy"]:
            self.stop()
            self._worker.join(10)
            self._drain()
        self.voice.close()
