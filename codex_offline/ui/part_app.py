"""Backend: the icon beside the clock, keys, updates, spoken notices, rights and the download of opencode."""
import logging
import sys
from datetime import date

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from ..core import hotkeys, opencode, update
from ..core.elevation import start_as_admin
from ..core.ollama import Cancelled, CancelToken
from ..core.voice import find_cable, SYSTEMS
from ..core.web import lock_key
from .common import KEY_ACTIONS

log = logging.getLogger("codex")


class AppPart:
    """A part of Backend: no object of its own. Signals and properties are in backend.py."""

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
