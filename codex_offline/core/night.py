"""The mode for 24 hours: the owner says what they want, agrees to a list of steps, and opencode does one after the other.

Nothing runs without a goal and a list the owner agreed to. Every step is judged by facts first: the app
looks for broken code and starts the program. Tests are not run. What is not good enough is taken back completely, also after a
power cut and without Git, see copies.py. When the list is done, the AI thinks of the
next steps itself and goes on until the owner stops it (``go_on``); without that it stops there.

One small, fast model plays two people who do not see each other's thoughts: one writes the code, the other
looks for what the first one made up. After STRIKES times that something is wrong, the larger ``helper``
does the step alone from the start; then the two go on. Before that, after STOP_GUESSING times, the small one
has to find the cause and a solution, also on the internet, before it may change a file again.

night_texts.py    what is said to the models
night_plan.py     the list of steps
night_checks.py   facts without an AI
night_worker.py   opencode, models, taking back
The names of these four can be used from here too.
"""
import logging
import re
from datetime import datetime

from . import git
from .night_checks import _text, CRASH, RUNS, SILENT, try_start
from .night_plan import DOING, DONE, FAILED, is_new, MAX_DIFF, MAX_STEPS, Plan, steps_in, unwanted, verdict, WAITING
from .night_texts import CORRECT, CRITIC, DO, FREE, IDLE, INSTALLED, JUDGE, LIST_NOW, LOOK_FOR, MORE, NO_GOAL, PLAN, REFEREE, REPAIR, REPAIR_FIRST, SURE, VERIFY
from .night_worker import Broken, STRIKES, Stuck, Stumbled, Worker
from .ollama import Cancelled, OllamaError
from .project import rules_file
from .worklog import clean, FOLDER
from .workspace import ToolError

log = logging.getLogger("codex")
RECORD = FOLDER + "/LOOP.md"
HEAD = "# งานที่ AI ทำเองข้ามคืน\n\nโปรแกรมเขียนไฟล์นี้ ไม่ใช่ AI\n\n"
MAX_TRIES = 2           # of one step, then the next one gets its turn
MAX_REPAIRS = 3         # times a step is sent back because something is broken
MAX_OWN = 5             # steps the AI may think of at once
MAX_BARREN = 10         # times in a row that its own steps brought nothing: twice through LOOK_FOR
LONGEST_WAIT = 300      # seconds between attempts when Ollama does not answer


