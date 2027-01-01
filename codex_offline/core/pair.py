"""Two models work on a project day and night, and decide everything by talking to each other.

The one that leads reads the code, chooses the next step and judges the result. The other one objects
or agrees, and does the work with opencode. There is no list of topics and no fixed plan: each says
what follows from the conversation, which goes on from night to night. The app only takes part with
facts (what really changed, what the tests say), and it takes back and commits, see night.py.
"""
import re
from difflib import SequenceMatcher

from . import opencode
from .agent import Agent
from .loop import ALIKE, HIDDEN, KEPT, LONGEST_WAIT, NOTHING, TITLE, UNDONE, _TEST_FILE, past, verdict
from .night import DO, DOING, DONE, FAILED, GOAL, IDLE, MAX_REPAIRS, MAX_TRIES, REPAIR, WAITING, Night, Stumbled, _ONE_TEST
from .ollama import Cancelled, OllamaClient, OllamaError
from .workspace import ToolError, decode

MAX_OBJECTIONS = 2      # before a step; then the one that leads has decided
MAX_REVIEWS = 3         # of one step
MAX_STEPS = 10          # for one job of the owner
TALK_CONTEXT = 16384    # the larger model hardly fits on the graphics card as it is
MAX_TALK, MAX_DIFF = 9000, 14000        # bytes of the conversation, characters of a change, in one question
WHO = """You are {me}. You and {other} are two colleagues who develop this project on your own, day and night, while the owner is away. Nobody else answers. The two of you decide everything by talking to each other. """
LEAD = WHO + """You lead: you read the code, choose the next step and judge the result. {other} does the work in the files.
{owner}{past}{facts}{talk}
Speak to {other} now, in Thai language (ภาษาไทย), in two to six sentences, like a colleague. React to what was said last. Say what you saw in the real code, what should be done next and why it helps the people who use this program. Read the code with your tools first; claim nothing you have not seen.
One small step at a time, that can be finished and tested in one go. Nothing that was done already, nothing that only changes style, names or comments, no new dependencies.
End with exactly one of these lines:
JOB: file and function - what to change - how to see that it works
{done}PAUSE: why there is nothing useful to do now"""
DONE_LINE = "DONE: one sentence; only when everything the owner asked for is in the code now and you have looked at it\n"
ANSWER = WHO + """{other} leads; you will do the work in the files afterwards, not now.
{talk}
Check with your tools what {other} just said against the real code. Then answer {other} in Thai language (ภาษาไทย), in one to four sentences. Be honest, do not agree only to be polite: is the problem really there, is there a simpler or safer way, what was forgotten?
End with exactly one of these lines:
AGREE
OBJECT"""
JUDGE = WHO + """You lead. {other} has just done this step: {task}
{other} says: {said}

What the app knows for certain. Where {other} says something else, the facts are right:
{facts}

<change>
{diff}
</change>

Compare the change with the step, requirement by requirement. Read the files if the change does not show enough. Then speak to {other} in Thai language (ภาษาไทย), in one to five sentences: what is right, what is wrong or missing.
End with exactly one of these lines:
KEEP if the step is done completely and the program is better now
FIX if the idea is right but something is wrong or missing; your sentences say exactly what
UNDO if the program is worse than before or this was a wrong idea"""
CORRECT = """{other} looked at your work and says:
<talk>
{reason}
</talk>

Correct it in the files now. If {other} is wrong about something, leave that as it is and say why. Then answer {other} in Thai language (ภาษาไทย) with one to three short sentences."""
LINE = "Write only the last line now, nothing else: %s"


def choice(text, words):
    """(word, rest) of the last line that starts with one of ``words``; ("", "") without one."""
    found = list(re.finditer(r"(?m)^[^\w\n]*(%s)\b[^\w\n]*[:：]?[ \t]*(.*)$" % "|".join(words), text))
    if not found:
        return "", ""
    last = found[-1]
    rest = last.group(2) + text[last.end():]        # a step may go on in the next lines
    return last.group(1), " ".join(rest.replace("*", "").replace("`", "").split())[:800]


