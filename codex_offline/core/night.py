"""opencode works day and night: first the jobs of the owner, then improvements it finds itself.

This is the loop of loop.py with opencode as the worker, and the things that make it go on alone:
the jobs are on disk, missing or red tests are its first job and never a reason to stop, a crashed
or hanging opencode is started again, and without Ollama it waits. Each job stays completely or is
taken back completely.
"""
import hashlib
import json
import logging
import re
import threading
import uuid

from . import git, opencode
from .agent import TEST_TIMEOUT
from .check import new_problems
from .loop import _RULES, _SKIP, _TEST_FILE, GOAL, KEPT, LONGEST_WAIT, NOTHING, RECORD, TITLE, UNDONE, Broken, Loop
from .ollama import Cancelled, OllamaClient, OllamaError
from .project import suggest_test
from .store import _read, _write
from .workspace import ToolError, decode
from .worklog import FOLDER

log = logging.getLogger("codex")
WAITING, DOING, DONE, FAILED = "waiting", "doing", "done", "failed"
MAX_TRIES = 3           # of one job, then the next one gets its turn
MAX_REPAIRS = 2         # times a job is sent back because something is broken
MAX_JOBS, MAX_TEXT, MAX_LINES = 200, 4000, 30
LONGEST_JOB = 1800      # seconds for one go of opencode
_ONE_TEST = re.compile(r"^\s*(?:async\s+)?(?:def\s+test|func\s+Test|(?:it|test)\s*[(.]|#\[test\]|@Test\b|\[(?:Fact|Test|TestMethod|Theory)\b)", re.M)
DO = """You work on this project alone while the owner is away. Nobody can answer questions, so decide yourself. Do this job completely:
{task}

{goal}- Read the code it is about first. Then change the files; do not only describe the change.
- Add tests for it and run them. Never delete, skip or weaken existing tests to make them pass.
- Never start something that waits for input or runs forever. To test such code, replace input so that it ends with an exception such as EOFError, or move the logic into a function.
- There is no internet: use only what is installed. Do not use Git.
- Try things with a short command, not with extra files. You cannot delete files: write empty content into a file you made by mistake, then it is removed for you.
- At the end answer in Thai language (ภาษาไทย) with one to three short sentences: what works now. Say honestly what does not."""
TESTS = "โปรเจกต์นี้ยังไม่มีเทสต์ เขียนเทสต์ให้พฤติกรรมสำคัญของโค้ดที่มีอยู่จริง รันให้ผ่าน และแก้บั๊กที่เจอในโค้ด ถ้าเป็น Python ใช้ unittest ในไฟล์ test_*.py ที่โฟลเดอร์หลัก"
RED = "เทสต์ของโปรเจกต์ไม่ผ่าน หาสาเหตุแล้วแก้โค้ดให้ผ่าน ห้ามลบหรือข้ามเทสต์ คำสั่งเทสต์คือ %s"
REPAIR = """The job is not finished. This is wrong now:
{problems}

Repair it in the files now. Never delete, skip or weaken tests. Then answer in Thai with one or two short sentences."""
IDLE = "You have not changed any file. If the job really needs no change, explain why in one Thai sentence. Otherwise do it now in the files."
REVIEW = """Check your own work before the owner sees it. The job was:
{task}

Go through every single requirement of the job. Look at the code as it is now and try it with small examples, also unusual ones: empty, zero, negative, several in a row. Correct everything that is missing or wrong. Write empty content into files you only made to try something; they are removed for you. Then answer in Thai language (ภาษาไทย) with one to three short sentences: what works now."""


class Stumbled(Exception):
    """opencode crashed or hung; the text says how."""


