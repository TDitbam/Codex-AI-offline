"""The tools of the night: opencode, the models, looking at the program, and taking work back."""
import logging
import threading
from contextlib import contextmanager

from . import git, opencode
from .check import new_problems
from .night_checks import _STATES, CRASH, run_tests, RUNS, scratch, SILENT, test_files, try_start, weakened
from .ollama import Cancelled, CancelToken, OllamaClient, OllamaError
from .project import suggest_start
from .night_texts import NO_SEARCH, SEARCH, SOLVE
from .tools import NAME
from .workspace import ToolError

log = logging.getLogger("codex")
STOP_GUESSING = 2       # times that something is wrong before the AI has to look for the cause and a solution
STRIKES = 3             # times that something is wrong before the helper takes over
LONGEST_GO = 1800       # seconds for one go of opencode


class Broken(Exception):
    """It cannot go on; the text is for the user."""


class Stumbled(Exception):
    """opencode crashed or hung; the text says how."""


class Stuck(Stumbled):
    """The small model went wrong too often with this step."""


class Worker:
    """What the night needs for every step: opencode and the models, the facts about the program, and the way back. See Night in night.py."""

    def __init__(self, client, workspace, emit, model, num_ctx, think, plan, copy, home, start_command="", web=None, free=False, go_on=False, helper="", helper_think=None, push_first=False):
        """``think`` is None for a model that cannot think. ``web``: a web.Web when opencode may search the internet.
        ``free``: opencode works without rules.
        ``go_on``: when the list is done, think of the next steps; may be changed while it works.
        ``helper``: a larger model for what this one cannot do, "" for none; ``helper_think`` is its ``think``.
        ``push_first``: send the open work of the owner to GitHub before the AI starts.
        """
        self.client, self.workspace, self.emit, self.model, self.num_ctx, self.think = client, workspace, emit, model, min(num_ctx, opencode.MAX_CONTEXT), think
        self.plan, self.copy, self.home = plan, copy, home
        self.web, self.free, self.go_on = web, free, go_on
        self.helper, self.helper_think = helper if helper != model else "", helper_think
        self._helping, self._helper_trouble, self.push_first = False, 0, push_first
        self._strikes, self._strike_step, self._nothing = 0, "", 0     # _nothing: rounds of thinking without a new step
        self._did = []          # what opencode did in the running step
        self._kept = 0          # steps of this run that changed something and stayed
        self._start_given = self.start_command = start_command.strip()
        self.branch, self._off, self._server = "", threading.Event(), None
        self._runs, self._there, self._wanted = None, None, ""
        self._red, self._red_now = None, None       # tests that failed before the running step, and the last time
        self._wrongs = []       # what was wrong in the running step, one entry for each time
        self._trouble = ""      # what was wrong before the first step

    # ----- the worker -----

    def _ollama(self, cancel):
        """One Ollama of our own for the whole night: loading the model again for every question costs minutes."""
        if opencode.is_cloud(self.model):
            return opencode.Cloud()
        if self._server is None or not self._server.alive():
            self._close()
            try:
                self.client.unload(self.model)      # a second copy of the model does not fit beside it
            except OllamaError as error:
                log.info("Could not unload the model: %s", error)
            self._server = opencode.Server(self.num_ctx, cancel)
        return self._server

    def _close(self):
        server, self._server = self._server, None
        if server is not None:
            server.close()

    def _opencode(self, text, cancel, session="", look_only=False):
        """One go of opencode; what it changed belongs to the running step, also after Stop or a crash."""
        server, before = self._ollama(cancel), self.workspace.snapshot(cancel)
        inner, failed, circling = CancelToken(), {}, []
        cancel.on_cancel(inner.set)

        def emit(kind, value=None):
            self.emit(kind, value)
            if kind == "tool":
                self._did.append("%s%s" % (value["text"][:160].replace("\n", " "), "" if value["ok"] else "  (failed)"))
                failed[value["text"]] = failed.get(value["text"], 0) + (not value["ok"])
                if self.helper and not self._helping and failed[value["text"]] >= STRIKES:       # the same mistake again and again
                    circling.append(value["text"])
                    inner.set()
        try:
            session, answer, problem = opencode.run(text, self.workspace.root, self.model, self.num_ctx, bool(self.think), self.home, emit, inner,
                                                    session, LONGEST_GO, server, web=self.web, free=self.free, look_only=look_only)
        except Cancelled:
            cancel.check()
            raise Stuck("ทำคำสั่งเดิมพลาดซ้ำ %d ครั้ง: %s" % (STRIKES, circling[0][:150] if circling else "")) from None
        finally:
            cancel.forget(inner.set)
            if self._there is not None:
                self._sweep()
            paths, lost = self.workspace.adopt(before)
            if paths:
                self.emit("opencode_changed", paths)
            if lost:
                self.emit("notice", "ไฟล์ใหญ่ที่เปลี่ยนไปและย้อนไม่ได้: " + ", ".join(lost[:10]))
        if problem:
            raise Stumbled(problem)
        return session, answer

    @contextmanager
    def _helped(self, why):
        """The helper does everything inside; then the small model goes on."""
        small = self.model, self.think
        self.emit("notice", "%s ให้ %s รับช่วงต่อ: %s" % (self.model, self.helper, self._line(why)))
        self.model, self.think, self._helping = self.helper, self.helper_think, True
        try:
            yield
        except OllamaError:
            self._helper_trouble += 1
            if self._helper_trouble >= 2:       # it may not fit on this PC: never wait for it the whole night
                self.emit("notice", "%s ใช้ไม่ได้บนเครื่องนี้ตอนนี้ จะทำต่อด้วย %s ตัวเดียว" % (self.helper, small[0]))
                self.helper = ""
            raise
        finally:
            (self.model, self.think), self._helping = small, False
        self.emit("notice", "กลับไปใช้ %s ต่อ" % self.model)

    def _strike(self, why):
        """Something is wrong with the work of the small model."""
        if self.helper and not self._helping:
            self._strikes += 1
            self.emit("notice", "ผิดปกติครั้งที่ %d จาก %d: %s" % (self._strikes, STRIKES, self._line(why)))
            if self._strikes >= STRIKES:
                raise Stuck(why)

    def _sweep(self):
        """Small models forget to clean up. Everything here was made by the running step and comes back with it."""
        for name in scratch(self.workspace, self._there, self._wanted):
            try:
                (self.workspace.root / name).unlink()
            except OSError as error:
                log.info("A file could not be removed: %s", error)

    def _say(self, messages, length, cancel):
        """One answer without tools."""
        if opencode.is_cloud(self.model):
            asked = "\n\n".join(("(You answered before:)\n" if message["role"] == "assistant" else "") + message["content"] for message in messages)
            _session, answer, problem = opencode.run(asked, self.workspace.root, self.model, self.num_ctx, False, self.home, lambda kind, value=None: None, cancel, limit=300, look_only=True)
            if problem:
                raise opencode.Unready(problem)
            return answer.strip()
        answer, _stats = OllamaClient(self._ollama(cancel).url).chat(self.model, messages, None, {"num_ctx": self.num_ctx, "num_predict": length, "temperature": 0.1},
                                                                     None if self.think is None else False, None, None, cancel)
        return answer["content"].strip()

    # ----- facts -----

    def _look(self, cancel):
        """(CRASH, SILENT, RUNS or None when nobody knows how to start it, output of the program)"""
        self.start_command = self._start_given or suggest_start(self.workspace)
        if not self.start_command:
            return None, ""
        self.emit("doing", "กำลังลองเปิดโปรแกรม...")
        runs, shown = try_start(self.workspace, self.start_command, cancel)
        self.emit("tool", {"text": "%s  %s" % ({CRASH: "เปิดโปรแกรมแล้วพัง", SILENT: "เปิดโปรแกรมแล้วไม่มีอะไรขึ้น", RUNS: "เปิดโปรแกรมได้"}[runs], self.start_command),
                           "ok": runs != CRASH, "detail": shown})
        return runs, shown

    def _facts(self, runs):
        return "- The program: " + ("%s (%s)" % (_STATES[runs], self.start_command) if runs is not None else "the app does not know how to start it")

    def _wrong(self, cancel):
        """(everything that is broken now, how the program starts): sentences for opencode, "" when the work may stay."""
        found = weakened(self.workspace) + new_problems(self.workspace, cancel)
        runs, shown = self._look(cancel)
        # What was broken before the step says nothing about it.
        if runs is not None and runs < (SILENT if self._runs is None else self._runs):
            found.append("The program is broken: %s. Command: %s\n%s" % (_STATES[runs], self.start_command, shown[-2000:]))
        if not found and self.workspace.current_diff():
            found += self._tests(cancel)
        return "\n".join(found), runs

    def _test(self, files, cancel):
        self.emit("doing", "กำลังรัน test %d ไฟล์..." % len(files))
        return run_tests(self.workspace, files, cancel)

    def _remember_tests(self, cancel):
        """What fails before the AI starts is not its fault."""
        files = test_files(self.workspace)
        failed = self._test(files, cancel) if files else {}
        self._red = set(failed)
        if files:
            self.emit("tool", {"text": "รัน test ก่อนเริ่ม  %d ไฟล์ ไม่ผ่านอยู่แล้ว %d ข้อ" % (len(files), len(failed)), "ok": True, "detail": "\n".join(sorted(failed))})

    def _tests(self, cancel):
        """Tests that passed before this step and fail now, as sentences for opencode."""
        files = test_files(self.workspace)
        if self._red is None or not files:
            return []
        failed = self._test(files, cancel)
        self._red_now, new = set(failed), set(failed) - self._red
        if new:     # some tests fail now and then: only what fails again counts
            again = self._test({name: runner for name, runner in files.items() if any(test.endswith(" in " + name) for test in new)}, cancel)
            failed, new = {**failed, **again}, new & set(again)
        self.emit("tool", {"text": "รัน test  " + ("ไม่ผ่าน %d ข้อที่เคยผ่าน" % len(new) if new else "ผ่าน %d ไฟล์" % len(files)), "ok": not new,
                           "detail": "\n".join(sorted(new)) + ("\n\n" + failed[min(new)][-4000:] if new else "")})
        return ["Tests that passed before your change fail now: %s. Repair the program, not the tests.\n%s" % (", ".join(sorted(new)[:10]), failed[min(new)][-2000:])] if new else []

    def _next_try(self, problem, text):
        """What to say to opencode: ``text``, or after STOP_GUESSING times that it should find the cause and a way out first."""
        self._wrongs.append(problem[-1500:])
        if len(self._wrongs) != STOP_GUESSING:
            return text
        self.emit("notice", "ผิดซ้ำ %d รอบ ให้ AI หยุดเดา แล้ว%sหาสาเหตุและวิธีแก้ก่อน" % (STOP_GUESSING, "ค้นเว็บ" if self.web else ""))
        return SOLVE.format(count=len(self._wrongs), problems="\n".join("%d. %s" % item for item in enumerate(self._wrongs, 1)), search=SEARCH.format(tool=NAME + "_") if self.web else NO_SEARCH)

    # ----- safety -----

    def _prepare(self, cancel):
        """Take back what a power cut left half done, then remember this state as the good one."""
        try:
            if self.plan.interrupted:
                branch, was = git.place(self.workspace), self.copy.branch()
                elsewhere = was is not None and was != branch
                # On another branch or after new commits the copy is older than the project: putting it back would undo the work of the owner.
                paths, aside = ([], "") if elsewhere else self.copy.restore(self.workspace, branch)
                self.emit("notice", "ครั้งก่อนหยุดกลางงานที่ %s ตอนนี้อยู่ที่ %s จึงเริ่มต่อจากตรงนี้ ไม่ย้อนอะไร" % (was or "(ไม่มี)", branch or "(ไม่มี)") if elsewhere else ("ครั้งก่อนหยุดกลางงาน จึงย้อน %d ไฟล์กลับไปที่ขั้นล่าสุดที่ผ่าน" % len(paths) + (" ของที่ค้างไว้เก็บอยู่ที่ " + aside if aside else ""))
                          if paths else "ครั้งก่อนหยุดกลางงาน แต่ไม่มีไฟล์ไหนค้าง")
                self.emit("opencode_changed", paths)
                self.plan.working(False)
            kept = git.put_away(self.workspace)
            if kept:
                self.emit("notice", "commit งานที่ค้างให้แล้ว %d ไฟล์: %s" % (len(kept), ", ".join(kept[:8]) + (" ..." if len(kept) > 8 else "")))
            left = git.to_main(self.workspace) if git.find_git() else ""
            if left:
                self.emit("notice", "กลับมาทำบน %s แล้ว งานเก่าของ AI ยังอยู่ที่ branch %s" % (git.current_branch(self.workspace), left))
            if self.push_first and git.find_git() and git.current_branch(self.workspace):
                problem = git.push(self.workspace)
                self.emit("notice", "push ขึ้น GitHub แล้ว" if not problem else "push ไม่ได้ แต่ทำงานต่อได้: " + problem)
            self.branch = git.start(self.workspace)
            self.copy.save(self.workspace, git.place(self.workspace) if self.branch else "", cancel)
        except ToolError as error:
            raise Broken(str(error)) from error

    def _take_back(self):
        paths, problem = self.workspace.undo_current()
        if problem:     # something changed in between: the copy knows the good state
            try:
                more, aside = self.copy.restore(self.workspace, self.copy.branch() or "")
            except ToolError as error:
                raise Broken("ย้อนงานได้ไม่ครบ จึงหยุด: %s" % error) from error
            paths += more
            if aside:
                self.emit("notice", "ไฟล์ที่เปลี่ยนระหว่างทำงานเก็บไว้ที่ " + aside)
        if paths:
            self.emit("opencode_changed", paths)
