"""The icon beside the clock, like the one of Streamer Suite: the app goes on working while its window is hidden."""
import ctypes
import os

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

STYLE = """QMenu { background: #1B1F27; color: #F2F5F9; border: 1px solid #303744; padding: 6px; font: 13px "Segoe UI", "Leelawadee UI"; }
QMenu::item { padding: 6px 24px 6px 10px; border-radius: 6px; } QMenu::item:selected { background: #292F3A; }
QMenu::item:disabled { color: #6B7482; } QMenu::separator { height: 1px; background: #303744; margin: 6px 4px; }"""
SWITCHES = {"web_toggle": ("ค้นเว็บ", "web"), "read_toggle": ("อ่านคำตอบออกเสียง", "read_aloud"),
            "tts_toggle": ("เสียงแจ้งเตือน (System TTS)", "tts_on"), "remote_toggle": ("สั่งงานจากมือถือ", "remote_on")}


class Tray(QObject):
    def __init__(self, backend, window):
        super().__init__(backend)
        self.backend, self.window, self._told = backend, window, False
        backend.showRequested.connect(self.restore)
        backend.hideRequested.connect(self.hide)
        backend.toggleRequested.connect(self.toggle)
        backend.notified.connect(self.tell)
        self.icon = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return      # closing the window then closes the app, as before
        self._build()
        self.icon = QSystemTrayIcon(QGuiApplication.windowIcon(), self)
        self.icon.setToolTip("Codex AI Offline " + backend.state["version"])
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._clicked)
        self.icon.messageClicked.connect(self.restore)
        self.icon.show()
        QGuiApplication.setQuitOnLastWindowClosed(False)    # the icon keeps the app alive
        backend.set_tray(True)

    def _build(self):
        run = self.backend.run_action
        self.menu = QMenu()
        self.menu.setStyleSheet(STYLE)
        self.menu.addAction("เปิด Codex AI Offline", self.restore)
        self._new = self.menu.addAction("แชทใหม่", lambda: run("chat_new"))
        self._stop = self.menu.addAction("หยุด AI", lambda: run("ai_stop"))
        self.menu.addSeparator()
        self._switches = {}
        for name, (title, _key) in SWITCHES.items():
            action = self.menu.addAction(title)
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, name=name: run(name))
            self._switches[name] = action
        self.menu.addSeparator()
        self.menu.addAction("ตั้งค่า", self._settings)
        self.menu.addAction("ออกจากโปรแกรม", self.backend.requestExit)
        # Entries stay the same, only their texts and marks change: removing some crashed Streamer Suite.
        self.menu.aboutToShow.connect(self.refresh)

    def refresh(self):
        state = self.backend.state
        self._new.setEnabled(bool(state["workspace"]) and not state["busy"])
        self._stop.setEnabled(state["busy"])
        for name, (_title, key) in SWITCHES.items():
            self._switches[name].setChecked(bool(state[key]))

    def _clicked(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore()

    def _settings(self):
        self.restore()
        self.backend.settingsRequested.emit()

    def restore(self):
        window = self.window
        states = window.windowStates()
        if states & Qt.WindowState.WindowMinimized:
            window.setWindowStates(states & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.requestActivate()
        if os.name == "nt" and QGuiApplication.platformName() == "windows":
            # As in Streamer Suite: a moment on top brings the window to the front for sure.
            self._place(-1)
            QTimer.singleShot(150, self, lambda: self._place(-2))

    def _place(self, where):
        user32, handle = ctypes.WinDLL("user32"), ctypes.c_void_p(int(self.window.winId()))
        user32.SetWindowPos(handle, ctypes.c_void_p(where), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        if where == -1:
            user32.SetForegroundWindow(handle)

    def hide(self):
        if self.icon is None:
            return
        self.window.hide()
        if not self._told:
            self._told = True
            self.icon.showMessage("Codex AI Offline ยังทำงานอยู่", "กดไอคอนข้างนาฬิกาเพื่อเปิดกลับ หรือคลิกขวาเพื่อออก", self.icon.icon(), 5000)

    def toggle(self):
        if self.icon is not None and self.window.isVisible() and self.window.isActive():
            self.hide()
        else:
            self.restore()

    def tell(self, title, text):
        """A Windows notice, only when the user is not looking at the window."""
        if self.icon is not None and self.backend.state["notify"] and not (self.window.isVisible() and self.window.isActive()):
            self.icon.showMessage(title, text, self.icon.icon(), 5000)

    def close(self):
        if self.icon is not None:
            self.icon.hide()
            self.icon = None