class Pair(Night):
    """``partner`` leads, ``model`` does the work."""

    def __init__(self, *arguments, **options):
        super().__init__(*arguments, **options)
        self._steps, self._said = {}, False

    # ----- talking -----

    def _turn(self, model, prompt, cancel):
        """What ``model`` says after it looked into the project with tools that only read."""
        self._speak(model, "%s กำลังอ่านและคิด" % model)
        num_ctx = min(self.num_ctx, TALK_CONTEXT)
        server = opencode.Server(num_ctx, cancel)
        try:
            agent = Agent(OllamaClient(server.url), self.workspace, self.emit, lambda request: False, None, "", self.recall(), True)
            agent.tools = [tool for tool in agent.tools if tool["function"]["name"] not in HIDDEN]
            history = [{"role": "user", "content": prompt}]
            agent.run(history, model, num_ctx, cancel, self._think[model], True, True)
            return next((m["content"].strip() for m in reversed(history[1:]) if m["role"] == "assistant" and m["content"].strip()), "")
        finally:
            server.close()

    def _ask(self, model, prompt, words, cancel):
        """(what was said, chosen word, rest of that line); asked once more when the last line is missing."""
        text = self._turn(model, prompt, cancel)
        word, rest = choice(text, words)
        if not word:
            line = self._say(model, [{"role": "user", "content": prompt}, {"role": "assistant", "content": text or "..."},
                                     {"role": "user", "content": LINE % " or ".join(words)}], 300, cancel)
            word, rest = choice(line, words)
            text = (text + "\n" + line).strip()
        self.queue.say(model, text)
        return text, word, rest

    def _talk(self):
        """The newest part of the conversation that fits."""
        lines, size = [], 0
        for entry in reversed(self.queue.talk):
            line = "%s: %s" % (entry["who"], entry["text"])
            size += len(line.encode("utf-8"))
            if lines and size > MAX_TALK:
                break
            lines.insert(0, line)
        return "\nThe conversation so far, newest last:\n<talk>\n%s\n</talk>\n" % "\n\n".join(lines) if lines else "\nYou start the conversation.\n"

    def _names(self, me):
        return {"me": me, "other": self.model if me == self.partner else self.partner}

    def _facts(self, green):
        """What is true about the running step, whatever the models say."""
        first, last = {}, {}
        for change in self.workspace.current_changes():
            first.setdefault(change.path, change.before)
            last[change.path] = change.after
        changed, tests, before, after = [], [], 0, 0
        for path, old in first.items():
            if old == last[path]:
                continue
            changed.append(path + (" (new)" if old is None else " (deleted)" if last[path] is None else ""))
            if _TEST_FILE.search(path.lower()):
                tests.append(path)
                for raw, sign in ((old, -1), (last[path], 1)):
                    try:
                        count = len(_ONE_TEST.findall(decode(raw).text)) if raw is not None else 0
                    except ToolError:
                        count = 0
                    before, after = (before + count, after) if sign < 0 else (before, after + count)
        return "- Files changed: %s\n- Test files changed: %s\n- Result of the project's tests: %s" % (
            ", ".join(changed[:30]) or "none", "%s; tests in them: %d before, %d now" % (", ".join(tests[:10]), before, after) if tests else "NONE, so no test was written in this step",
            {True: "they pass", False: "they fail, as before this step", None: "there are no tests that can be run"}[green])

    def _next_step(self, job, cancel):
        """The two agree on a step. (JOB, step), (DONE, why) or (PAUSE, why)"""
        earlier = past(self.workspace, 3000)
        owner = ("The owner asked for this, and it comes before your own ideas:\n<owner>\n%s\n</owner>\n" % job["text"] if job else
                 "The owner has no open request, so you two choose what makes this program better.\n" + (GOAL % self.goal if self.goal else ""))
        facts = "The project's tests %s now.\n" % {True: "pass", False: "FAIL", None: "do not exist yet"}[self._green]
        asked = dict(owner=owner, past="\nSteps of earlier rounds, oldest first (\"%s\" was taken back):\n%s\n" % (UNDONE, earlier) if earlier else "",
                     facts=facts, done=DONE_LINE if job else "")
        words, step = ("JOB", "DONE", "PAUSE") if job else ("JOB", "PAUSE"), ""
        done = [line.split(" | ")[2].split(" → ")[0] for line in earlier.splitlines() if line.count(" | ") >= 2]
        for talk in range(MAX_OBJECTIONS + 1):
            _text, word, rest = self._ask(self.partner, LEAD.format(talk=self._talk(), **asked, **self._names(self.partner)), words, cancel)
            if word != "JOB" or not rest:
                return word or "PAUSE", rest
            step = rest
            if any(SequenceMatcher(None, step[:TITLE], old).ratio() >= ALIKE for old in done):
                self.queue.say("App", "This step was done before. Choose something else.")
                step = ""
                continue
            if talk == MAX_OBJECTIONS or self._off.is_set():
                break
            _text, word, _rest = self._ask(self.model, ANSWER.format(talk=self._talk(), **self._names(self.model)), ("AGREE", "OBJECT"), cancel)
            if word != "OBJECT":
                break
        return ("JOB", step) if step else ("PAUSE", "")

    # ----- working -----

    def _improve(self, task, cancel):
        if not self._said:
            return super()._improve(task, cancel)       # missing or red tests at the start
        names = self._names(self.model)
        self._speak(self.model, "%s กำลังลงมือทำ" % self.model)
        session, said = self._opencode(DO.format(task=task, goal="") + "\n" + self._talk(), self.model, cancel)
        if not self.workspace.current_diff():
            session, said = self._opencode(IDLE, self.model, cancel, session)
        self.queue.say(self.model, said)
        reason = ""
        for review in range(MAX_REVIEWS):
            for repair in range(MAX_REPAIRS + 1):
                wrong, green = self._wrong(cancel, False)
                if not wrong:
                    break
                if repair == MAX_REPAIRS:
                    self.queue.say("App", "The step was taken back, because this was still broken:\n" + wrong[:600])
                    return UNDONE, "ยังพัง: " + self._line(wrong)[:200]
                self._speak(self.model, "%s กำลังแก้จุดที่พัง" % self.model)
                session, said = self._opencode(REPAIR.format(problems=wrong), self.model, cancel, session)
                self.queue.say(self.model, said)
            diff = self.workspace.current_diff()
            if not diff:
                return NOTHING, self._line(said)
            shown = diff if len(diff) <= MAX_DIFF else diff[:MAX_DIFF] + "\n... (cut here; read the files for the rest)"
            reason = self._turn(self.partner, JUDGE.format(task=task, said=said[:1500], facts=self._facts(green), diff=shown, **self._names(self.partner)), cancel)
            word, _why = verdict(reason)
            if choice(reason, ("KEEP", "FIX", "UNDO"))[0]:
                word = choice(reason, ("KEEP", "FIX", "UNDO"))[0]
            self.queue.say(self.partner, reason)
            self.emit("tool", {"text": "%s ตรวจงาน  %s" % (self.partner, {"KEEP": "ผ่าน", "FIX": "ให้แก้เพิ่ม", "UNDO": "ไม่ผ่าน"}[word]), "ok": word == "KEEP", "detail": self._facts(green)})
            if word == "KEEP":
                self._green = green
                return KEPT, self._line(said)
            if word == "UNDO" or review == MAX_REVIEWS - 1:
                break
            self._speak(self.model, "%s กำลังแก้ตามที่คุยกัน" % self.model)
            session, said = self._opencode(CORRECT.format(reason=reason, other=names["other"]), self.model, cancel, session)
            self.queue.say(self.model, said)
        self.queue.say("App", "The step was taken back.")
        return UNDONE, "%s (%s)" % (self._line(said), self._line(reason)[:200])

    def _step(self, job, cancel):
        """One thing they agreed on. Returns (DONE, why), (PAUSE, why) or (result, text)."""
        word, step = self._next_step(job, cancel)
        if word != "JOB":
            return word, step
        self._said = True
        try:
            return self._job(step, cancel)
        finally:
            self._said = False

    def _serve(self, job, cancel):
        """The owner's job, step by step, until the one that leads says that it is done."""
        steps = self._steps.setdefault(job["id"], {"kept": 0, "all": 0, "last": job["note"]})
        state, note, tries = WAITING, job["note"], job["tries"]
        self._owner = True
        self.queue.mark(job["id"], state=DOING)
        self.emit("jobs")
        try:
            result, text = self._step(job, cancel)
            steps["all"] += 1
            if result == KEPT:
                steps["kept"] += 1
                steps["last"] = note = text
            if result in ("DONE", "PAUSE"):
                state, note = DONE if result == "DONE" else FAILED, text or steps["last"]
            elif steps["all"] >= MAX_STEPS:
                state, note = DONE if steps["kept"] else FAILED, "ทำครบ %d ขั้นแล้ว เก็บไว้ %d ขั้น ตรวจว่าครบตามที่อยากได้ไหม" % (steps["all"], steps["kept"])
        except Stumbled as error:
            tries += 1
            note, state = str(error), WAITING if tries < MAX_TRIES else FAILED
            self.emit("notice", "%s %s" % (error, "จะเปิดใหม่แล้วทำต่อ" if state == WAITING else "งานนี้พลาด %d ครั้งแล้ว จึงข้ามไปก่อน" % tries))
        except (OllamaError, Cancelled):
            raise
        finally:
            self._owner = False
            self.queue.mark(job["id"], state=state, note=note[:600], tries=tries)
            self.emit("jobs")

    def _plan_unless_off(self, cancel):
        """No job of the owner is left: the two look for something themselves."""
        if self._off.is_set():
            return
        result, text = self._step(None, cancel)
        if result != "PAUSE":
            self._empty = 0
            return
        self._empty += 1
        self.emit("notice", "ทั้งสองตัวเห็นว่ายังไม่มีอะไรน่าทำ จะพักแล้วดูใหม่: " + (text or "ไม่ได้บอกเหตุผล"))
        self._wait(min(30 * 2 ** self._empty, LONGEST_WAIT), cancel)
