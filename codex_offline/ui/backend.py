"""Everything QML talks to: the three modes, project files, editor, settings.

chat    an ordinary chat with a model of Ollama, which can make pictures; it sees no files
code    opencode does one job in the project while the user watches
night   opencode does a whole list of steps alone, see core/night.py

Worker threads never touch QML. They add events to one ordered queue that the
GUI thread empties a few times per second, so streamed text stays cheap.
"""
import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from collections import deque
from datetime import date
from pathlib import Path

from PySide6.QtCore import Property, QObject, QStandardPaths, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage

from .. import __version__
from ..core import hotkeys, images, opencode, update, worklog
from ..core.chat import Chat
from ..core.check import new_problems
from ..core.copies import Copy
from ..core.elevation import is_admin, start_as_admin
from ..core.night import Broken, Night, Plan, keep_awake
from ..core.ollama import CancelToken, Cancelled, OllamaClient, OllamaError, OllamaUnavailable, parse_url
from ..core.process import NO_WINDOW, popen
from ..core.project import create_rules, rules_file, suggest_start, suggest_test
from ..core.store import Store, new_session
from ..core.voice import SYSTEMS, Voice, find_cable
from ..core.web import Web, lock_key, unlock_key
from ..core.workspace import ToolError, Workspace
from .models import RowsModel
from .text import Highlighter, segments

log = logging.getLogger("codex")
MODES = {"chat": "model", "code": "model_code", "night": "model_night"}      # mode: where its model is saved
WEB = {"chat": "web", "code": "web_code", "night": "web_code"}      # where the switch of the web search is saved
CONTEXT_SIZES = (8192, 16384, 32768, 65536, 131072)
LEAST_CONTEXT = 16384       # for opencode: its own instructions are long
PREFERRED = {"chat": ("qwen3.5:4b",), "code": ("qwen3.5:4b",), "night": ("qwen3.5:4b",)}
HELPER = "gemma4:12b"      # steps in when the model of the night goes wrong
MAX_ROWS = 400              # a whole night in one chat would be slow
# What keys can do everywhere.
KEY_ACTIONS = {"app_show": "แสดง / ซ่อนหน้าต่าง", "chat_new": "แชทใหม่", "ai_stop": "หยุด AI", "web_toggle": "ค้นเว็บ เปิด / ปิด",
               "tts_toggle": "เสียงแจ้งเตือน เปิด / ปิด"}
OFFLINE = "ติดต่อ Ollama ไม่ได้ กด \"เปิด Ollama\" หรือเปิดโปรแกรม Ollama เอง"


