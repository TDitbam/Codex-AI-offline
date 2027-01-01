"""Everything QML talks to: chat, project files, editor, settings.

Worker threads never touch QML. They add events to one ordered queue that the
GUI thread empties a few times per second, so streamed text stays cheap.
"""
import hashlib
import logging
import os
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
from ..core.agent import Agent, tool_of
from ..core import hotkeys, opencode
from ..core.check import new_problems
from ..core.complete import complete
from ..core.elevation import is_admin, start_as_admin
from ..core.loop import KEPT, NOTHING, UNDONE, Broken, Loop, keep_awake
from ..core.ollama import CancelToken, Cancelled, OllamaClient, OllamaError, OllamaUnavailable, parse_url
from ..core.process import NO_WINDOW, popen
from ..core.mcp import Servers, create_config
from ..core.night import Night, Queue
from ..core.pair import Pair
from ..core.project import create_rules, hook_command, rules_file, suggest_test
from ..core.semantic import Index
from ..core.library import LIMITS, Library, collect
from ..core.risk import risk
from ..core.remote import PORT, Pairing, RemoteServer, own_addresses
from ..core.speech import Reader, has_thai
from ..core.store import Store, new_session
from ..core.voice import SYSTEMS, Voice, find_cable
from ..core.web import Web, lock_key, unlock_key
from ..core import commands, images, update, worklog
from ..core.workspace import ToolError, Workspace
from .models import RowsModel
from .text import Highlighter, segments

log = logging.getLogger("codex")
FIND_CODE = tool_of("find_code", "Find code by what it does, in the whole project. Good when you do not know the exact words; search_text is for exact words.", ["query"],
                    query=("string", "What the code does, in a few English words"))
LOOP_ROWS = 20      # rounds of the loop in one chat: a whole night in one would be slow
CONTEXT_SIZES = (8192, 16384, 32768, 65536, 131072)
PREFERRED_MODELS = ("qwen3.5:4b",)
THAI_VOICE = "เครื่องนี้ยังไม่มีเสียงไทย จึงอ่านได้แค่ภาษาอังกฤษ"
# What keys can do everywhere. Allowing the AI something is left out on purpose: that needs a look at the window.
KEY_ACTIONS = {"app_show": "แสดง / ซ่อนหน้าต่าง", "chat_new": "แชทใหม่", "ai_stop": "หยุด AI", "read_stop": "หยุดอ่านออกเสียง",
               "read_toggle": "อ่านคำตอบออกเสียง เปิด / ปิด", "web_toggle": "ค้นเว็บ เปิด / ปิด", "tts_toggle": "เสียงแจ้งเตือน เปิด / ปิด",
               "remote_toggle": "สั่งงานจากมือถือ เปิด / ปิด"}
OFFLINE = "ติดต่อ Ollama ไม่ได้ กด \"เปิด Ollama\" หรือเปิดโปรแกรม Ollama เอง"


