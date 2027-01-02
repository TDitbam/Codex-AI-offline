"""Starts Qt Quick and shows the window."""
import logging
import logging.handlers
import os
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QtMsgType, QUrl, qInstallMessageHandler
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy
from PySide6.QtQml import QQmlApplicationEngine, QQmlNetworkAccessManagerFactory, qmlRegisterSingletonInstance
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import __version__
from ..core.elevation import FLAG, is_admin, start_as_admin
from ..core.store import Store, data_dir
from ..core.single import Single
from ..core.voice import CLIPS, PHRASES, SYSTEMS
from .backend import Backend
from .tray import Tray

QML_DIR = Path(__file__).parent / "qml"
APP_ID = "TDitbam.CodexAIOffline"      # the same in installer_script.iss
log = logging.getLogger("codex")


class OfflineNetwork(QQmlNetworkAccessManagerFactory):
    """QML never needs the network: send every request to a closed port."""

    def create(self, parent):
        manager = QNetworkAccessManager(parent)
        manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.HttpProxy, "127.0.0.1", 9))
        return manager


def _qt_message(kind, _context, message):
    """Handle Qt messages and show critical errors in a QMessageBox."""
    from ..core.store import data_dir
    
    serious = kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg)
    
    if serious:
        # Get the main window to show the error dialog
        app_instance = QGuiApplication.instance()
        
        # Try to get a reference to the main window from the engine or app
        def find_window():
            try:
                for obj in dir(app_instance):
                    attr = getattr(app_instance, obj)
                    if isinstance(attr, QQuickWindow):
                        return attr
            except Exception:
                pass
            return None
        
        window = find_window()
        
        # If we have a window, show the error dialog
        if window is not None:
            try:
                QMessageBox.critical(window, "Codex AI Offline - ข้อผิดพลาดสำคัญ", 
                                   f"เกิดข้อผิดพลาด:\n\n{message}\n\nรายละเอียดเพิ่มเติมอยู่ในไฟล์ {data_dir()}/app.log",
                                   QMessageBox.Ok)
            except Exception:
                pass  # Can't show dialog if window is already closed
        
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
    if native:
        # Without a name of its own, Windows shows the icon of Python in the taskbar.
        import ctypes
        ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))
    app = QGuiApplication.instance() or QApplication(argv + (["-platform", "windows:menus=none"] if native else []))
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
        tray = Tray(backend, window)
        result["tray"] = tray.icon is not None
        result["models"] = backend.state["models"]
        result["screenshot"] = window.grabWindow().save(str(Path(folder) / "window.png"))
        result["command"] = Workspace(folder).run_command("Get-ChildItem env: | ForEach-Object { $_.Name + '=' + $_.Value }")
        result["clips"] = all((CLIPS / (key + ".wav")).is_file() for key in PHRASES)
        result["admin"] = is_admin()
        result["frozen"] = bool(getattr(sys, "frozen", False))
        result["ok"] = result["screenshot"] and result["clips"] and result["command"][0] == 0
        tray.close()
        backend.set_tray(False)
        window.close()
        del engine
    except Exception:
        result["error"] = traceback.format_exc()
    Path(report).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if result["ok"] else 1


def check_itself():
    """"--self-test" without more: no window on the screen, and the result as text. For who works on this program."""
    import json
    import tempfile
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        report = Path(folder) / "report.json"
        code = self_test(report, folder)
        result = json.loads(report.read_text(encoding="utf-8"))
    say("Codex AI Offline %s: the self-test is ok, the program starts." % __version__ if code == 0 else "The self-test FAILED:\n" + str(result.get("error") or result))
    return code


def say(text):
    if sys.stdout is not None:      # None in the EXE and under pythonw
        print(text, flush=True)


def somebody_there():
    """Can a person answer a question now? Not when a test or an AI started us without a keyboard."""
    if sys.stdin is None:       # the EXE and pythonw: opened with the mouse
        return True
    try:
        import ctypes
        import msvcrt
        return bool(ctypes.WinDLL("kernel32").GetConsoleMode(ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno())), ctypes.byref(ctypes.c_uint32())))      # isatty() is also true for NUL
    except (ImportError, OSError, ValueError, AttributeError):
        return False


def replace_other(single):
    """Another version is open: the user decides whether it gives its place to this one. True when it did."""
    try:
        other = (data_dir() / "running.txt").read_text(encoding="utf-8").strip()
    except OSError:
        other = ""      # before 0.12.6
    if os.name != "nt" or other == __version__ or not somebody_there():
        return False
    import ctypes
    box = ctypes.WinDLL("user32").MessageBoxW
    name = "ตัวเก่า" + (" (v%s)" % other if other else "")
    if box(None, "%s ยังเปิดอยู่ ปิดแล้วเปิด v%s แทนไหม\n\nถ้า AI กำลังทำงานอยู่ งานขั้นที่ค้างจะหยุดและถูกย้อน" % (name, __version__), "Codex AI Offline", 0x24) != 6:      # question; 6: yes
        return False
    if single.ask_to_leave() and single.take(25) == "first":
        return True
    box(None, "%s ปิดเองไม่ได้ ให้คลิกขวาที่ไอคอนข้างนาฬิกา เลือก \"ออกจากโปรแกรม\" แล้วเปิดใหม่อีกครั้ง" % name, "Codex AI Offline", 0x40)
    return False


def tidy_copies():
    """run.bat starts each version from a folder of its own in ".run"; the older ones are not needed any more."""
    here = Path(__file__).resolve().parents[2]
    if here.parent.name == ".run":
        for other in here.parent.iterdir():
            if other.is_dir() and other != here:
                shutil.rmtree(other, ignore_errors=True)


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
    if "--self-test" in sys.argv[1:]:
        return check_itself()
    setup_logging()
    store = Store()
    if hand_over(store, sys.argv[1:]):
        return 0
    single = Single(data_dir())
    found = single.take(10 if FLAG in sys.argv else 0)      # the copy that asked for admin rights is still closing
    if found == "running" and replace_other(single):
        found = "first"
    if found != "first":
        say("Codex AI Offline is already open, so this second copy ends at once. This is not an error. To check the program without a window: main.py --self-test")
        if found == "refused":
            import ctypes
            ctypes.WinDLL("user32").MessageBoxW(None, "โปรแกรมเปิดอยู่แล้วด้วยสิทธิ์ admin เปิดได้จากไอคอนข้างนาฬิกา", "Codex AI Offline", 0x40)
        return 0
    tidy_copies()
    app, engine, backend = create(sys.argv, store)
    tray = Tray(backend, engine.rootObjects()[0])
    single.listen(lambda: backend._post("call", backend.showRequested.emit), lambda: backend._post("call", backend.requestExit))
    (data_dir() / "running.txt").write_text(__version__, encoding="utf-8")
    backend.voice.say("app_admin" if is_admin() else "app_ready")
    backend.refreshModels()
    backend.check_update_daily()
    try:
        return app.exec()
    finally:
        tray.close()
        single.close()
        backend.shutdown()
        del engine  # before the backend, or bindings complain