class Backend(QObject):
    stateChanged = Signal()
    editorLoaded = Signal(str)      # new text for the editor
    showRequested = Signal()        # these five are for the icon beside the clock and for QML
    hideRequested = Signal()
    toggleRequested = Signal()
    settingsRequested = Signal()
    exitRequested = Signal()
    notified = Signal(str, str)
    _wake = Signal()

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
        self._reached = None    # was Ollama there at the last look?
        self._state = {
            "version": __version__, "mode": settings["mode"] if settings["mode"] in MODES else "chat",
            "busy": False, "status": "", "stats": "", "online": False, "models": [], "model": "", "helper": "",
            "num_ctx": settings["num_ctx"], "contexts": list(CONTEXT_SIZES), "think": settings["think"], "can_think": False, "can_see": False, "images": [],
            "free": settings["free"], "run_as_admin": settings["run_as_admin"], "is_admin": is_admin(),
            "tts_on": self._tts_on(), "tts_mic": settings["tts_mic"], "tts_note": "",
            "workspace": "", "project_name": Path(settings["workspace"]).name, "session": "", "can_undo": False, "undo_count": 0,
            "file": "", "file_error": "", "dirty": False, "rules": "", "log_on": False, "log_file": "",
            "web": False, "web_key": bool(settings["web_key"]),
            "opencode": "missing", "opencode_percent": 0, "opencode_note": "",      # missing | loading | ready
            "draw": "missing", "draw_percent": 0, "draw_note": "", "draw_size": "", "can_draw": False,     # as opencode
            "go_on": settings["go_on"], "push_first": settings["push_first"], "night": "off", "night_note": "", "goal": "", "steps": [], "test_command": "", "start_command": "", "test_guess": "", "start_guess": "",     # off | planning | on | ending
            "to_tray": settings["to_tray"], "notify": settings["notify"], "tray": False, "keys": {}, "keys_refused": [],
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
        client = OllamaClient(self.store.settings["url"])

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
            self._update(online=True, status="" if models else "Ollama ยังไม่มีโมเดล ต้องโหลดไว้ก่อน เช่น ollama pull qwen3.5:4b")
            self._show_model()

        self._background(client.models, done)

    def _show_model(self):
        """The model of this mode: the one the user picked, else a good guess. opencode needs one that can use tools."""
        mode = self._state["mode"]
        sizes = {model["name"]: model["size"] for model in self._models if mode == "chat" or model["tools"]}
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
            if value in self._state["models"]:
                self.store.set(MODES[self._state["mode"]], value)
                self._show_model()
            return
        if key == "helper":
            if not self._state["busy"] and (value == "off" or value in self._state["models"]):
                self.store.set("helper", value)
                self._show_model()
            return
        if key == "num_ctx":
            value = int(value)
        elif key == "free" and self._state["busy"]:
            return
        elif key in ("think", "web", "free", "go_on", "push_first", "update_auto", "to_tray", "notify"):
            value = bool(value)
        else:
            return
        self.store.set(WEB[self._state["mode"]] if key == "web" else key, value)
        self._update(**{key: value})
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

    # ----- beside the clock -----

    def set_tray(self, there):
        self._update(tray=there)

    @Slot(result=bool)
    def hideInstead(self):
        """The window is being closed: True when it only hides and the work goes on."""
        if self._leaving or not self._state["tray"] or not self._state["to_tray"]:
            return False
        self.hideRequested.emit()
        return True

    @Slot()
    def requestExit(self):
        """Really end the app; unsaved text is asked about first."""
        self._leaving = True
        if self._state["dirty"]:
            self.showRequested.emit()
            self.exitRequested.emit()
        else:
            QGuiApplication.quit()

    @Slot()
    def stay(self):
        self._leaving = False

    @Slot()
    def closed(self):
        if self._state["tray"]:     # with the icon, Qt does not end the app by itself
            QGuiApplication.quit()

    # ----- keys that work everywhere -----

    keyActions = Property("QVariantList", lambda self: [{"key": key, "title": title} for key, title in KEY_ACTIONS.items()], constant=True)

    def _register_keys(self):
        saved = {action: hotkeys.tidy(keys) for action, keys in self.store.settings["keys"].items() if action in KEY_ACTIONS}
        keys = {action: value for action, value in saved.items() if value and not hotkeys.problem(value)}
        refused = self._listener.set({} if self._capturing else keys)
        self._update(keys=keys, **({} if self._capturing else {"keys_refused": sorted(refused)}))

    @Slot(bool)
    def setCapturing(self, on):
        """A field reads keys: release ours, so that they can be pressed there."""
        if on != self._capturing:
            self._capturing = on
            self._register_keys()

    @Slot(int, int, int, result="QVariantMap")
    def readKeys(self, key, modifiers, scan_code):
        """The pressed combination; both texts are empty while only Ctrl, Alt... is down."""
        name = hotkeys.key_name(scan_code) if scan_code else chr(key) if 0x30 <= key <= 0x5A else ""
        if not name:
            waiting = key in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_AltGr, Qt.Key.Key_Shift, Qt.Key.Key_Meta)
            return {"hotkey": "", "error": "" if waiting else "ใช้ปุ่มนี้ไม่ได้"}
        held = [text for text, flag in (("Ctrl", Qt.KeyboardModifier.ControlModifier), ("Alt", Qt.KeyboardModifier.AltModifier),
                                        ("Shift", Qt.KeyboardModifier.ShiftModifier), ("Win", Qt.KeyboardModifier.MetaModifier)) if modifiers & flag.value]
        keys = hotkeys.tidy("+".join([*held, name]))
        error = hotkeys.problem(keys)
        return {"hotkey": "" if error else keys, "error": error}

    @Slot(str, str, result=str)
    def setKey(self, action, keys):
        """Give ``action`` its keys ("" removes them). Returns "" or an error to show."""
        if action not in KEY_ACTIONS:
            return ""
        keys, saved = hotkeys.tidy(keys), dict(self._state["keys"])
        saved.pop(action, None)
        if keys:
            error = hotkeys.problem(keys)
            if not error and keys in saved.values():
                error = "ใช้กับ \"%s\" อยู่แล้ว" % KEY_ACTIONS[next(other for other, used in saved.items() if used == keys)]
            if error:
                return error
            saved[action] = keys
        self.store.set("keys", saved)
        self._register_keys()
        return ""

    def _on_key(self, action):
        if not self._capturing:
            self.run_action(action)

    def run_action(self, action):
        """From a key or from the menu beside the clock; the window may be hidden, so the result is told."""
        if action == "app_show":
            self.toggleRequested.emit()
        elif action == "chat_new":
            self.newChat()
            self.showRequested.emit()
        elif action == "ai_stop":
            self.stop()
        elif action == "web_toggle":
            if not self._state["busy"]:
                self.setSetting("web", not self._state["web"])
            self._tell_switch("ค้นเว็บ", self._state["web"])
        elif action == "tts_toggle":
            self.setTts("", not self._state["tts_on"], False)
            self._tell_switch("เสียงแจ้งเตือน", bool(self._state["tts_on"]))

    def _tell_switch(self, name, on):
        self.notified.emit("Codex AI Offline", "%s: %s" % (name, "เปิด" if on else "ปิด"))

    # ----- updates -----

    @Slot()
    def checkUpdate(self, quiet=False):
        """``quiet``: the daily look at the start, which does not complain without internet."""
        if self._state["update"] == "checking":
            return
        self._update(update="checking", update_note="กำลังถาม GitHub...")

        def done(found, error):
            if error is not None:
                log.info("Update check failed: %s", error)
                self._update(update="" if quiet else "error", update_note="" if quiet else "ตรวจไม่ได้: %s" % error)
                return
            self.store.set("update_last", date.today().isoformat())
            if found is None:
                self._update(update="latest", update_note="ยังไม่มีรุ่นที่เผยแพร่บน GitHub")
            elif update.is_newer(found[0]):
                self._update_page = found[1]
                self._update(update="new", update_note="มีรุ่นใหม่ %s ดาวน์โหลดแล้วติดตั้งทับได้ แชทและการตั้งค่ายังอยู่" % found[0])
            else:
                self._update(update="latest", update_note="เป็นรุ่นล่าสุดแล้ว (บน GitHub คือ %s)" % found[0])
        self._background(update.newest, done)

    def check_update_daily(self):
        if self.store.settings["update_auto"] and self.store.settings["update_last"] != date.today().isoformat():
            self.checkUpdate(quiet=True)

    @Slot()
    def openUpdate(self):
        QDesktopServices.openUrl(QUrl(self._update_page))

    @Slot(str)
    def setWebKey(self, key):
        """The user's own key for the search of Ollama; only Windows can read what is saved."""
        try:
            self.store.set("web_key", lock_key(key.strip()))
        except OSError as error:
            self._update(status="บันทึกคีย์ไม่ได้: %s" % error)
        self._update(web_key=bool(self.store.settings["web_key"]))

    @Slot(str)
    def openLink(self, url):
        """A link the user pressed, in the normal browser."""
        address = QUrl(url)
        if address.scheme() in ("http", "https") and address.host():
            QDesktopServices.openUrl(address)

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

    # ----- opencode -----

    @Slot()
    def refreshOpencode(self):
        if self._download is None:
            self._update(opencode="missing" if opencode.program() is None else "ready")

    @Slot()
    def downloadOpencode(self):
        if self._download is not None or self._state["opencode"] != "missing":
            return
        cancel = self._download = CancelToken()
        self._update(opencode="loading", opencode_percent=0, opencode_note="")

        def done(_result, error):
            self._download = None
            self._update(opencode_note="" if error is None or isinstance(error, Cancelled) else str(error))
            self.refreshOpencode()
        self._background(lambda: opencode.download(lambda percent: self._post("percent", percent), cancel), done)

    def _on_percent(self, percent):
        self._update(opencode_percent=percent)

    @Slot()
    def stopDownload(self):
        if self._download is not None:
            self._download.set()

    # ----- making pictures -----

    @staticmethod
    def picture_folder():
        return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)) / "Codex AI Offline"

    @Slot()
    def refreshDraw(self):
        if self._images_download is None:
            size = images.need()
            self._update(draw="missing" if size else "ready", draw_size="%.1f GB" % (size / 1e9) if size > 1e9 else "%.0f MB" % (size / 1e6))

    @Slot()
    def downloadImages(self):
        if self._images_download is not None or self._state["draw"] != "missing":
            return
        cancel = self._images_download = CancelToken()
        self._update(draw="loading", draw_percent=0, draw_note="")

        def done(_result, error):
            self._images_download = None
            self._update(draw_note="" if error is None or isinstance(error, Cancelled) else str(error))
            self.refreshDraw()
        self._background(lambda: images.download(lambda percent: self._post("draw_percent", percent), cancel), done)

    def _on_draw_percent(self, percent):
        self._update(draw_percent=percent)

    @Slot()
    def stopImages(self):
        if self._images_download is not None:
            self._images_download.set()

    def _draw(self, client, model, prompt, shape, cancel):
        """Worker thread: make one picture."""
        self._post("doing", "กำลังเตรียมสร้างภาพ...")
        try:
            client.unload(model)    # both do not fit into the memory of most graphics cards
        except OllamaError as error:
            log.info("Could not unload the model: %s", error)
        target = images.new_name(self.picture_folder())
        images.draw(prompt, shape, target, cancel, lambda step: self._post("doing", "กำลังสร้างภาพ %d/%d" % (step, images.STEPS)))
        self._post("doing", "กำลังคิด...")
        return target

    def _on_picture(self, row):
        self._add_row("picture", **row)

    @Slot(str)
    def openPicture(self, path):
        """Show one of our pictures, or the folder for ""."""
        target = Path(path) if path else self.picture_folder()
        if path and not self._is_picture(path):
            return
        try:
            if not path:
                target.mkdir(parents=True, exist_ok=True)
            os.startfile(target)
        except OSError as error:
            self._update(status="เปิดภาพไม่ได้: %s" % error)

    def _is_picture(self, path):
        """Only files that this chat shows."""
        return Path(path).suffix == ".png" and Path(path).is_file() and any(row["role"] == "picture" and row["detail"] == path for row in self._messages.rows)

    @Slot(str)
    def copyPicture(self, path):
        if self._is_picture(path):
            QGuiApplication.clipboard().setImage(QImage(path))

    @Slot(str)
    def showPicture(self, path):
        if self._is_picture(path):
            self._explore(Path(path))

    def _explore(self, full):
        """The folder in the File Explorer, with the file marked."""
        try:
            popen('explorer.exe /select,"%s"' % full)       # its own way of quoting, so no list
        except OSError as error:
            self._update(status="เปิด File Explorer ไม่ได้: %s" % error)

    def _on_opencode_changed(self, paths):
        self._show_undo()
        self.refreshFiles()
        if self._state["file"] in paths and (self.workspace.root / self._state["file"]).is_file():
            self._file_changed(self._state["file"])

    def _on_doing(self, text):
        if self._state["busy"]:
            self._update(status=text)

    # ----- modes and the project -----

    @Slot(str)
    def setMode(self, mode):
        if mode in MODES and mode != self._state["mode"] and not self._state["busy"]:
            self.store.set("mode", mode)
            self._update(mode=mode)
            self._show_mode()

    def _show_mode(self):
        """Everything the window shows for this mode, with a new chat."""
        mode = self._state["mode"]
        self.workspace = self._project
        if mode == "chat":      # an empty folder of its own: the AI sees no project
            folder = self.store.folder / "chat"
            try:
                folder.mkdir(parents=True, exist_ok=True)
                self.workspace = Workspace(folder)
            except (ToolError, OSError) as error:
                self._update(status=str(error))
                return
        self.closeFile()
        self.editorLoaded.emit("")
        self._update(workspace=str(self.workspace.root) if self.workspace else "", images=[], web=self.store.settings[WEB[mode]], status="" if self._state["online"] else self._state["status"])
        self._show_model()
        self._show_undo()
        self.refreshFiles()
        self.refreshProject()
        self._show_steps()
        self.newChat()

    @Slot(QUrl)
    def pickWorkspace(self, url):
        if not self._state["busy"] and self._open_project(url.toLocalFile()):
            if self._state["mode"] == "chat":
                self.store.set("mode", "code")
                self._update(mode="code")
            self._show_mode()

    def _open_project(self, path):
        try:
            self._project = Workspace(path)
        except (ToolError, OSError) as error:
            self._update(status=str(error))
            return False
        root = str(self._project.root)
        self._plan = Plan(self.store.folder, root)
        self.store.set("workspace", root)
        self._expanded.clear()
        self._update(project_name=self._project.root.name or root, night_note="ครั้งก่อนหยุดกลางงาน กดเริ่มทำเพื่อย้อนส่วนที่ค้างแล้วทำต่อ" if self._plan.interrupted else "")
        return True

    @Slot()
    def refreshProject(self):
        """Rules file, log and commands of this project."""
        if self._state["mode"] == "chat" or self.workspace is None:
            self._update(rules="", log_on=False, log_file="", test_command="", start_command="", test_guess="", start_guess="")
            return
        root, settings = str(self.workspace.root), self.store.settings
        tests = settings["tests"].get(root)
        self._update(rules=rules_file(self.workspace), log_on=root not in settings["log_off"], log_file=worklog.newest(self.workspace),
                     test_command=str((tests if isinstance(tests, dict) else {}).get("command") or ""), start_command=str(settings["starts"].get(root) or ""),
                     test_guess=suggest_test(self.workspace), start_guess=suggest_start(self.workspace))

    @Slot(bool)
    def setLog(self, on):
        if self._state["mode"] != "chat" and self.workspace is not None and not self._state["busy"]:
            root = str(self.workspace.root)
            off = [other for other in self.store.settings["log_off"] if other != root]
            self.store.set("log_off", off if on else off + [root])
            self._update(log_on=on)

    @Slot()
    def openLog(self):
        path = worklog.newest(self.workspace) if self.workspace is not None else ""
        if path:
            self._expanded.add(worklog.FOLDER)
            self.refreshFiles()
            self.openFile(path)

    def _write_log(self, status):
        try:
            path = worklog.append(self.workspace, self._messages.rows, status, self._state["model"])
        except (ToolError, OSError) as error:
            log.warning("Work log could not be written: %s", error)
            self._add_row("notice", text="เขียนบันทึกงานไม่ได้: %s" % error)
            return
        if path:
            self._update(log_file=path)
            if path == self._state["file"]:
                self._file_changed(path)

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

        if self.workspace is not None and self._state["mode"] != "chat":
            add("", 0)
        self._files.set_rows(rows)

    @Slot(str)
    def showInExplorer(self, path):
        full = self._inside(path)
        if full is not None:
            self._explore(full)

    @Slot(str)
    def copyPath(self, path):
        full = self._inside(path)
        if full is not None:
            self.copy(str(full))

    def _inside(self, path):
        """A file or folder of the project that is there, or None."""
        try:
            full = self.workspace.resolve(path) if self.workspace is not None else None
        except (ToolError, OSError):
            return None
        return full if full is not None and full.exists() else None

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
        self._show_undo()
        if path == self._state["file"]:
            if self._state["dirty"]:
                self._update(file_error="ไฟล์นี้ถูกแก้บนดิสก์ แต่คุณมีข้อความที่ยังไม่บันทึก กดโหลดใหม่เพื่อดูของล่าสุด")
            else:
                self.openFile(path)

    def _show_undo(self):
        there = self.workspace is not None and self._state["mode"] != "chat"
        self._update(can_undo=there and self.workspace.can_undo, undo_count=len(self.workspace.task_paths) if there else 0)

    @Slot()
    def undoTask(self):
        """Take back every change of the newest task; stops at a file that was edited since."""
        if self._state["busy"] or self._state["mode"] == "chat" or self.workspace is None or not self.workspace.can_undo:
            return
        count, back, problem = self.workspace.task_changes, [], ""
        for _change in range(count):
            try:
                back.append(self.workspace.undo())
            except (ToolError, OSError) as error:
                problem = str(error)
                break
        self._show_undo()
        self.refreshFiles()
        if self._state["file"] in back:
            self._file_changed(self._state["file"])
        self._update(status=problem)
        if back:
            self.session.pop("opencode", None)      # opencode remembers its own change as done
            self._add_row("tool", text="ย้อนการแก้  %d ไฟล์" % len(back), detail="\n".join(back))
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
        self._update(session=session["id"], stats="")
        self._list_sessions()

    def _list_sessions(self):
        self._sessions.set_rows(self.store.list_sessions(str(self.workspace.root), self._state["mode"]))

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
        if self._state["busy"]:
            return
        if self.workspace is not None:
            self._show_session(new_session(str(self.workspace.root), self._state["mode"]))
        else:
            self.session = None
            self._messages.set_rows([])
            self._sessions.set_rows([])
            self._update(session="")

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
        """Also while the AI works, but not the chat it writes in."""
        if self._state["busy"] and self.session and self.session["id"] == session_id:
            return
        self.store.delete_session(session_id)
        if self.session and self.session["id"] == session_id:
            self.newChat()
        else:
            self._list_sessions()

    # ----- pictures for the chat -----

    @Slot(result=bool)
    def pasteImage(self):
        """True if the clipboard held a picture; otherwise the text field pastes as usual."""
        data = QGuiApplication.clipboard().mimeData()
        if self._state["mode"] != "chat":
            return False
        if not data.hasImage() or data.hasText():
            return False
        self._add_image(QGuiApplication.clipboard().image())
        return True

    @Slot(QUrl)
    def attachImage(self, url):
        self._add_image(QImage(url.toLocalFile()))

    def _add_image(self, image):
        if image.isNull():
            self._update(status="เปิดรูปนี้ไม่ได้")
            return
        if len(self._state["images"]) >= 3:
            self._update(status="แนบได้ไม่เกิน 3 รูปต่อครั้ง")
            return
        if max(image.width(), image.height()) > 1280:
            image = image.scaled(1280, 1280, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        folder = self.store.folder / "images"
        temporary = folder / "new.png"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not image.save(str(temporary)):
                raise OSError("save failed")
            path = folder / (hashlib.sha256(temporary.read_bytes()).hexdigest()[:32] + ".png")
            os.replace(temporary, path)
        except OSError as error:
            self._update(status="แนบรูปไม่ได้: %s" % error)
            return
        if str(path) not in self._state["images"]:
            self._update(images=self._state["images"] + [str(path)], status="" if self._state["can_see"] else
                         "โมเดลนี้ดูรูปไม่ได้ เลือกโมเดลที่รองรับรูปก่อนส่ง")

    @Slot()
    def clearImages(self):
        self._update(images=[], status="")

    # ----- asking the AI -----

    def _problem(self):
        """Why opencode cannot start now, or ""."""
        state = self._state
        return OFFLINE if not state["online"] else \
            "เลือกโฟลเดอร์โปรเจกต์ก่อน" if self.workspace is None else \
            "ต้องดาวน์โหลด opencode ก่อน" if state["opencode"] != "ready" else \
            "ไม่มีโมเดลที่ใช้เครื่องมือได้ ลงได้ด้วย ollama pull gemma4:12b" if not state["model"] else \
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
        return Web(unlock_key(self.store.settings["web_key"]), min(self._state["num_ctx"] // 3, 8000), said, self.session.get("urls") or () if self.session else ())

    def _job(self, question, state, cancel):
        """Worker thread: opencode does one job in the project."""
        workspace, session = self.workspace, self.session
        # opencode reads AGENTS.md by itself.
        asked = question + ("\n\n(Follow the rules in CODEX.md.)" if (workspace.root / "CODEX.md").is_file() else "") + "\n\n(Answer in %s, in a few short lines.)" % ("Thai language (ภาษาไทย)" if re.search("[\u0e00-\u0e7f]", question) else "the language of this request")
        before = workspace.snapshot(cancel)
        try:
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

    # ----- 24 hours -----

    def _show_steps(self):
        plan = self._plan if self._state["mode"] != "chat" else None
        self._update(goal=plan.goal if plan else "", steps=[{key: step[key] for key in ("id", "text", "check", "state", "note", "own")} for step in plan.shown()] if plan else [])

    def _on_steps(self, _value=None):
        self._show_steps()

    def _worker_for_the_night(self, goal=""):
        state = self._state
        return Night(OllamaClient(self.store.settings["url"]), self.workspace, self._post, state["model"], max(state["num_ctx"], LEAST_CONTEXT),
                     state["think"] if self._ability("thinking") else None, self._plan, Copy(self.store.folder, self.workspace.root), self.store.folder / "opencode",
                     state["test_command"], state["start_command"],
                     self._new_web("\n".join([goal, self._plan.goal] + [step["text"] for step in self._plan.shown()])) if state["web"] else None, state["free"], state["go_on"],
                     state["helper"], state["think"] if any(model["name"] == state["helper"] and model["thinking"] for model in self._models) else None, state["push_first"])

    @Slot(str, str)
    def setCommands(self, test, start):
        """How the project is tested and started; "" means that the app finds it out."""
        if self._state["mode"] != "chat" and self.workspace is not None and not self._state["busy"]:
            root, settings = str(self.workspace.root), self.store.settings
            self.store.set("tests", {**settings["tests"], root: {"command": test.strip(), "on": False}})
            self.store.set("starts", {**settings["starts"], root: start.strip()})
            self._update(test_command=test.strip(), start_command=start.strip())

    def _may_start(self):
        if self._state["mode"] != "night" or self._state["busy"]:
            return False
        problem = self._problem()
        self._update(night_note=problem)
        return not problem

    @Slot(str, result=bool)
    def makePlan(self, goal):
        """The AI reads the project and writes the steps. Nothing is changed."""
        goal = goal.strip()
        if not goal:
            self._update(night_note="บอกก่อนว่าอยากได้อะไร")
            return False
        if not self._may_start():
            return False
        worker = self._worker_for_the_night(goal)
        self._show_session(new_session(str(self.workspace.root), "night"))
        self._add_row("user", text="แตกงาน: " + goal)
        self._begin(lambda cancel: worker.plan_it(goal, cancel), night="planning")
        self._save()
        return True

    @Slot(str, result=bool)
    def addStep(self, text):
        """Also while the AI works."""
        added = self._plan is not None and self._state["mode"] == "night" and self._state["night"] != "planning" and self._plan.add(text)
        self._show_steps()
        return added

    @Slot(str)
    def removeStep(self, step_id):
        if self._plan is not None and self._state["night"] != "planning":
            self._plan.remove(step_id)
            self._show_steps()

    @Slot(str)
    def againStep(self, step_id):
        if self._plan is not None and not self._state["busy"]:
            self._plan.again(step_id)
            self._show_steps()

    @Slot(result=bool)
    def startNight(self):
        """The owner agrees to the list; now it is done."""
        if self._plan is None or not self._may_start():
            return False
        if self._plan.next() is None and not (self._state["go_on"] and self._plan.shown()):
            self._update(night_note="ไม่มีงานที่รอทำ เพิ่มงานหรือแตกงานใหม่ก่อน")
            return False
        self._plan.approve()
        worker = self._night = self._worker_for_the_night()
        self._show_session(new_session(str(self.workspace.root), "night"))
        keep_awake(True)
        self._begin(worker.run, night="on")
        return True

    @Slot()
    def finishNight(self):
        """Complete the running step first. The Stop button ends it at once and takes the step back."""
        if self._night is not None:
            self._night.finish()
            self._update(night="ending")

    def _on_round(self, title):
        if len(self._messages.rows) > MAX_ROWS:
            self._save()
            self._show_session(new_session(str(self.workspace.root), "night"))
        self._add_row("user", text=title)

    def _on_round_end(self, text):
        self._add_row("notice", text=text)
        self._show_undo()
        self.refreshFiles()
        self._save()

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