class Queue:
    """The jobs of one project, on disk. Any thread."""

    def __init__(self, folder, root):
        self._path = folder / "queue" / (hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:24] + ".json")
        self._lock = threading.Lock()
        saved = _read(self._path) or {}
        self.jobs = [{"id": str(job["id"]), "text": job["text"], "state": job["state"] if job.get("state") in (DONE, FAILED) else WAITING,
                      "note": str(job.get("note") or ""), "tries": job["tries"] if type(job.get("tries")) is int else 0}
                     for job in saved.get("jobs") or [] if isinstance(job, dict) and job.get("id") and isinstance(job.get("text"), str)]
        self.talk = [{"who": str(entry["who"]), "text": str(entry["text"])} for entry in saved.get("talk") or []
                     if isinstance(entry, dict) and entry.get("who") and entry.get("text")]     # what two models said to each other, see pair.py
        self.interrupted = bool(saved.get("working"))      # the app or the PC stopped in the middle of a job
        self._working = False

    def _save(self):
        _write(self._path, {"jobs": self.jobs, "working": self._working, "talk": self.talk})

    def add(self, text):
        text = text.strip()[:MAX_TEXT]
        with self._lock:
            if not text or len(self.jobs) >= MAX_JOBS:
                return False
            self.jobs.append({"id": uuid.uuid4().hex, "text": text, "state": WAITING, "note": "", "tries": 0})
            self._save()
        return True

    def remove(self, job_id):
        """Not the one that is being done."""
        with self._lock:
            self.jobs = [job for job in self.jobs if job["id"] != job_id or job["state"] == DOING]
            self._save()

    def next(self):
        with self._lock:
            return next((dict(job) for job in self.jobs if job["state"] == WAITING), None)

    def mark(self, job_id, **values):
        with self._lock:
            for job in self.jobs:
                if job["id"] == job_id:
                    job.update(values)
            self._save()

    def working(self, on):
        with self._lock:
            self._working = on
            self._save()

    def say(self, who, text):
        if text.strip():
            with self._lock:
                self.talk = (self.talk + [{"who": who, "text": text.strip()[:2500]}])[-MAX_LINES:]
                self._save()

    def shown(self):
        with self._lock:
            return [dict(job) for job in self.jobs]


def weakened(workspace):
    """What the running task did to tests and to files that belong to the owner, as sentences for opencode."""
    first, last = {}, {}
    for change in workspace.current_changes():
        first.setdefault(change.path, change.before)
        last[change.path] = change.after
    found = []
    for path, before in first.items():
        after, name = last[path], path.rsplit("/", 1)[-1].lower()
        if before == after:
            continue
        if path.lower().startswith((FOLDER + "/", ".github/", ".codex/", ".claude/")) or name in _RULES:
            found.append("%s belongs to the owner: put back its old content." % path)
        elif before is not None and _TEST_FILE.search(path.lower()):
            try:
                old, new = decode(before).text, decode(after).text if after is not None else ""
            except ToolError:
                continue
            if len(_ONE_TEST.findall(new)) < len(_ONE_TEST.findall(old)):
                found.append("%s has fewer tests than before: put the removed tests back." % path)
            if len(_SKIP.findall(new)) > len(_SKIP.findall(old)):
                found.append("%s skips tests now: do not skip them." % path)
    return found


