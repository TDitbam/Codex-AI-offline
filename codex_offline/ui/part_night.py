"""Backend: the mode for 24 hours; the work itself is in core/night.py."""
from PySide6.QtCore import Slot

from ..core import git
from ..core.copies import Copy
from ..core.night import keep_awake, Night
from ..core.ollama import OllamaClient
from ..core.store import new_session
from .common import LEAST_CONTEXT, MAX_ROWS

class NightPart:
    """A part of Backend: no object of its own. Signals and properties are in backend.py."""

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
                     state["start_command"],
                     self._new_web("\n".join([goal, self._plan.goal] + [step["text"] for step in self._plan.shown()])) if state["web"] else None, state["free"], state["go_on"],
                     state["helper"], state["think"] if any(model["name"] == state["helper"] and model["thinking"] for model in self._models) else None, state["push_first"])

    @Slot(str)
    def setStart(self, command):
        """How the program is started; "" means that the app finds it out."""
        if self._state["mode"] != "chat" and self.workspace is not None and not self._state["busy"]:
            self.store.set("starts", {**self.store.settings["starts"], str(self.workspace.root): command.strip()})
            self._update(start_command=command.strip())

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

    # ----- back to a backup -----

    @Slot()
    def refreshBackups(self):
        workspace = self.workspace
        if self._state["mode"] != "night" or workspace is None:
            return

        def done(rows, error):
            if self.workspace is workspace:
                self._update(backups=rows or [], **({"night_note": str(error)} if error else {}))

        self._background(lambda: git.backups(workspace), done)

    @Slot(str)
    def goBack(self, name):
        """The user read the warning and agreed."""
        if self._state["mode"] != "night" or self._state["busy"] or self.workspace is None:
            return
        if self._state["dirty"]:
            self._update(night_note="บันทึกไฟล์ที่เปิดแก้อยู่ก่อน")
            return
        workspace = self.workspace

        def done(result, error):
            if error is not None:
                text = str(error)
            else:
                text = "ย้อนแล้ว %d ไฟล์ ของก่อนย้อนอยู่ที่ tag %s รายการงานเดิมไม่ตรงกับไฟล์แล้ว กดแตกงานใหม่ก่อนเริ่ม" % result
                self._add_row("notice", text=text)
                self._save()
            self._update(busy=False, status="", night_note=text)
            if self._state["file"]:
                self.openFile(self._state["file"])
            self._show_undo()
            self.refreshFiles()
            self.refreshProject()
            self.refreshBackups()

        self._update(busy=True, status="กำลังย้อน...", night_note="")
        self._worker = self._background(lambda: git.go_back(workspace, name), done)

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
