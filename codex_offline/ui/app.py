"""Starts Qt Quick and shows the window."""
import logging
import logging.handlers
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QtMsgType, QUrl, qInstallMessageHandler
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy
from PySide6.QtQml import QQmlApplicationEngine, QQmlNetworkAccessManagerFactory, qmlRegisterSingletonInstance
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtQuickControls2 import QQuickStyle

from ..core.elevation import FLAG, is_admin, start_as_admin
from ..core.store import Store, data_dir
from ..core.remote import PAGES, WEB
from ..core.voice import CLIPS, PHRASES, SYSTEMS
from .backend import Backend

QML_DIR = Path(__file__).parent / "qml"
log = logging.getLogger("codex")


class OfflineNetwork(QQmlNetworkAccessManagerFactory):
    """QML never needs the network: send every request to a closed port."""

    def create(self, parent):
        manager = QNetworkAccessManager(parent)
        manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.HttpProxy, "127.0.0.1", 9))
        return manager


def _qt_message(kind, _context, message):
    serious = kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg)
    logging.getLogger("codex.qt").log(logging.WARNING if serious else logging.DEBUG, message)


def setup_logging():
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handlers = [logging.handlers.RotatingFileHandler(folder / "app.log", maxBytes=500_000, backupCount=1, encoding="utf-8")]
    if sys.stderr is not None:  # None under pythonw
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create(argv, store=None):
    """(application, engine, backend); the window is the engine's first root object."""
    qInstallMessageHandler(_qt_message)
    QQuickStyle.setStyle("Basic")
    if "--graphics=software" in argv:
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    # Same as Streamer Suite: native menus crash with a Qt Quick window on Qt 6.10.
    native = os.name == "nt" and not os.environ.get("QT_QPA_PLATFORM")
    app = QGuiApplication.instance() or QGuiApplication(argv + (["-platform", "windows:menus=none"] if native else []))
    app.setApplicationName("Codex AI Offline")
    app.setWindowIcon(QIcon(str(Path(__file__).parent / "icon.ico")))
    font = QFont(["Segoe UI", "Leelawadee UI"])
    font.setPixelSize(13)
    app.setFont(font)
    backend = Backend(store)
    qmlRegisterSingletonInstance(Backend, "CodexOffline", 1, 0, "Backend", backend)
    engine = QQmlApplicationEngine()
    engine.offline_network = OfflineNetwork()  # keep a reference: Qt does not own it
    engine.setNetworkAccessManagerFactory(engine.offline_network)
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("เปิดหน้าจอไม่ได้ ดูรายละเอียดใน %s" % (data_dir() / "app.log"))
    return app, engine, backend


def self_test(report, folder):
    """Used on a fresh build: load the window, run a command, write what happened as JSON."""
    import json
    import time
    import traceback

    from ..core.workspace import Workspace
    result = {"ok": False}
    try:
        store = Store(Path(folder) / "data")
        store.settings["tts_off"] = list(SYSTEMS)  # a build makes no noise
        app, engine, backend = create([sys.argv[0]], store)
        backend.pickWorkspace(QUrl.fromLocalFile(folder))
        backend.refreshModels()
        end = time.monotonic() + 3
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        window = engine.rootObjects()[0]
        result["models"] = backend.state["models"]
        result["screenshot"] = window.grabWindow().save(str(Path(folder) / "window.png"))
        result["command"] = Workspace(folder).run_command("Get-ChildItem env: | ForEach-Object { $_.Name + '=' + $_.Value }")
        result["clips"] = all((CLIPS / (key + ".wav")).is_file() for key in PHRASES)
        result["web"] = all((WEB / name).is_file() for name, _kind in PAGES.values())
        result["admin"] = is_admin()
        result["frozen"] = bool(getattr(sys, "frozen", False))
        result["ok"] = result["screenshot"] and result["clips"] and result["web"] and result["command"][0] == 0
        window.close()
        del engine
    except Exception:
        result["error"] = traceback.format_exc()
    Path(report).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if result["ok"] else 1


def hand_over(store, arguments):
    """True if the user wants admin rights and an elevated copy now runs instead of this one."""
    if not store.settings["run_as_admin"] or is_admin() or FLAG in arguments:
        return False
    if start_as_admin(arguments):
        return True
    log.warning("No administrator rights; starting normally")
    return False


def main():
    if sys.argv[1:2] == ["--self-test"] and len(sys.argv) == 4:
        return self_test(sys.argv[2], sys.argv[3])
    setup_logging()
    store = Store()
    if hand_over(store, sys.argv[1:]):
        return 0
    app, engine, backend = create(sys.argv, store)
    backend.voice.say("app_admin" if is_admin() else "app_ready")
    backend.refreshModels()
    if store.settings["remote"]:
        backend.setRemote(True)
    try:
        return app.exec()
    finally:
        backend.shutdown()
        del engine  # before the backend, or bindings complain
