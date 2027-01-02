"""Backend: the three modes, the project folder, its files and the editor."""
import logging

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QGuiApplication

from ..core import worklog
from ..core.night import Plan
from ..core.project import create_rules, rules_file, suggest_start, suggest_test
from ..core.workspace import ToolError, Workspace
from .common import MODES, WEB
from .text import Highlighter

log = logging.getLogger("codex")


class ProjectPart:
    """A part of Backend: no object of its own. Signals and properties are in backend.py."""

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