class Backend(QObject):
    stateChanged = Signal()
    editorLoaded = Signal(str)      # new text for the editor
    codeSuggested = Signal(str)     # what could be typed at the cursor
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
        self._events, self._cancel, self._worker, self._answer = deque(), None, None, None
        self._timer = QTimer(self, singleShot=True, interval=50)
        self._timer.timeout.connect(self._drain)
        self._wake.connect(self._schedule, Qt.ConnectionType.QueuedConnection)
        self.workspace, self.session, self._loaded, self._models = None, None, None, []
        self._expanded = set()
        settings = self.store.settings
        self.voice = Voice(lambda system: system not in settings["tts_off"], lambda system: system in settings["tts_mic"])
        self.reader, self._download = Reader(), None
        self.mcp, self._embedder = Servers(self.store.folder / "mcp.json"), ""
        self._completing, self._complete_number = None, 0
        self._loop, self._web, self._update_page, self._queue = None, None, update.PAGE, None
        self.library, self._collecting = Library(self.store.folder / "library.db"), None
        self._reached = None    # was Ollama there at the last look?
        self._state = {
            "version": __version__, "busy": False, "status": "", "stats": "", "online": False, "models": [],
            "model": settings["model"], "num_ctx": settings["num_ctx"], "think": settings["think"],
            "auto_edit": settings["auto_edit"], "auto_run": settings["auto_run"], "plan_only": settings["plan_only"], "run_as_admin": settings["run_as_admin"],
            "is_admin": is_admin(), "tts_on": self._tts_on(), "tts_mic": settings["tts_mic"], "tts_note": "",
            "contexts": list(CONTEXT_SIZES), "can_think": False, "can_see": False, "images": [], "undo_count": 0,
            "workspace": "", "workspace_name": "", "session": "", "permission": None, "can_undo": False,
            "file": "", "file_error": "", "dirty": False,
            "plan": None, "rules": "", "test_command": "", "test_on": False, "test_suggestion": "",
            "log_on": False, "log_file": "",
            "remote_on": False, "remote_urls": [], "remote_note": "", "remote_code": "", "remote_phones": 0,
            "talk": False, "project_name": "", "read_aloud": settings["read_aloud"], "read_note": "",
            "autocomplete": settings["autocomplete"], "fill_model": "", "embedder": "", "mcp": settings["mcp"], "mcp_note": "",
            "hook_edit": "", "hook_done": "", "loop": "off", "loop_goal": "", "loop_note": "", "loop_partner": settings["loop_partner"], "loop_partners": [], "loop_talk": [],
            "web": settings["web"], "web_key": bool(settings["web_key"]),
            "library": settings["library"], "library_pages": 0, "library_sites": [], "library_limits": list(LIMITS), "collect": "off", "collect_note": "",
            "jobs": [],
            "opencode": "missing", "opencode_on": False, "opencode_percent": 0, "opencode_note": "",      # missing | loading | ready
            "to_tray": settings["to_tray"], "notify": settings["notify"], "tray": False, "keys": {}, "keys_refused": [],
            "url": settings["url"], "url_note": "", "data_folder": str(self.store.folder),
            "update": "", "update_note": "", "update_auto": settings["update_auto"],     # "" | checking | new | latest | error
            "draw": "engine", "draw_percent": 0, "draw_note": "", "draw_size": "%.1f" % (images.TOTAL / 1e9),
        }
        self._remote, self._asked = None, 0
        self._leaving, self._capturing = False, False
        self._listener = hotkeys.HotkeyListener(lambda name: self._post("key", name))
        self._register_keys()
        self.pairing = Pairing([phone for phone in settings["remote_phones"] if isinstance(phone, str)],
                               lambda: self._post("phones"))
        self._show_phones()
        self.refreshDraw()
        self._opencode_download = None
        self.refreshOpencode()
        self.refreshLibrary()
        self._show_reading()
        if settings["workspace"]:
            self._update(project_name=Path(settings["workspace"]).name)
        if settings["talk"]:
            self.openTalk()
        elif settings["workspace"]:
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
            self._update(embedder=client.embedder, fill_model=next((model["name"] for model in models if model["insert"]), ""))
            names = [model["name"] for model in models]
            current = self._state["model"]
            if names and current not in names:
                current = next((name for name in PREFERRED_MODELS if name in names), names[0])
                self.setSetting("model", current)
            self._update(online=True, models=names, can_think=self._ability("thinking"), can_see=self._ability("vision"),
                         status="" if names else "Ollama ยังไม่มีโมเดล ต้องโหลดไว้ก่อน เช่น ollama pull qwen3.5:4b")
            self._show_partners()

        self._background(client.models, done)

    def _show_partners(self):
        """Models that can work with the chosen one in the loop."""
        names = [model["name"] for model in self._models if model["tools"] and model["name"] != self._state["model"]]
        wanted = self.store.settings["loop_partner"]
        others = [{"key": name, "label": name} for name in names]
        if self._state["opencode_on"] and names:
            # Two models talk unless the user wants only one.
            first = [{"key": "", "label": "เลือกให้เอง (สองตัวคุยกัน)"}, {"key": "-", "label": "ไม่ใช้ (ตัวเดียวทำทุกอย่าง)"}]
            self._update(loop_partners=first + others, loop_partner=wanted if wanted in (*names, "-") else "", loop_talk=self._pair(wanted))
        else:
            self._update(loop_partners=[{"key": "", "label": "ไม่ใช้ (ตัวเดียวทำทุกอย่าง)"}] + others, loop_partner=wanted if wanted in names else "", loop_talk=[])

    def _pair(self, wanted):
        """[the one that leads, the one that works]: the larger model leads. Empty when only one works."""
        sizes = {model["name"]: model["size"] for model in self._models if model["tools"]}
        mine = self._state["model"]
        other = wanted if wanted in sizes and wanted != mine else max((name for name in sizes if name != mine), key=sizes.get, default="") if wanted != "-" else ""
        return sorted((mine, other), key=sizes.get, reverse=True) if other and mine in sizes else []

    @Slot(str)
    def setPartner(self, name):
        if not self._state["busy"]:
            self.store.set("loop_partner", name)
            self._show_partners()

    def _ability(self, name, model=""):
        return any(m["name"] == (model or self._state["model"]) and m[name] for m in self._models)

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
        elif key in ("think", "auto_edit", "auto_run", "plan_only", "autocomplete", "mcp", "web", "library", "update_auto", "to_tray", "notify", "opencode"):
            value = bool(value)
        elif key != "model" or not value:
            return
        if key == "opencode":
            if value and self._state["opencode"] != "ready":
                return
            self.store.set(key, value)
            self._update(opencode_on=value)
            self._show_partners()
            return
        self.store.set(key, value)
        self._update(**{key: value})
        if key == "model":
            self._update(can_think=self._ability("thinking"), can_see=self._ability("vision"))
            self._show_partners()
        elif key == "mcp" and not value and not self._state["busy"]:
            self.mcp.close()
            self._update(mcp_note="")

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
        elif action == "read_stop":
            self.reader.stop()
        elif action == "read_toggle":
            self.setReadAloud(not self._state["read_aloud"])
            self._tell_switch("อ่านคำตอบออกเสียง", self._state["read_aloud"])
        elif action == "web_toggle":
            if not self._state["busy"]:
                self.setSetting("web", not self._state["web"])
            self._tell_switch("ค้นเว็บ", self._state["web"])
        elif action == "tts_toggle":
            self.setTts("", not self._state["tts_on"], False)
            self._tell_switch("เสียงแจ้งเตือน", bool(self._state["tts_on"]))
        elif action == "remote_toggle":
            self.setRemote(not self._state["remote_on"])
            self._tell_switch("สั่งงานจากมือถือ", self._state["remote_on"])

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

    # ----- the offline library -----

    @Slot()
    def refreshLibrary(self):
        try:
            sites = self.library.sites()
        except ToolError as error:
            self._update(collect_note=str(error))
            return
        self._update(library_pages=sum(pages for _site, pages in sites),
                     library_sites=[{"site": site, "label": site or "หน้าที่ AI เปิดอ่าน", "pages": pages} for site, pages in sites])

    @Slot(str, int)
    def collectSite(self, address, limit):
        """Save the pages below an address the user typed."""
        if self._collecting is not None or not address.strip() or limit not in LIMITS:
            return
        cancel = self._collecting = CancelToken()
        self._update(collect="on", collect_note="กำลังถามเว็บว่าเก็บได้ไหม...")

        def done(result, error):
            self._collecting = None
            self.refreshLibrary()
            if isinstance(error, Cancelled):
                note = "หยุดแล้ว หน้าที่เก็บไปแล้วยังอยู่"
            elif error is not None:
                note = "เก็บไม่ได้: %s" % error
            else:
                note = "เก็บแล้ว %d หน้า" % result[0] + (" แล้วหยุดก่อน: %s" % result[1] if result[1] else "")
            self._update(collect="off", collect_note=note)
        self._background(lambda: collect(address, self.library, limit, cancel, lambda *now: self._post("collected", now)), done)

    def _on_collected(self, now):
        if self._collecting is not None:
            self._update(collect_note="%d จากไม่เกิน %d หน้า: %s" % now)

    @Slot()
    def stopCollecting(self):
        if self._collecting is not None:
            self._collecting.set()
            self._update(collect="ending")

    @Slot(str)
    def forgetSite(self, site):
        if self._collecting is None:
            self._background(lambda: self.library.forget(site), lambda _result, error: self._forgotten(error))

    def _forgotten(self, error):
        self.refreshLibrary()
        self._update(collect_note="" if error is None else "ลบไม่ได้: %s" % error)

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

    # ----- reading answers aloud -----

    def _show_reading(self):
        on = self.store.settings["read_aloud"]
        self._update(read_aloud=on, read_note=THAI_VOICE if on and not has_thai() else "")

    @Slot(bool)
    def setReadAloud(self, on):
        self.store.set("read_aloud", on)
        if not on:
            self.reader.stop()
        self._show_reading()

    @Slot()
    def addThaiVoice(self):
        """Windows installs voices itself; we only open the right page."""
        try:
            os.startfile("ms-settings:speech")
        except OSError as error:
            self._update(read_note="เปิดการตั้งค่า Windows ไม่ได้: %s" % error)

    def _read_answer(self):
        """Read the newest answer if the user wants that; False when there is nothing to read."""
        rows = self._messages.rows
        start = max((i for i, row in enumerate(rows) if row["role"] == "user"), default=0)
        text = next((row["text"] for row in reversed(rows[start:]) if row["role"] == "assistant" and row["text"].strip()), "")
        if not self.store.settings["read_aloud"] or not text:
            return False
        self._show_reading()    # a voice may have been added since
        self.reader.say(text)
        return True

    # ----- making pictures -----

    @staticmethod
    def picture_folder():
        return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)) / "Codex AI Offline"

    @Slot()
    def refreshDraw(self):
        if self._download is None:
            self._update(draw="engine" if images.engine() is None else "model" if images.missing(images.model_folder()) else "ready")

    @Slot()
    def downloadImages(self):
        if self._download is not None or self._state["draw"] != "model":
            return
        cancel = self._download = CancelToken()
        self._update(draw="loading", draw_percent=0, draw_note="")

        def done(_result, error):
            self._download = None
            note = "" if error is None or isinstance(error, Cancelled) else str(error)
            self._update(draw_note=note)
            self.refreshDraw()
        self._background(lambda: images.download(images.model_folder(), lambda percent: self._post("percent", percent), cancel), done)

    # ----- opencode -----

    @Slot()
    def refreshOpencode(self):
        if self._opencode_download is None:
            ready = opencode.program() is not None
            self._update(opencode="ready" if ready else "missing", opencode_on=ready and self.store.settings["opencode"])

    @Slot()
    def downloadOpencode(self):
        if self._opencode_download is not None or self._state["opencode"] != "missing":
            return
        cancel = self._opencode_download = CancelToken()
        self._update(opencode="loading", opencode_percent=0, opencode_note="")

        def done(_result, error):
            self._opencode_download = None
            self._update(opencode_note="" if error is None or isinstance(error, Cancelled) else str(error))
            self.refreshOpencode()
        self._background(lambda: opencode.download(lambda percent: self._post("opencode_percent", percent), cancel), done)

    def _on_opencode_percent(self, percent):
        self._update(opencode_percent=percent)

    @Slot()
    def stopOpencodeDownload(self):
        if self._opencode_download is not None:
            self._opencode_download.set()

    def _opencode_job(self, client, question, state, think, cancel):
        """Worker thread: opencode does the whole job. Returns the status."""
        workspace, session, history = self.workspace, self.session, self.session["history"]
        rules = workspace.root / "CODEX.md"     # opencode reads AGENTS.md by itself
        asked = question + ("\n\n(Follow the rules in CODEX.md.)" if rules.is_file() else "") + "\n\n(Answer in the language of this request, in a few short lines.)"
        before = workspace.snapshot(cancel)
        try:
            client.unload(state["model"])       # a second copy of the model does not fit beside it
        except OllamaError as error:
            log.info("Could not unload the model: %s", error)
        try:
            session["opencode"], answer, problem = opencode.run(asked, workspace.root, state["model"], state["num_ctx"], think, self.store.folder / "opencode",
                                                                self._post, cancel, str(session.get("opencode") or ""))
            history.append({"role": "assistant", "content": answer or "(no answer)"})
        finally:
            paths, lost = workspace.adopt(before)       # also after Stop: what was done until then can be taken back
            self._post("opencode_changed", paths)
            if lost:
                self._post("notice", "ไฟล์ใหญ่ที่เปลี่ยนไปและย้อนไม่ได้: " + ", ".join(lost[:10]))
        broken = new_problems(workspace, cancel) if paths else []
        if broken:
            self._post("tool", {"text": "ตรวจโค้ด  พบ %d จุดที่พัง" % len(broken), "ok": False, "detail": "\n".join(broken)})
        return problem or ("โค้ดที่แก้ยังมีจุดที่พัง กดที่แถวตรวจโค้ดเพื่อดูรายละเอียด" if broken else "")

    def _on_opencode_changed(self, paths):
        self._show_undo()
        self.refreshFiles()
        if self._state["file"] in paths and (self.workspace.root / self._state["file"]).is_file():
            self._file_changed(self._state["file"])

    def _on_percent(self, percent):
        self._update(draw_percent=percent)

    @Slot()
    def stopDownload(self):
        if self._download is not None:
            self._download.set()

    def _draw(self, client, model, prompt, shape, cancel):
        """Worker thread: make one picture."""
        self._post("doing", "กำลังเตรียมสร้างรูป...")
        try:
            client.unload(model)    # both do not fit into the memory of most graphics cards
        except OllamaError as error:
            log.info("Could not unload the model: %s", error)
        target = images.new_name(self.picture_folder())
        images.draw(prompt, shape, target, cancel, lambda step: self._post("doing", "กำลังสร้างรูป %d/%d" % (step, images.STEPS)))
        self._post("doing", "กำลังคิด...")
        return target

    def _on_doing(self, text):
        if self._state["busy"]:
            self._update(status=text)

    def _on_picture(self, row):
        self._add_row("picture", **row)

    @Slot(str)
    def openPicture(self, path):
        """Show one of our pictures, or the folder for ""."""
        target = Path(path) if path else self.picture_folder()
        if path and not (self._is_picture(path) and target.is_file()):
            return
        try:
            if not path:
                target.mkdir(parents=True, exist_ok=True)
            os.startfile(target)
        except OSError as error:
            self._update(status="เปิดรูปไม่ได้: %s" % error)

    def _is_picture(self, path):
        return any(row["role"] == "picture" and row["detail"] == path for row in self._messages.rows)

    def _remote_picture(self, name):
        """Only pictures of the chat on the screen."""
        path = self._in_gui(lambda: next((row["detail"] for row in self._messages.rows
                                          if row["role"] == "picture" and Path(row["detail"]).name == name), ""))
        try:
            return Path(path).read_bytes() if path else None
        except OSError:
            return None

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
                                            lambda data: self._in_gui(lambda: self._remote_act(data)),
                                            self._remote_picture)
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
            "rows": [{"role": "picture", "text": row["text"], "picture": Path(row["detail"]).name} if row["role"] == "picture" else
                     {"role": row["role"], "text": "" if row["role"] == "assistant" else row["text"], "ok": row["ok"],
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

    @Slot()
    def openTalk(self):
        """A chat about anything. It has an empty folder of its own, so the AI sees no project."""
        if not self._state["busy"]:
            folder = self.store.folder / "chat"
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                self._update(status=str(error))
                return
            self._open_workspace(folder, True)

    @Slot()
    def openProject(self):
        """Back from the general chat to the last project."""
        if not self._state["busy"] and self.store.settings["workspace"]:
            self._open_workspace(self.store.settings["workspace"])

    def _open_workspace(self, path, talk=False):
        try:
            self.workspace = Workspace(path)
        except (ToolError, OSError) as error:
            self._update(status=str(error))
            return
        root = str(self.workspace.root)
        self._queue = None if talk else Queue(self.store.folder, root)
        self._on_jobs()
        self.store.set("talk", talk)
        if not talk:
            self.store.set("workspace", root)
            self._update(project_name=self.workspace.root.name or root)
        self._expanded.clear()
        self._loaded = None
        self.editorLoaded.emit("")
        self._update(workspace=root, workspace_name="แชททั่วไป" if talk else self.workspace.root.name or root, talk=talk, file="", file_error="",
                     dirty=False, can_undo=False, undo_count=0, images=[], status="", loop_note="")
        self.refreshFiles()
        self.refreshProject()
        self._show_session(new_session(root))

    @Slot()
    def refreshProject(self):
        """Rules file and tests of this project."""
        if self.workspace is not None and self._state["talk"]:
            self._update(rules="", test_command="", test_on=False, test_suggestion="", log_on=False, log_file="", loop_goal="", loop_note="")
        elif self.workspace is not None:
            self._update(loop_goal=str(self.store.settings["loop_goals"].get(str(self.workspace.root)) or ""))
            hooks = self.store.settings["hooks"].get(str(self.workspace.root))
            hooks = hooks if isinstance(hooks, dict) else {}
            self._update(hook_edit=str(hooks.get("edit") or ""), hook_done=str(hooks.get("done") or ""))
            tests = self.store.settings["tests"].get(str(self.workspace.root))
            tests = tests if isinstance(tests, dict) else {}
            self._update(rules=rules_file(self.workspace), test_command=str(tests.get("command") or ""),
                         test_on=bool(tests.get("on") and tests.get("command")), test_suggestion=suggest_test(self.workspace),
                         log_on=str(self.workspace.root) not in self.store.settings["log_off"], log_file=worklog.newest(self.workspace))

    @Slot(bool)
    def setLog(self, on):
        if self.workspace is not None and not self._state["busy"]:
            root = str(self.workspace.root)
            off = [other for other in self.store.settings["log_off"] if other != root]
            self.store.set("log_off", off if on else off + [root])
            self._update(log_on=on)

    @Slot(bool)
    def openLog(self, memory):
        """The newest log file, or the memory."""
        if self.workspace is None:
            return
        try:
            path = worklog.create_memory(self.workspace) if memory else worklog.newest(self.workspace)
        except (ToolError, OSError) as error:
            self._update(status="เปิดความจำไม่ได้: %s" % error)
            return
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
    def openMcp(self):
        try:
            create_config(self.mcp.path)
            os.startfile(self.mcp.path)
        except OSError as error:
            self._update(mcp_note="เปิด mcp.json ไม่ได้: %s" % error)

    @Slot(str, str)
    def setHooks(self, edit, done):
        """Commands of the user that run by themselves: after each change, and when a task ends."""
        if self.workspace is not None and not self._state["busy"]:
            entry = {"edit": edit.strip(), "done": done.strip()}
            self.store.set("hooks", {**self.store.settings["hooks"], str(self.workspace.root): entry})
            self._update(hook_edit=entry["edit"], hook_done=entry["done"])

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

        if self.workspace is not None and not self._state["talk"]:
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

    @Slot(str, int)
    def completeCode(self, text, cursor):
        """Ask for the code at the cursor; codeSuggested brings it."""
        self.stopCompleting()
        state = self._state
        if state["busy"] or not state["online"] or not state["model"] or self._loaded is None:
            return
        cancel, number, name = CancelToken(), self._complete_number, state["file"]
        self._completing = cancel
        fills = state["fill_model"]
        think = False if self._ability("thinking") and not fills else None
        client = OllamaClient(self.store.settings["url"])

        def done(found, error):
            if number == self._complete_number:
                self._completing = None
                if found and self._state["file"] == name:
                    self.codeSuggested.emit(found)
        # QML counts UTF-16 units, Python characters.
        cursor = len(text.encode("utf-16-le")[:cursor * 2].decode("utf-16-le", "ignore"))
        self._background(lambda: complete(client, fills or state["model"], bool(fills), think, state["num_ctx"], name, text, cursor, cancel), done)

    @Slot()
    def stopCompleting(self):
        self._complete_number += 1
        if self._completing is not None:
            self._completing.set()
            self._completing = None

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
        self._update(can_undo=self.workspace.can_undo, undo_count=self.workspace.task_changes)

    @Slot()
    def undoTask(self):
        """Take back every change of the newest task; stops at a file that was edited since."""
        for _change in range(self._state["undo_count"]):
            before = self.workspace.task_changes
            self.undo()
            if self._state["status"] or self.workspace.task_changes >= before:
                break

    @Slot()
    def undo(self):
        if self._state["busy"] or self.workspace is None or not self.workspace.can_undo:
            return
        try:
            path = self.workspace.undo()
        except (ToolError, OSError) as error:
            self._show_undo()
            self._update(status=str(error))
            return
        self._update(status="")
        self._file_changed(path)
        self.session.pop("opencode", None)      # opencode remembers its own change as done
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
        self.reader.stop()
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

    # ----- what goes with a question -----

    @Slot(str, result="QVariantList")
    def suggest(self, text):
        return commands.suggest(self.workspace, text, self._state["talk"]) if self.workspace is not None and text[-1:].strip() else []

    @Slot(result=bool)
    def pasteImage(self):
        """True if the clipboard held a picture; otherwise the text field pastes as usual."""
        data = QGuiApplication.clipboard().mimeData()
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

    @Slot(str, result=bool)
    def send(self, question):
        question = question.strip()
        state = self._state
        attached = state["images"]
        if not (question or attached) or state["busy"] or self.workspace is None:
            return False
        try:
            request = commands.expand(self.workspace, question, state["num_ctx"], state["talk"])   # about a third of the context
        except (ToolError, OSError) as error:
            self._update(status=str(error))
            return False
        if request.kind == "help":
            self._add_row("notice", text=commands.help_text(self.workspace, state["talk"]))
            return True
        if not state["online"] or not state["model"]:
            self._update(status=OFFLINE)
            return False
        if request.draw and (state["draw"] != "ready" or not self._ability("tools")):
            self._update(status="โมเดลนี้ใช้เครื่องมือไม่ได้ จึงสั่งสร้างรูปไม่ได้" if state["draw"] == "ready" else
                         "ยังสร้างรูปไม่ได้ กดปุ่ม \"สร้างรูป\" ด้านบนก่อน")
            return False
        if attached and not state["can_see"]:
            self._update(status="โมเดลนี้ดูรูปไม่ได้ เลือกโมเดลที่รองรับรูปก่อน หรือเอารูปออก")
            return False
        plan = self.session["plan"]
        if plan and plan["current"] > len(plan["steps"]):  # finished: a new task starts
            plan = self.session["plan"] = None
            self._update(plan=None)
        self._add_row("user", text=(question + "\n[แนบรูป %d รูป]" % len(attached)).strip() if attached else question)
        self.reader.stop()
        self.stopCompleting()
        self._update(images=[])
        self._log_this = request.kind == "ask"
        self.workspace.begin_task()
        history = self.session["history"]
        recall = None
        if state["log_on"]:
            # Fixed for the whole chat: its own tasks are in the history already.
            recall = self.session.get("recall")
            if not isinstance(recall, dict):
                recall = self.session["recall"] = worklog.recall(self.workspace, state["num_ctx"] // 2)
        if request.kind == "ask":
            history.append({"role": "user", "content": request.prompt or "(ดูรูปที่แนบ)", **({"image_files": attached} if attached else {})})
        self._cancel = cancel = CancelToken()
        tools = self._ability("tools")
        think = state["think"] if self._ability("thinking") else None
        client, model = OllamaClient(self.store.settings["url"]), state["model"]
        can_draw = state["draw"] == "ready" and (state["talk"] or request.draw)
        self._web = None
        library = Library(self.library.path, state["num_ctx"] // 3) if state["library"] and tools else None
        if state["web"] and tools:
            # Addresses the user gave or that were found earlier in this chat may be opened.
            said = "\n".join(message["content"] for message in history if message["role"] == "user")
            self._web = Web(unlock_key(self.store.settings["web_key"]), not state["talk"], state["num_ctx"] // 3, said, self.session.get("urls") or (), library)
        agent = Agent(client, self.workspace, self._post,
                      lambda request: self._ask(request, cancel),
                      plan, state["test_command"] if state["test_on"] else "", recall,
                      request.plan_only or state["plan_only"], self.session.get("summary") or "", state["can_see"], state["talk"],
                      (lambda prompt, shape, cancel: self._draw(client, model, prompt, shape, cancel)) if can_draw else None, web=self._web)

        if library is not None and state["library_pages"]:
            agent.add_tools(library.tools())

        changed, project = [], tools and not state["talk"] and request.kind == "ask"

        def after_edit(path, cancel):
            changed.append(path)
            return self._edit_hook(path, cancel)
        agent.after_edit = after_edit
        by_opencode = state["opencode_on"] and project and not attached and not request.plan_only and not state["plan_only"] and not request.draw

        def work():
            status = ""
            try:
                if by_opencode:
                    status = self._opencode_job(client, request.prompt, state, bool(think), cancel)
                elif project:
                    agent.add_tools(self._more_tools(client, cancel))
                if by_opencode:
                    pass
                elif request.kind == "compact":
                    if history:
                        agent.compact(history, len(history), state["model"], state["num_ctx"], cancel, think)
                    self._post("notice", "ย่อบทสนทนาแล้ว AI ยังจำสาระสำคัญได้" if agent.summary else "ยังไม่มีอะไรให้ย่อ")
                else:
                    status = agent.run(history, state["model"], state["num_ctx"], cancel, think, tools, state["auto_edit"], state["file"])
                    if changed and state["hook_done"]:
                        code, output = self.workspace.run_command(hook_command(state["hook_done"]), cancel, 300)
                        self._post("tool", {"text": "คำสั่งเมื่องานเสร็จ  " + state["hook_done"], "ok": code == 0,
                                            "detail": "exit code %s\n%s" % (code, output)})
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

        self._update(busy=True, stats="", status="กำลังคิด..." if tools or state["talk"] else
                     "กำลังคิด... (โมเดลนี้ใช้เครื่องมือไม่ได้ จึงอ่านหรือแก้ไฟล์ให้ไม่ได้)")
        self._save()
        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()
        return True

    # ----- the AI works by itself -----

    @Slot(bool, str, str)
    def setLoop(self, on, goal, command):
        """Off means: the running round is completed first. The Stop button ends it at once."""
        state, command = self._state, command.strip()
        if not on:
            if self._loop is not None:
                self._loop.finish()
                self._update(loop="ending")
            return
        if self._loop is not None or state["busy"] or self.workspace is None or state["talk"]:
            return
        problem = OFFLINE if not state["online"] or not state["model"] else \
            "โมเดลนี้ใช้เครื่องมือไม่ได้ เลือกโมเดลอื่นก่อน" if not self._ability("tools") else \
            "ใส่คำสั่งเทสต์ก่อน AI ต้องมีตัวตรวจว่ารอบไหนทำพัง" if not command and not state["opencode_on"] else \
            "บันทึกไฟล์ที่เปิดแก้อยู่ก่อน" if state["dirty"] else ""
        if problem:
            self._update(loop_note=problem)
            return
        root = str(self.workspace.root)
        self.store.set("loop_goals", {**self.store.settings["loop_goals"], root: goal.strip()})
        self.store.set("tests", {**self.store.settings["tests"], root: {"command": command, "on": state["test_on"]}})
        self._update(loop_goal=goal.strip(), test_command=command)
        self.reader.stop()
        self.stopCompleting()
        self._cancel = cancel = CancelToken()
        client, workspace = OllamaClient(self.store.settings["url"]), self.workspace
        lead, hands = self._pair(self.store.settings["loop_partner"]) or ("", state["model"]) if state["opencode_on"] else ("", "")
        worker = self._loop = (Pair if lead else Night)(
            client, workspace, self._post, hands, state["num_ctx"], command, state["think"] and self._ability("thinking", hands), goal,
            self._queue, self.store.folder / "opencode", lead) if state["opencode_on"] else Loop(
            client, workspace, self._post, state["model"], state["num_ctx"], command, state["think"] if self._ability("thinking") else None, goal,
            (lambda: worklog.recall(workspace, state["num_ctx"] // 4)) if state["log_on"] else (lambda: None),
            lambda cancel: self._more_tools(client, cancel, False), self._edit_hook,
            state["loop_partner"], state["think"] if state["loop_partner"] and self._ability("thinking", state["loop_partner"]) else None)

        def work():
            problem = ""
            try:
                worker.run(cancel)
            except Cancelled:
                pass
            except Broken as error:
                problem = str(error)
            except Exception as error:
                log.exception("Loop failed")
                problem = "ผิดพลาด: %s" % error
            self._post("loop_end", problem)

        keep_awake(True)
        self._show_session(new_session(root))
        self._update(busy=True, loop="on", loop_note="กำลังเริ่ม", stats="", images=[])
        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()

    def _edit_hook(self, path, cancel):
        """Worker thread: the user's command after a change, if there is one."""
        hook = self._state["hook_edit"]
        return self.workspace.run_command(hook_command(hook, path), cancel, 60) if hook else None

    # ----- jobs for the night -----

    def _on_jobs(self, _value=None):
        self._update(jobs=[{key: job[key] for key in ("id", "text", "state", "note")} for job in self._queue.shown()] if self._queue else [])

    @Slot(str, result=bool)
    def addJob(self, text):
        """Also while the AI works."""
        added = self._queue is not None and self._queue.add(text)
        self._on_jobs()
        return added

    @Slot(str)
    def removeJob(self, job_id):
        if self._queue is not None:
            self._queue.remove(job_id)
            self._on_jobs()

    def _on_planning(self, title):
        self._add_row("user", text="ทำเอง วางงาน: " + title)

    def _on_speaker(self, name):
        rows = self._messages.rows
        if rows and rows[-1]["role"] == "assistant" and rows[-1]["text"].endswith("**\n\n"):
            self._messages.change(len(rows) - 1, text="**%s**\n\n" % name, segments=segments("**%s**" % name))
        else:
            self._add_row("assistant", text="**%s**\n\n" % name)

    def _on_round(self, value):
        if value["number"] > 1 and value["number"] % LOOP_ROWS == 1:
            self._save()
            self._show_session(new_session(str(self.workspace.root)))
        self._add_row("user", text="ทำเอง รอบ %d: %s" % (value["number"], value["title"]))

    def _on_round_end(self, value):
        counts = value["counts"]
        note = "ทำแล้ว %d รอบ: เก็บ %d ย้อน %d ไม่ได้แก้ %d" % (value["number"], counts[KEPT], counts[UNDONE], counts[NOTHING])
        self._add_row("notice", text="%s: %s" % (value["result"], value["text"]))
        # So the user can ask about the night in this chat.
        self.session["history"] += [{"role": "user", "content": "(You worked alone, round %d.)" % value["number"]},
                                    {"role": "assistant", "content": "%s: %s" % (value["result"], value["text"])}]
        self._update(loop_note=note)
        self._show_undo()
        self.refreshFiles()
        self._save()

    def _on_loop_end(self, problem):
        worker, self._loop = self._loop, None
        keep_awake(False)
        done = self._state["loop_note"] if worker.number else ""
        where = " งานอยู่ใน Git branch %s" % worker.branch if worker.branch else ""
        self._add_row("notice", text=problem or "หยุดแล้ว %s%s" % (done, where))
        self._update(busy=False, loop="off", loop_note=problem or done + where, status=problem)
        self._show_undo()
        self.refreshFiles()
        self._save()
        self.voice.say("work_error" if problem else "work_done")
        self.notified.emit("โหมดทำเองหยุดแล้ว", problem or done)

    def _more_tools(self, client, cancel, mcp=True):
        """Worker thread: search by meaning and the tools of MCP servers, as far as there are any."""
        state, result = self._state, []
        if state["embedder"]:
            index = Index(self.workspace, client, state["embedder"], self.store.folder / "index", lambda text: self._post("doing", text))
            result.append((FIND_CODE, lambda args, cancel: index.search(str(args.get("query") or ""), cancel), True, ""))
        if state["mcp"] and mcp:
            self._post("doing", "กำลังเปิด MCP...")
            try:
                problems = self.mcp.start(self.workspace.root, cancel)
            except ToolError as error:
                problems = [str(error)]
            for problem in problems:
                self._post("notice", problem)
            tools = self.mcp.tools()
            self._post("mcp", "ใช้ได้ %d เครื่องมือ จาก %d เซิร์ฟเวอร์" % (len(tools), len(self.mcp.servers)))
            for definition, server, name in tools:
                result.append((definition, lambda args, cancel, server=server, name=name: server.call(name, args, cancel), False,
                               "ใช้เครื่องมือ %s ของ MCP %s" % (name, server.name)))
            self._post("doing", "กำลังคิด...")
        return result

    def _on_mcp(self, note):
        self._update(mcp_note=note)

    def _ask(self, request, cancel):
        """Worker thread: show the question and wait for the answer."""
        if request["kind"] == "command" and self._state["auto_run"]:
            # Looked up at every command, so turning the switch off counts at once.
            why = risk(request["target"], self.workspace.root)
            if not why:
                cancel.check()
                return True
            request["title"] += " (ยังถามเพราะ: %s)" % why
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
            self.voice.say("ask_edit" if request["kind"] == "edit" else "ask_command")
            self.notified.emit("AI ขออนุญาต", request["title"])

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

    def _on_summary(self, summary):
        self.session["summary"] = summary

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
        if self._web is not None:
            self.session["urls"] = ((self.session.get("urls") or []) + self._web.found)[-300:]
            self.refreshLibrary()
        if status and status != "หยุดแล้ว":
            self._add_row("notice", text=status)
        if status != "หยุดแล้ว":  # the user who pressed Stop knows
            if not self._read_answer() or status:
                self.voice.say("work_error" if status else "work_done")
            self.notified.emit("AI ทำงานมีปัญหา" if status else "AI ทำงานเสร็จแล้ว", status or self._state["workspace_name"])
        if self._state["log_on"] and self._log_this:
            self._write_log(status)
        self._update(busy=False, permission=None, status=status)
        self._show_undo()
        self.refreshFiles()  # commands may have made files
        self._save()

    def shutdown(self):
        """Stop the worker and keep the conversation."""
        self._listener.stop()
        self.reader.stop()
        self.stopDownload()
        self.stopOpencodeDownload()
        self.stopCollecting()
        self.stopCompleting()
        if self._remote is not None:
            self._remote.close()
        if self._state["busy"]:
            self.stop()
            self._worker.join(5)
            self._drain()
        self.mcp.close()
        self.voice.close()