class Night(Loop):
    """Same outside as Loop. ``think`` is True or False here."""

    def __init__(self, client, workspace, emit, model, num_ctx, test_command, think, goal, queue, home, partner=""):
        super().__init__(client, workspace, emit, model, num_ctx, test_command, think, goal, partner=partner, partner_think=think)
        self.queue, self.home = queue, home
        self._given, self._green, self._owner, self._tried = bool(self.test_command), None, False, 0
        self._there = None      # files that were there before the running job

    # ----- the worker -----

    def _opencode(self, text, model, cancel, session=""):
        """One go of opencode; what it changed belongs to the running task, also after Stop or a crash."""
        before = self.workspace.snapshot(cancel)
        try:
            self.client.unload(model)       # a second copy of the model does not fit beside it
        except OllamaError as error:
            log.info("Could not unload the model: %s", error)
        try:
            session, answer, problem = opencode.run(text, self.workspace.root, model, self.num_ctx, self._think[model], self.home, self.emit, cancel, session, LONGEST_JOB)
        finally:
            self._sweep()
            paths, lost = self.workspace.adopt(before)
            if paths:
                self.emit("opencode_changed", paths)
            if lost:
                self.emit("notice", "ไฟล์ใหญ่ที่เปลี่ยนไปและย้อนไม่ได้: " + ", ".join(lost[:10]))
        if problem:
            raise Stumbled(problem)
        return session, answer

    def _sweep(self):
        """Remove files that this job made and then emptied: opencode itself may not delete."""
        for name in self.workspace.file_names() if self._there is not None else ():
            full = self.workspace.root / name
            try:
                if name not in self._there and full.name not in ("__init__.py", ".gitkeep", ".nojekyll") and full.stat().st_size == 0:
                    full.unlink()
            except OSError as error:
                log.info("An empty file could not be removed: %s", error)

    # Loop plans with these two; here the planner is opencode as well, and it must not change anything.
    def _agent(self, cancel, plan_only):
        return None

    def _run(self, agent, history, model, cancel):
        self.workspace.begin_task()
        try:
            text = history[-1]["content"].replace("with outline, search_text and read_file", "with your tools")
            return self._opencode(text + "\n\nDo not change any file now.", model, cancel)[1]
        finally:
            self._take_back()

    def _say(self, model, messages, length, cancel):
        """With an Ollama of our own: the usual one may be closed during the night."""
        server = opencode.Server(min(self.num_ctx, opencode.MAX_CONTEXT), cancel)
        try:
            answer, _stats = OllamaClient(server.url).chat(model, messages, None, {"num_predict": length, "temperature": 0.1},
                                                           False if self._think[model] is not None else None, None, None, cancel)
            return answer["content"].strip()
        finally:
            server.close()

    # ----- tests -----

    def _look_for_tests(self):
        if not self._given:
            self.test_command = suggest_test(self.workspace)

    def _check(self, cancel):
        """(are they green, output); (None, "") without tests."""
        self._look_for_tests()
        if not self.test_command:
            return None, ""
        self.emit("doing", "กำลังรันเทสต์...")
        code, output = self.workspace.run_command(self.test_command, cancel, TEST_TIMEOUT)
        self.emit("tool", {"text": "%s  %s" % ("เทสต์ผ่าน" if code == 0 else "เทสต์ไม่ผ่าน", self.test_command), "ok": code == 0,
                           "detail": "exit code %s\n%s" % (code, output)})
        return code == 0, output

    def _wrong(self, cancel, must_be_green):
        """Everything that is broken now, for opencode to read; "" when the work may stay."""
        found = weakened(self.workspace) + new_problems(self.workspace, cancel)
        green, output = self._check(cancel)
        # Tests that were red before the job say nothing about it.
        if green is False and (must_be_green or self._green is not False):
            found.append("The tests fail: %s\n%s" % (self.test_command, output[-3000:]))
        elif green is None and must_be_green:
            found.append("There are still no tests that can be run.")
        return "\n".join(found), green

    # ----- one job -----

    def _improve(self, task, cancel):
        setup = task == TESTS or task == RED % self.test_command
        self._speak(self.model, "งานที่ %d" % self.number)
        session, said = self._opencode(DO.format(task=task, goal=GOAL % self.goal if self.goal and not self._owner else ""), self.model, cancel)
        if not self.workspace.current_diff():
            session, said = self._opencode(IDLE, self.model, cancel, session)
            if not self.workspace.current_diff():
                return NOTHING, self._line(said) or "ไม่ได้ลงมือทำ"
        reviewed = setup
        for repair in range(MAX_REPAIRS + 1):
            wrong, green = self._wrong(cancel, setup)
            if not wrong and not reviewed:
                reviewed = True
                self.emit("doing", "งานที่ %d: ให้ตรวจงานตัวเอง" % self.number)
                session, said = self._opencode(REVIEW.format(task=task), self.model, cancel, session)
                wrong, green = self._wrong(cancel, setup)
            if not wrong:
                break
            if repair == MAX_REPAIRS:
                return UNDONE, "%s (ยังพัง: %s)" % (self._line(said), self._line(wrong)[:200])
            self.emit("doing", "งานที่ %d: ให้แก้จุดที่พัง" % self.number)
            session, said = self._opencode(REPAIR.format(problems=wrong), self.model, cancel, session)
        diff = self.workspace.current_diff()
        if not diff:
            return NOTHING, self._line(said)
        if not self._owner and not setup:
            # Nobody asked for this change, so a second look decides whether it is worth keeping.
            self._speak(self.partner, "งานที่ %d: ตรวจทาน" % self.number)
            word, reason = self._judge(task, diff, self._line(said), cancel)
            self.emit("tool", {"text": "ตรวจทาน  " + ("ผ่าน" if word == "KEEP" else "ไม่ผ่าน"), "ok": word == "KEEP", "detail": reason})
            if word != "KEEP":
                return UNDONE, "%s (ตรวจทาน: %s)" % (self._line(said), reason[:200])
        self._green = green
        return KEPT, self._line(said)

    def _line(self, text):
        """For the owner. Small models sometimes slip into Chinese; then the changed files say more."""
        if re.search("[\u4e00-\u9fff]", text):
            return "เสร็จแล้ว แก้ไฟล์: " + ", ".join(sorted({change.path for change in self.workspace.current_changes()})[:10])
        return " ".join(text.split())[:300]

    def _job(self, task, cancel):
        """(result, text) of one round; the files are as before unless the result is KEPT."""
        box, emit = {}, self.emit

        def listen(kind, value=None):
            if kind == "round_end":
                box.update(value)
            emit(kind, value)
        self.emit = listen
        self.queue.working(True)
        number, self._there = self.number, set(self.workspace.file_names())
        try:
            self._round(task, cancel)
        except Stumbled:
            self.number = number    # this round did not happen
            raise
        finally:
            self.emit, self._there = emit, None
            self.queue.working(False)
        return box["result"], box["text"].split(" → ", 1)[-1]

    def _serve(self, job, cancel):
        """One job of the owner."""
        self._owner, tries, state, note = True, job["tries"] + 1, WAITING, job["note"]
        self.queue.mark(job["id"], state=DOING)
        self.emit("jobs")
        try:
            result, note = self._job(job["text"], cancel)
            state = DONE if result == KEPT else WAITING if tries < MAX_TRIES else FAILED
            if result == NOTHING:
                state = FAILED      # asking again changes nothing
        except Stumbled as error:
            note, state = str(error), WAITING if tries < MAX_TRIES else FAILED
            self.emit("notice", "%s %s" % (error, "จะเปิดใหม่แล้วทำงานนี้อีกครั้ง" if state == WAITING else "งานนี้พลาด %d ครั้งแล้ว จึงข้ามไปก่อน" % tries))
        except (OllamaError, Cancelled, Broken):
            tries -= 1              # not the fault of the job
            raise
        finally:
            self._owner = False
            self.queue.mark(job["id"], state=state, note=note, tries=tries)
            self.emit("jobs")

    def _own_idea(self, cancel):
        try:
            self._job(self._tasks[0], cancel)
        except Stumbled as error:
            self._tried += 1
            self.emit("notice", "%s จะเปิดใหม่แล้วทำต่อ" % error)
            if self._tried < 2:
                return
        self._tried = 0
        self._tasks.pop(0)

    # ----- the whole night -----

    def _start(self, cancel):
        try:
            if self.queue.interrupted:
                aside = git.set_aside(self.workspace)
                self.emit("notice", "ครั้งก่อนหยุดกลางงาน " + ("เก็บส่วนที่ทำค้างไว้ใน git stash แล้ว จะทำงานนั้นใหม่" if aside else "ไฟล์อาจถูกแก้ไว้บางส่วน จะทำงานนั้นต่อ"))
                self.queue.working(False)
            self.branch = git.start_branch(self.workspace)
        except ToolError as error:
            raise Broken(str(error)) from error
        self.emit("notice", "งานที่ผ่านจะบันทึกใน Git branch %s ของเดิมไม่ถูกแตะ" % self.branch if self.branch else
                  "โฟลเดอร์นี้ไม่ได้ใช้ Git งานที่ผ่านจะอยู่ในไฟล์เลย ย้อนได้ด้วยปุ่มย้อนจนกว่าจะปิดโปรแกรม")
        self._green, _output = self._check(cancel)
        if self._green is None:
            self._tasks.append(TESTS)
        elif not self._green:
            self._tasks.append(RED % self.test_command)
        return bool(self._tasks)

    def run(self, cancel):
        setup, delay = self._start(cancel), 10
        try:
            while not self._off.is_set():
                try:
                    job = self.queue.next()
                    if setup:
                        self._own_idea(cancel)
                        setup = self._tried > 0     # once more after a crash; if it cannot be done, the jobs go on without tests
                    elif job:
                        self._serve(job, cancel)
                    elif self._tasks:
                        self._own_idea(cancel)
                    else:
                        self._plan_unless_off(cancel)
                    delay = 10
                except Stumbled as error:           # while planning
                    self.emit("notice", "%s จะเปิดใหม่แล้วทำต่อ" % error)
                    self._wait(5, cancel)
                except OllamaError as error:
                    self.emit("notice", "Ollama มีปัญหา จะลองใหม่ใน %d วินาที: %s" % (delay, error))
                    self._wait(delay, cancel)
                    delay = min(delay * 2, LONGEST_WAIT)
        finally:
            self._commit([], "AI loop: record of the rounds")
            self.emit("notice", self.summary())

    def _wait(self, seconds, cancel):
        """A new job of the owner ends the pause between two searches for work."""
        for _second in range(int(seconds)):
            if self._empty and self.queue.next():
                return
            super()._wait(1, cancel)
            if self._off.is_set():
                return

    def summary(self):
        jobs = self.queue.shown()
        lines = ["สรุป: เก็บ %d งาน ย้อน %d งาน ไม่ได้แก้ %d งาน" % (self.counts[KEPT], self.counts[UNDONE], self.counts[NOTHING])]
        for state, title in ((DONE, "งานของคุณที่เสร็จ"), (FAILED, "งานของคุณที่ทำไม่สำเร็จ"), (WAITING, "ยังไม่ได้ทำ")):
            chosen = [job for job in jobs if job["state"] == state]
            if chosen:
                lines += ["", title + ":"] + ["- %s%s" % (job["text"][:TITLE].replace("\n", " "), " → " + job["note"][:200] if job["note"] else "") for job in chosen[-20:]]
        return "\n".join(lines + ["", "รายละเอียดทุกงานอยู่ที่ " + RECORD])