class Night(Worker):
    """``plan_it`` and ``run`` work on one thread; ``finish`` may be called from any other."""

    def finish(self):
        """Complete the running step, then stop."""
        self._off.set()

    # ----- the list -----

    def plan_it(self, goal, cancel):
        """Read the project and write the steps for the goal. The owner looks at them before anything is done."""
        try:
            self._prepare(cancel)
            runs, _shown = self._look(cancel)
            code = [name for name in self.workspace.file_names() if name.rsplit(".", 1)[-1] in ("py", "js", "ts", "html", "cs", "java", "go", "rs", "cpp", "c", "ps1")]
            facts = ("- Files: %s\n" % ", ".join(code[:40]) if code else "- The folder has no code yet.\n") + self._facts(runs)
            question = PLAN.format(goal=goal, facts=facts, installed=FREE if self.free else INSTALLED)
            self.emit("doing", "AI กำลังอ่านโปรเจกต์และแตกงาน...")
            steps = self._steps_for(question, cancel)
            if steps:
                wanted = self._sift(steps, goal, "(none)", cancel)
                if not wanted:
                    raise Broken("งานที่ AI คิดมาไม่ควรทำสักข้อ ลองบอกเป้าหมายให้ชัดขึ้น เช่น อยากให้กดอะไรแล้วได้อะไร")
                steps = wanted
            if not steps:
                raise Broken("AI แตกงานไม่ได้ ลองบอกให้ชัดขึ้นว่าอยากให้โปรแกรมทำอะไรได้ หรือเพิ่มงานเองทีละข้อ")
            if runs == CRASH or runs == SILENT and self._never_starts():
                steps.insert(0, (REPAIR_FIRST, "เปิดโปรแกรมแล้วใช้งานได้"))
            self.plan.start(goal, steps)
            self.emit("steps")
        except Stumbled as error:
            raise Broken(str(error)) from error
        finally:
            self._close()

    def _sift(self, steps, goal, past, cancel, tell=True):
        """The steps that are worth doing. What is left out is told, so that the owner can add it again."""
        good, dropped = [], []
        for text, check in steps:
            why = unwanted(text, check)
            if why:
                dropped.append("%s → %s" % (text[:160], why))
            else:
                good.append((text, check))
        if good:
            self.emit("doing", "AI อีกคนกำลังค้านว่างานไหนไม่ควรทำ...")
        for step in list(good):
            why = self._objection(step, goal, past, cancel)
            if why:
                good.remove(step)
                dropped.append("%s → %s" % (step[0][:160], why))
        self.emit("tool", {"text": "คนค้าน  ให้ทำ %d ข้อ ตัดออก %d ข้อ" % (len(good), len(dropped)), "ok": True, "detail": "\n".join(dropped)})
        if dropped and tell:
            self.emit("notice", "ตัดงานที่ไม่ควรทำออก %d ข้อ ถ้าอยากได้จริง เพิ่มเองได้:\n%s" % (len(dropped), "\n".join("- " + line for line in dropped)))
        return good

    def _objection(self, step, goal, past, cancel):
        """Why this step does not belong to what the owner wants, or "". Only after the critic said so two times."""
        messages = [{"role": "user", "content": CRITIC.format(goal=goal, past=past, step=step[0], check=step[1] or "it works")}]
        for again in range(2):
            said = self._say(messages, 250, cancel)
            if not re.search(r"\bUNRELATED\W*$", said):
                return ""
            messages += [{"role": "assistant", "content": said}, {"role": "user", "content": SURE}]
        return self._line(re.sub(r"\s*\bUNRELATED\W*$", "", said)) or "ไม่เกี่ยวกับเป้าหมาย"

    def _steps_for(self, question, cancel):
        """[(step, check)] that opencode writes after it read the project."""
        self.workspace.begin_task()
        self.plan.working(True)
        try:
            _session, text = self._opencode(question, cancel, look_only=True)
        finally:
            self._take_back()       # it may only look
            self.plan.working(False)
        steps = steps_in(text)
        if not steps:
            steps = steps_in(self._say([{"role": "user", "content": question}, {"role": "assistant", "content": text or "..."}, {"role": "user", "content": LIST_NOW}], 1500, cancel))
        return steps

    def _think_on(self, cancel):
        """The list is done: the AI decides what comes next. How many steps were added."""
        number, known = self.plan.new_round(), self.plan.known()
        self.emit("round", "คิดงานต่อเอง รอบที่ %d" % number)
        self.emit("doing", "AI กำลังคิดว่าจะทำอะไรต่อ...")
        past = "\n".join("- [%s] %s" % ("done" if state == DONE else "could not be done", text[:120]) for text, state in known[-40:])
        if self.helper and self._nothing >= STRIKES and not self._helping:
            self._nothing = 0
            self.plan.rounds -= 1       # the same look again
            with self._helped("คิดงานต่อ %d รอบแล้วไม่ได้เรื่องใหม่" % STRIKES):
                return self._think_on(cancel)
        try:
            steps = self._steps_for(MORE.format(goal=self.plan.goal or NO_GOAL, past=past or "(none)", facts=self._facts(self._runs), focus=LOOK_FOR[(number - 1) % len(LOOK_FOR)],
                                                count=MAX_OWN, installed=FREE if self.free else INSTALLED), cancel)
        except Stumbled as error:
            self._nothing += 1
            self.emit("round_end", "คิดงานต่อไม่สำเร็จ: %s" % error)
            return 0
        texts, fresh = [text for text, _state in known], []
        for text, check in steps[:MAX_OWN]:
            if is_new(text, texts):
                texts.append(text)
                fresh.append((text, check))
        if fresh:
            fresh = self._sift(fresh, self.plan.goal or NO_GOAL, past or "(none)", cancel, tell=False)
        added = [text for text, check in fresh if self.plan.add(text, check, own=True)]
        self._nothing = 0 if added else self._nothing + 1
        self.emit("steps")
        self.emit("round_end", "AI คิดงานต่อ %d ข้อ:\n%s" % (len(added), "\n".join("- " + text for text in added)) if added else "รอบนี้ AI คิดได้แต่เรื่องที่ทำไปแล้ว จะลองมองเรื่องอื่น")
        return len(added)

    def _never_starts(self):
        """A program with a main() that nobody calls."""
        for name in self.workspace.file_names():
            if name.endswith(".py") and "/" not in name and name in self.start_command:
                try:
                    text = self.workspace.load(name).text
                except (ToolError, OSError):
                    return False
                return bool(re.search(r"(?m)^def main\(", text)) and not re.search(r"(?m)^(?:if __name__|main\()", text)
        return False

    # ----- one step -----

    def _list(self, now):
        return "\n".join("- [%s] %s" % ("NOW" if step["id"] == now else {DONE: "done", FAILED: "could not be done"}.get(step["state"], "later"), step["text"][:200])
                         for step in self.plan.shown())

    def _judge(self, step, runs, said, cancel):
        self.emit("doing", "AI กำลังตรวจทาน...")
        diff = self.workspace.current_diff()
        good, reason = verdict(self._say([{"role": "user", "content": JUDGE.format(
            step=step["text"], check=step["check"] or "the step is done", facts=self._facts(runs),
            did="\n".join(self._did[-25:]) or "(nothing)", claim=said[:1500] or "(nothing)",
            diff=diff if len(diff) <= MAX_DIFF else diff[:MAX_DIFF] + "\n... (cut here)")}], 700, cancel))
        if not good:        # small models like to object: is it about what was ordered?
            seen = self._say([{"role": "user", "content": REFEREE.format(step=step["text"], check=step["check"] or "the step is done", reason=reason, diff=diff[:MAX_DIFF])}], 300, cancel)
            if re.search(r"\bRIGHT\W*$", seen):
                good, reason = True, "คำค้านไม่เกี่ยวกับสิ่งที่สั่ง จึงไม่นับ: %s\n%s" % (reason, seen)
        self.emit("tool", {"text": "ตรวจทาน  " + ("ผ่าน" if good else "ยังไม่ครบ"), "ok": good, "detail": reason})
        return good, reason

    def _really_there(self, step, said, cancel):
        """(is it true that nothing has to be done, reason). Without a helper the word of the AI counts, as nobody could do it better."""
        if not self.helper:
            return True, ""
        self.emit("doing", "AI อีกคนกำลังตรวจว่ามีอยู่แล้วจริงไหม...")
        _session, answer = self._opencode(VERIFY.format(step=step["text"], claim=said[:800]), cancel)
        true, reason = verdict(answer)
        self.emit("tool", {"text": "ตรวจว่ามีอยู่แล้ว  " + ("จริง" if true else "ไม่จริง"), "ok": true, "detail": reason})
        return true, reason

    def _improve(self, step, cancel):
        """(done?, text for the owner)"""
        rules = rules_file(self.workspace)
        first = step["text"] == REPAIR_FIRST
        if first:       # the state before the step must not count as an excuse
            self._runs = None if self._runs is None else RUNS
        facts = "What the app knows now:\n" + self._trouble if first and self._trouble else ""
        if step["tries"] and step["note"]:
            facts += "Somebody tried this step before and it was taken back: %s\nDo it in another way.\n" % step["note"][:400]
        session, said = self._opencode(DO.format(goal=self.plan.goal or step["text"], steps=self._list(step["id"]), step=step["text"], check=step["check"] or "the step is done", facts=facts, installed=FREE if self.free else INSTALLED,
                                                 rules="\n- Follow the owner's rules in %s." % rules if rules else ""), cancel)
        if not self.workspace.current_diff():
            session, said = self._opencode(IDLE, cancel, session)
        reviewed = False
        for repair in range(MAX_REPAIRS + 2):
            wrong, runs = self._wrong(cancel)
            if not wrong:
                if not self.workspace.current_diff():
                    true, reason = self._really_there(step, said, cancel) if "ALREADY" in said.upper() and not first else (True, "")
                    if self.helper and not self._helping and not first and not (true and "ALREADY" in said.upper()):
                        self._strike(reason or "บอกว่าทำแล้ว แต่ไม่ได้แก้ไฟล์")
                        problem = "Nothing was changed, but the step is not in the code. " + reason
                        session, said = self._opencode(self._next_try(problem, REPAIR.format(problems=problem)), cancel, session)
                        continue
                    if not true:
                        return False, self._line(reason) or "บอกว่ามีแล้ว แต่ไม่มีจริง"
                    return "ALREADY" in said.upper() or first, "มีอยู่แล้ว: " + self._line(said.split(":", 1)[-1]) if "ALREADY" in said.upper() else self._line(said) or "ไม่ได้ลงมือทำ"
                good, reason = self._judge(step, runs, said, cancel)
                if good:
                    self._runs = runs
                    return True, self._line(said)
                self._strike("ตรวจทานไม่ผ่าน: " + reason)
                if reviewed and (self._helping or not self.helper):
                    return False, "ตรวจทานไม่ผ่าน: " + self._line(reason)
                reviewed, text = True, self._next_try(reason, CORRECT.format(reason=reason))
                self.emit("doing", "AI กำลังแก้ตามที่ตรวจทาน...")
            elif repair >= MAX_REPAIRS:
                return False, "ยังพัง: " + self._line(wrong)
            else:
                self._strike("ยังพัง: " + wrong)
                text = self._next_try(wrong, REPAIR.format(problems=wrong))
                self.emit("doing", "AI กำลังแก้จุดที่พัง...")
            session, said = self._opencode(text, cancel, session)
        return False, "แก้หลายรอบแล้วยังไม่ผ่าน"

    def _line(self, text):
        """For the owner. Small models sometimes slip into Chinese; then the changed files say more."""
        if re.search("[\u4e00-\u9fff]", text):
            return "แก้ไฟล์: " + ", ".join(sorted({change.path for change in self.workspace.current_changes()})[:10])
        return " ".join(text.replace("*", "").replace("#", "").split())[:300]

    def _serve(self, step, cancel):
        """Do one step; the files are as before unless it is good."""
        number = [other["id"] for other in self.plan.shown()].index(step["id"]) + 1
        self.emit("round", "ขั้นที่ %d: %s" % (number, step["text"]))
        self.plan.mark(step["id"], state=DOING)
        self.emit("steps")
        self.workspace.begin_task()
        self.plan.working(True)
        self._there, self._wanted = set(self.workspace.file_names()), self.plan.goal + " " + step["text"] + " " + step["check"]
        before, state, tries, note, good = self._runs, WAITING, step["tries"] + 1, step["note"], False
        if self._strike_step != step["id"]:
            self._strike_step, self._strikes = step["id"], 0
        self._did, self._wrongs = [], []
        try:
            try:
                good, note = self._improve(step, cancel)
            except Stumbled as error:
                note = str(error)
                if not isinstance(error, Stuck):
                    self._strikes += 1
                elif self.helper:
                    self._strikes = STRIKES
            if not good and self.helper and (self._strikes >= STRIKES or tries >= MAX_TRIES):
                # The helper starts from the good state, not in the mess.
                self._runs = before
                self._take_back()
                self._did, self._wrongs, tries = [], [], MAX_TRIES
                with self._helped(note):
                    good, note = self._improve({**step, "tries": 1, "note": note}, cancel)
        except Stumbled as error:
            note = str(error)
        except (OllamaError, Cancelled, Broken):
            tries, self._strikes = step["tries"], 0      # not the fault of the step
            raise
        finally:
            self._there = None
            paths = sorted({change.path for change in self.workspace.current_changes()}) if good else []
            if not good:
                self._runs = before
                self._take_back()
            state = DONE if good else FAILED if tries >= MAX_TRIES else WAITING
            self.plan.mark(step["id"], state=state, note=note, tries=tries)
            if not good:
                self.plan.working(False)
            self.emit("steps")
        self._write("เก็บไว้" if good else "ย้อนกลับ", "%s → %s" % (step["text"][:160], note), paths)
        if good:
            self._kept += bool(paths)
            try:
                if self.branch and paths:
                    git.commit(self.workspace, paths + [RECORD], "AI: " + clean(step["text"], self.workspace.root)[:100])
                self.copy.save(self.workspace, git.place(self.workspace) if self.branch else "", cancel=None)
            except ToolError as error:
                log.warning("บันทึกไฟล์ล้มเหลว (ไม่หยุดการทำงาน): %s", error)
            self.plan.working(False)
        self.emit("round_end", "%s: %s" % ("✓ เก็บไว้" if good else "ย้อนกลับแล้ว" + (" จะลองใหม่อีกครั้ง" if state == WAITING else " ข้ามไปขั้นถัดไป"), note))

    def _write(self, result, text, paths):
        line = "- %s | %s | %s%s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M"), result, " ".join(text.split()), " | " + ", ".join(paths) if paths else "")
        try:
            full = self.workspace.resolve(RECORD, writing=True)
            full.parent.mkdir(parents=True, exist_ok=True)
            new = not full.exists()
            temp_full = "temp_loop.md"
            with open(full, "a", encoding="utf-8", newline="\n") as file:
                file.write((HEAD if new else "") + clean(line, self.workspace.root))
            try:
                with open(temp_full, "w", encoding="utf-8", newline="\n") as file:
                    file.write(HEAD)
            except (ToolError, OSError) as error:
                log.warning("เขียนไฟล์ทดสอบล้มเหลว จะใช้ backup แทน: %s", error)
                try:
                    temp_backup = full.with_name("temp_loop.md.backup")
                    with open(temp_backup, "w", encoding="utf-8", newline="\n") as file:
                        file.write(HEAD)
                except (ToolError, OSError) as e2:
                    log.warning("ใช้ backup แล้วยังเขียนไม่ได้: %s", e2)
        except (ToolError, OSError) as error:
            raise Broken("ข้อความเขียนบันทึกไม่สมบูรณ์\n- ข้อผิดพลาด: %s\n- โปรดลองใหม่อีกครั้ง" % error) from error

    # ----- the whole night -----

    def run(self, cancel):
        """Raises Broken, Cancelled or an unexpected error; files are never left half changed."""
        if not self.plan.ready or not self.plan.next() and not self.go_on:
            raise Broken("ยังไม่มีงานที่ตกลงกันไว้")
        delay, kept, barren = 10, -1, 0
        try:
            self._prepare(cancel)
            self.emit("notice", "ทำบน branch %s ขั้นที่ผ่านจะเป็น commit ที่ขึ้นต้นว่า AI: จุดก่อนเริ่มมี tag before-ai-... ย้อนได้ที่ ตัวเลือก > ย้อนงานทั้งหมด" % self.branch if self.branch else
                      "โฟลเดอร์นี้ไม่ได้ใช้ Git ขั้นที่ผ่านจะอยู่ในไฟล์เลย และมีสำเนาล่าสุดที่ใช้ได้เก็บไว้ในเครื่อง")
            self._runs, shown = self._look(cancel)
            self._trouble = self._facts(self._runs) + (
                "\nOutput of the program:\n" + shown[-1500:] if self._runs == CRASH else "")
            while not self._off.is_set():
                step = self.plan.next()
                if step is None:
                    if not self.go_on:
                        break
                    # Since it thought the last time: did anything stay?
                    barren, kept = barren + 1 if self._kept == kept else 0, self._kept
                    if barren >= MAX_BARREN:
                        self.emit("notice", "AI คิดงานต่อเอง %d รอบติดกันแล้วไม่ได้อะไรเพิ่ม จึงหยุด ลองบอกเป้าหมายใหม่ หรือเพิ่มงานเอง" % barren)
                        break
                try:
                    if step is None:
                        self._think_on(cancel)
                    else:
                        self._serve(step, cancel)
                    delay = 10
                except OllamaError as error:
                    kept = -1       # a round without Ollama says nothing about the ideas
                    self._close()
                    self.emit("notice", "Ollama มีปัญหา จะลองใหม่ใน %d วินาที: %s" % (delay, error))
                    self._wait(delay, cancel)
                    delay = min(delay * 2, LONGEST_WAIT)
        finally:
            self._close()
            self.emit("notice", self.summary())

    def _wait(self, seconds, cancel):
        for _half in range(int(seconds * 2)):
            cancel.check()
            if self._off.wait(0.5):
                return

    def summary(self):
        steps, known = self.plan.shown(), self.plan.known()
        count = {state: sum(there == state for _text, there in known) for state in (DONE, FAILED, WAITING)}
        lines = ["สรุป: เสร็จ %d จาก %d ขั้น" % (count[DONE], len(known)) + (" ไม่สำเร็จ %d" % count[FAILED] if count[FAILED] else "") + (" ยังไม่ได้ทำ %d" % count[WAITING] if count[WAITING] else "")]
        marks = {DONE: "✓", FAILED: "✕"}
        lines += ["%s %s%s" % (marks.get(step["state"], "…"), step["text"][:160], " → " + step["note"][:200] if step["note"] else "") for step in steps]
        if self._runs is not None:
            lines += ["", "ตอนนี้: %s" % {CRASH: "เปิดโปรแกรมแล้วพัง", SILENT: "เปิดโปรแกรมแล้วไม่มีอะไรขึ้น", RUNS: "เปิดโปรแกรมได้"}[self._runs] + " ด้วยคำสั่ง " + self.start_command]
        return "\n".join(lines)


def keep_awake(on):
    """Windows does not go to sleep by itself while this is on; the screen may turn off. Same thread for both calls."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)
    except (AttributeError, OSError) as error:
        log.info("Sleep could not be held off: %s", error)
