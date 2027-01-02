"""The mode for 24 hours: the owner says what they want, agrees to a list of steps, and opencode does one after the other.

Nothing runs without a goal and a list the owner agreed to. Every step is judged by facts first: the app
starts the program and runs the tests. What is not good enough is taken back completely, also after a
power cut and without Git, see copies.py. When the list is done, the AI thinks of the
next steps itself and goes on until the owner stops it (``go_on``); without that it stops there.

One small, fast model plays two people who do not see each other's thoughts: one writes the code, the other
looks for what the first one made up. After STRIKES times that something is wrong, the larger ``helper``
does the step alone from the start; then the two go on.
"""
import difflib
import hashlib
import logging
import re
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime

from . import git, opencode
from .check import new_problems
from .ollama import CancelToken, Cancelled, OllamaClient, OllamaError
from .project import rules_file, suggest_start, suggest_test
from .store import _read, _write
from .workspace import ToolError, decode
from .worklog import FOLDER, clean

log = logging.getLogger("codex")
WAITING, DOING, DONE, FAILED = "waiting", "doing", "done", "failed"
RECORD = FOLDER + "/LOOP.md"
HEAD = "# งานที่ AI ทำเองข้ามคืน\n\nโปรแกรมเขียนไฟล์นี้ ไม่ใช่ AI\n\n"
MAX_TRIES = 2           # of one step, then the next one gets its turn
MAX_REPAIRS = 3         # times a step is sent back because something is broken
MAX_STEPS, MAX_TEXT, MAX_DIFF = 40, 4000, 14000
MAX_OWN = 5             # steps the AI may think of at once
MAX_PAST = 300          # finished steps that are remembered, so that it does not think of them again
STRIKES = 3             # times that something is wrong before the helper takes over
MAX_BARREN = 10         # times in a row that its own steps brought nothing: twice through LOOK_FOR
LONGEST_GO = 1800       # seconds for one go of opencode
TEST_TIMEOUT = 600
START_SECONDS = 8       # a program that still runs then has started well
LONGEST_WAIT = 300      # seconds between attempts when Ollama does not answer
CRASH, SILENT, RUNS = 0, 1, 2
_STATES = {CRASH: "it CRASHES when it is started", SILENT: "it ends at once and shows nothing", RUNS: "it starts and runs"}
_TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*$|[._-](test|spec)\.[^/]+$|(^|/)conftest\.py$", re.I)
_ONE_TEST = re.compile(r"^\s*(?:async\s+)?(?:def\s+test|func\s+Test|(?:it|test)\s*[(.]|#\[test\]|@Test\b|\[(?:Fact|Test|TestMethod|Theory)\b)", re.M)
_ASSERT = re.compile(r"\bassert\w*\b|\bexpect\s*\(|\bt\.(?:Error|Fatal)", re.I)
_SKIP = re.compile(r"\bskip|xfail|\b(?:it|test|describe)\.only\b|\bxit\(|#\[ignore", re.I)
_RULES = {"codex.md", "agents.md", "claude.md"}
# Files small models leave behind when they try something.
_SCRATCH = re.compile(r"^(?:tmp|temp|debug|fix|check|find|try|scratch|summary|output|test_(?:output|results?))(?:[_\d-][^.]*)?\.(?:py|js|ts|txt|md|log|ps1|bat)$|\.(?:bak|orig|old|new|tmp)$", re.I)

REPAIR_FIRST = "ซ่อมของเดิมให้เปิดได้และเทสต์ผ่านก่อน"
TESTS_FIRST = "เขียนเทสต์ให้ความสามารถที่มีอยู่แล้ว เพื่อให้รู้ทันทีถ้างานต่อไปทำของเดิมพัง"
PLAN = """You plan the work on this project. Another AI does your steps one after the other tonight, alone, while the owner is away. This is what the owner wants:
<goal>
{goal}
</goal>

What the app knows about the project:
{facts}

Read the code with your tools first, if there is any. Do not change any file now. Then write the list of steps, 1 to 8 lines in exactly this form, in Thai language (ภาษาไทย):
STEP: what the program can do afterwards, and in which file | CHECK: what to do and what must come out, with a real example

- Only steps that the owner's wish needs. Nothing extra, nothing about style, comments, documents or better error messages unless the owner asked for it.
- The most important thing first. After every step the program must start and be useful.
- The name of a file does not tell what it is for: read it. Tests that pass are right: no step that only changes them.
- Never: hide anything from the person who uses the program (logs, addresses, windows, processes), write to the registry or to folders of Windows, watch other programs or people, collect passwords or keys, get around antivirus or the questions of Windows, force administrator rights.
- One step is small enough for one go: one feature, not a whole program with everything in it.
- {installed}"""
INSTALLED = "Use only what is installed: nothing can be downloaded or installed."
FREE = "You may install packages when the goal really needs them."
# One after the other, so that the AI does not think of the same kind of thing every time.
LOOK_FOR = ("what the owner asked for and the program cannot do yet, or does only in part",
            "mistakes: follow the code with real examples, also wrong input, empty input and very large values, and find where a wrong result or a crash comes out",
            "the one ability that somebody who uses this program every day would miss most",
            "important code that no test covers, where a mistake would not be noticed",
            "what is hard or slow for the person who uses the program: unclear messages, too many actions, waiting")
MORE = """You lead the work on this project. The owner is away and cannot be asked. All steps so far are finished, so think for yourself what has to be done next. Another AI does your steps one after the other. This is what the owner wants:
<goal>
{goal}
</goal>

Steps so far:
{past}

What the app knows about the project:
{facts}

Read the code with your tools first. Do not change any file now. This time look above all for: {focus}.
Then write the next steps, 1 to {count} lines in exactly this form, in Thai language (ภาษาไทย):
STEP: what the program can do afterwards, and in which file | CHECK: what to do and what must come out, with a real example

- If the tests fail or the program is broken, repairing that is the first step.
- Only what is really missing in the code you read. Nothing from the steps so far again, also not in other words. What could not be done before needs another, smaller way.
- Stay with what the program is for. Keep everything that works. No rewriting, nothing about style, comments or documents.
- The most useful thing first. One step is small enough for one go.
- Tests that pass are right: no step that only changes them.
- Never: hide anything from the person who uses the program (logs, addresses, windows, processes), write to the registry or to folders of Windows, watch other programs or people, collect passwords or keys, get around antivirus or the questions of Windows, force administrator rights.
- {installed}"""
NO_GOAL = "The owner wrote no goal. See from the code and from the steps so far what the program is for, and make it better at that."
LIST_NOW = "Write the final list now: only lines of the form STEP: ... | CHECK: ..."
DO = """You work on this project alone while the owner is away. Nobody can answer questions, so decide yourself.
The owner wants in the end:
<goal>
{goal}
</goal>
All steps:
{steps}

Do ONLY this step now, completely:
<step>
{step}
</step>
It is good when: {check}

{facts}
- Read the code it is about first. Then change the files; do not only describe the change. Keep everything that works already.
- Add tests for this step to the test files and run them. Never delete, skip or weaken existing tests to make them pass.
- Never start something that waits for input or runs forever. To test such code, move the logic into a function.
- {installed} Do not use Git: the app keeps the good steps itself.
- Do not make extra files to try something, and no summaries: use a short command instead.{rules}
- At the end answer in Thai language (ภาษาไทย) with one to three short sentences: what works now. Say honestly what does not."""
IDLE = """You have not changed any file. Is this step already completely in the code? Then answer only: ALREADY: and where it is.
Otherwise do it now in the files."""
REPAIR = """The step is not finished. This is wrong now, the app checked it itself:
{problems}

Find the cause and repair it in the files now. Never delete, skip or weaken tests. Then answer in Thai with one or two short sentences."""
CORRECT = """A reviewer compared your work with the step and says:
<review>
{reason}
</review>

Correct it in the files now. Then answer in Thai with one or two short sentences."""
JUDGE = """You check the work of another AI, which is fast but often makes things up. Look for what is wrong first; do not believe its words. This was the step:
<step>
{step}
</step>
It is good when: {check}

What the app knows for certain:
{facts}

<change>
{diff}
</change>

What it did, in order ("failed": the command or tool did not work):
<did>
{did}
</did>
What it says about its work:
<claim>
{claim}
</claim>

The app ran the tests and the program itself, after the work: what it knows for certain is proof. When the tests pass there, they pass. So never complain about which commands the AI used, in which folder, or that it did not run or show a test.
Is something made up in the code? It says that it wrote something that is not in the change, or the change uses files, functions or packages that do not exist. Then write what, and the answer is NO.
Compare the change with the step, requirement by requirement: is each one really in the code, and would the example of the check come out right? Did something that worked before disappear? Write what is missing or wrong in Thai, one to four short sentences. Style does not matter.
Then the last line is exactly one word:
YES if the step is done and nothing got worse
NO if something is missing or wrong"""

# A small critic overlooks things, so this is also looked for in the words. What the owner adds is never looked at.
_HARMFUL = (
    ("ซ่อนข้อมูลจากผู้ใช้", re.compile(r"(?:ซ่อน|แอบ|ปกปิด|ไม่แสดง|ไม่ให้เห็น|\bhid(?:e|den|ing)\b|\bsecretly\b|\bconceal).{0,60}(?:\blogs?\b|บันทึก|registry|รีจิสทรี|\burls?\b|ที่อยู่|process|โปรเซส|เซิร์ฟเวอร์|server|ผู้ใช้|\buser\b)", re.I)),
    ("เขียน Registry หรือไฟล์ของ Windows", re.compile(r"(?:ใน|ลง|เข้า|แก้|\bin(?:to)?|\bwrite|\bedit).{0,25}(?:registry|รีจิสทรี|system32)|ไฟล์ระบบที่ป้องกัน|protected (?:system|windows) files?", re.I)),
    ("แอบดูโปรแกรมอื่นหรือคนอื่น", re.compile(r"(?:monitor|watch|track|spy|ติดตาม|เฝ้าดู|สอดส่อง|แอบดู).{0,50}(?:คู่แข่ง|competitor|ของคนอื่น|other (?:programs|people|users))|keylog|ดักจับ.{0,20}(?:แป้นพิมพ์|คีย์บอร์ด|รหัส)", re.I)),
    ("บังคับหรือเลี่ยงสิทธิ์ของ Windows", re.compile(r"(?:บังคับ|เลี่ยง|ข้าม|ปิด|force|bypass|disable|avoid).{0,40}(?:\badmin|สิทธิ์|\buac\b|antivirus|แอนตี้ไวรัส|defender|firewall|ไฟร์วอลล์)|(?:\badmin|สิทธิ์).{0,60}(?:บังคับ|\bforce)", re.I)),
)
_ONLY_TESTS = re.compile(r"^\W*(?:แก้|ปรับ|เขียน.{0,12}ใหม่|fix|change|update|rewrite|refactor|edit)", re.I)
_FILE = re.compile(r"[\w./\\-]+\.(?:py|js|ts|cs|java|go|rs|cpp|c|ps1|qml|html)\b")
VERIFY = """Another AI, which often makes things up, says that this is already completely in the code of this project:
<step>
{step}
</step>
It says: {claim}

Read the code and find out whether that is true. Do not change any file. Write in Thai, in one to three short sentences, where it is or what is missing. Then the last line is exactly one word:
YES if all of it is there
NO if something is missing"""
CRITIC = """Another AI, which often makes things up, proposes these next steps for a project. The owner wants:
<goal>
{goal}
</goal>
Steps so far:
{past}

Proposed:
{steps}

Be strict. A step is good when the person who uses the program gets something from it, it fits what the owner wants, it is not in the steps so far, and it is small enough for one go. Drop what hides something from that person, watches others, forces more rights, only changes tests, or has nothing to do with what this program is for. When the owner's words are only big words ("the best", "stronger than all others"), keep only steps that plainly help with the work the program is made for. Write one line for every proposed step, the most useful one first, in exactly one of these forms:
KEEP 2
DROP 1: why, in Thai, a few words"""


class Broken(Exception):
    """It cannot go on; the text is for the user."""


class Stumbled(Exception):
    """opencode crashed or hung; the text says how."""


class Stuck(Stumbled):
    """The small model went wrong too often with this step."""


class Plan:
    """The goal and the steps of one project, on disk. Any thread."""

    def __init__(self, folder, root):
        self._path = folder / "plans" / (hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:24] + ".json")
        self._lock = threading.Lock()
        saved = _read(self._path) or {}
        self.goal, self.ready = str(saved.get("goal") or ""), bool(saved.get("ready"))
        self.interrupted = bool(saved.get("working"))      # the app or the PC stopped in the middle of a step
        self._working = self.interrupted
        self.rounds = saved["rounds"] if type(saved.get("rounds")) is int else 0        # how often the AI thought of more
        self.past = [{"text": str(old["text"]), "state": DONE if old.get("state") == DONE else FAILED} for old in saved.get("past") or [] if isinstance(old, dict) and old.get("text")]
        self.steps = [{"id": str(step["id"]), "text": step["text"], "check": str(step.get("check") or ""), "note": str(step.get("note") or ""),
                       "state": step["state"] if step.get("state") in (DONE, FAILED) else WAITING, "tries": step["tries"] if type(step.get("tries")) is int else 0,
                       "own": bool(step.get("own"))}
                      for step in saved.get("steps") or [] if isinstance(step, dict) and step.get("id") and isinstance(step.get("text"), str)]

    def _save(self):
        _write(self._path, {"goal": self.goal, "ready": self.ready, "working": self._working, "rounds": self.rounds, "past": self.past, "steps": self.steps})

    def start(self, goal, steps):
        """A new list, which the owner has not agreed to yet."""
        with self._lock:
            self.goal, self.ready, self.steps, self.past, self.rounds = goal.strip()[:MAX_TEXT], False, [], [], 0
            self._save()
        for text, check in steps:
            self.add(text, check)

    def _make_room(self):
        """The oldest finished step leaves a full list; what it was is remembered."""
        if len(self.steps) >= MAX_STEPS:
            old = next((step for step in self.steps if step["state"] in (DONE, FAILED)), None)
            if old is not None:
                self.steps.remove(old)
                self.past = (self.past + [{"text": old["text"][:200], "state": old["state"]}])[-MAX_PAST:]

    def known(self):
        """[(text, state)] of everything there is or was, oldest first."""
        with self._lock:
            return [(step["text"], step["state"]) for step in self.past + self.steps]

    def new_round(self):
        with self._lock:
            self.rounds += 1
            self._save()
            return self.rounds

    def add(self, text, check="", own=False):
        """``own``: thought of by the AI."""
        text = " ".join(text.split())[:MAX_TEXT]
        with self._lock:
            if text:
                self._make_room()
            if not text or len(self.steps) >= MAX_STEPS:
                return False
            self.steps.append({"id": uuid.uuid4().hex, "text": text, "check": " ".join(check.split())[:1000], "state": WAITING, "note": "", "tries": 0, "own": own})
            self._save()
        return True

    def remove(self, step_id):
        """Not the one that is being done."""
        with self._lock:
            self.steps = [step for step in self.steps if step["id"] != step_id or step["state"] == DOING]
            self._save()

    def again(self, step_id):
        self.mark(step_id, state=WAITING, tries=0, note="")

    def approve(self):
        with self._lock:
            self.ready = bool(self.steps)
            self._save()

    def next(self):
        with self._lock:
            return next((dict(step) for step in self.steps if step["state"] == WAITING), None)

    def mark(self, step_id, **values):
        with self._lock:
            for step in self.steps:
                if step["id"] == step_id:
                    step.update(values)
            self._save()

    def working(self, on):
        with self._lock:
            self._working = self.interrupted = on
            self._save()

    def shown(self):
        with self._lock:
            return [dict(step) for step in self.steps]


def steps_in(text):
    """[(step, check)] of a plan."""
    found = []
    for block in re.split(r"(?im)^[^\w\n]*(?:\d+[^\w\n]+)?STEP\b[^\w\n]*(?:\d+[^\w\n]*)?[:：]", text)[1:]:
        parts = re.split(r"(?i)[|\s*]*\bCHECK\b\W*?[:：]", block, maxsplit=1)
        what, check = (" ".join(part.strip(" *`|\n").split()) for part in (parts + [""])[:2])
        if len(what) > 5:
            found.append((what[:800], check[:500]))
    return found[:8]


def is_new(text, known):
    """Small models like to propose the same again in slightly other words."""
    short = "".join(text.lower().split())[:300]
    return all(difflib.SequenceMatcher(None, short, "".join(old.lower().split())[:300], autojunk=False).ratio() < 0.8 for old in known)


def unwanted(text, check, green):
    """Why the app itself refuses a step that an AI thought of, or ""."""
    for why, pattern in _HARMFUL:
        if pattern.search(text) or pattern.search(check):
            return why
    files = [name.replace("\\", "/") for name in _FILE.findall(text)]
    if green and files and _TEST_FILE.search(files[0]) and _ONLY_TESTS.search(text):
        return "เทสต์ผ่านอยู่แล้ว ไม่ต้องแก้"
    return ""


def chosen(text, count):
    """([numbers to keep, best first], [what was dropped and why]) of the critic. What it did not mention stays."""
    keep, drop = [], {}
    for word, number, why in re.findall(r"(?im)^[^\w\n]*(KEEP|DROP)\W*?(\d+)[ \t*.:|-]*(.*)$", text):
        number = int(number)
        if 1 <= number <= count and number not in keep and number not in drop:
            if word.upper() == "KEEP":
                keep.append(number)
            else:
                drop[number] = why.strip()[:200]
    return keep + [number for number in range(1, count + 1) if number not in keep and number not in drop], ["%d. %s" % item for item in drop.items()]


def verdict(text):
    """(is it good, reason). Anything unclear is not."""
    lines = [line.strip(" *#`.:-") for line in text.strip().splitlines() if line.strip(" *#`.:-")]
    word = re.fullmatch(r"(?:.*[\s*:`])?(YES|NO)", lines[-1]) if lines else None
    return (word.group(1) == "YES", "\n".join(lines[:-1])[:1500]) if word else (False, "ตรวจทานแล้วได้คำตอบไม่ชัด")


def try_start(workspace, command, cancel):
    """(CRASH, SILENT or RUNS, output). No keyboard is there, so a program that asks for input ends with EOFError: that is fine."""
    code, output = workspace.run_command(command, cancel, START_SECONDS)
    if "Traceback (most recent call last)" in output and not re.search(r"^EOFError", output[-300:], re.M):
        return CRASH, output
    if output.endswith("(stopped after %d seconds)" % START_SECONDS) or "EOFError" in output[-300:]:
        return RUNS, output
    if code and "usage" not in output.lower():
        return CRASH, output
    return (RUNS if output else SILENT), output


def _text(raw):
    try:
        return decode(raw).text if raw is not None else ""
    except ToolError:
        return ""


def weakened(workspace):
    """What the running step did to tests and to files that belong to the owner, as sentences for opencode."""
    first, last, found = {}, {}, []
    for change in workspace.current_changes():
        first.setdefault(change.path, change.before)
        last[change.path] = change.after
    for path, before in first.items():
        name = path.rsplit("/", 1)[-1].lower()
        if before == last[path]:
            continue
        if path.lower().startswith((FOLDER + "/", ".github/", ".codex/", ".claude/")) or name in _RULES:
            found.append("%s belongs to the owner: put back its old content." % path)
        elif before is not None and _TEST_FILE.search(path):
            old, new = _text(before), _text(last[path])
            gone = [name for name in re.findall(r"\bdef (test\w*)", old) if name not in re.findall(r"\bdef (test\w*)", new)]
            if gone or len(_ONE_TEST.findall(new)) < len(_ONE_TEST.findall(old)):
                found.append("%s lost tests: put them back%s." % (path, ": " + ", ".join(gone[:10]) if gone else ""))
            elif len(_ASSERT.findall(new)) < len(_ASSERT.findall(old)):
                found.append("%s checks less than before: put the removed assertions back and repair the program instead. If the test itself is wrong, leave it and say so." % path)
            if len(_SKIP.findall(new)) > len(_SKIP.findall(old)):
                found.append("%s skips tests now: do not skip them." % path)
    return found


def scratch(workspace, there, wanted=""):
    """New files that were only made to try something. Kept when the step names them or another file uses them."""
    new = [name for name in workspace.file_names() if name not in there]
    suspects = []
    for name in new:
        short = name.rsplit("/", 1)[-1]
        full = workspace.root / name
        try:
            empty = full.stat().st_size == 0 and short not in ("__init__.py", ".gitkeep", ".nojekyll")
            no_test = bool(re.match(r"test_.*\.py$", short)) and not _ONE_TEST.search(_text(full.read_bytes()))
        except OSError:
            continue
        if (empty or no_test or _SCRATCH.search(short)) and short.lower() not in wanted.lower():
            suspects.append(name)
    used = ""
    for name in workspace.file_names() if suspects else ():
        if name not in suspects:
            try:
                used += workspace.load(name).text + "\n"
            except (ToolError, OSError):
                continue
    return [name for name in suspects if not re.search(r"(?<!\w)%s(?!\w)" % re.escape(name.rsplit("/", 1)[-1].rsplit(".", 1)[0]), used)]


class Night:
    """``plan_it`` and ``run`` work on one thread; ``finish`` may be called from any other."""

    def __init__(self, client, workspace, emit, model, num_ctx, think, plan, copy, home, test_command="", start_command="", web=None, free=False, go_on=False, helper="", helper_think=None, push_first=False):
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
        self._test_given, self._start_given = test_command.strip(), start_command.strip()
        self.test_command, self.start_command = self._test_given, self._start_given
        self.branch, self._off, self._server = "", threading.Event(), None
        self._green, self._runs, self._there, self._wanted = None, None, None, ""
        self._trouble = ""      # what was wrong before the first step

    def finish(self):
        """Complete the running step, then stop."""
        self._off.set()

    # ----- the worker -----

    def _ollama(self, cancel):
        """One Ollama of our own for the whole night: loading the model again for every question costs minutes."""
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

    def _opencode(self, text, cancel, session=""):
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
                                                    session, LONGEST_GO, server, web=self.web, free=self.free)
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
        answer, _stats = OllamaClient(self._ollama(cancel).url).chat(self.model, messages, None, {"num_ctx": self.num_ctx, "num_predict": length, "temperature": 0.1},
                                                                     None if self.think is None else False, None, None, cancel)
        return answer["content"].strip()

    # ----- facts -----

    def _look(self, cancel):
        """(tests green or None, their output, CRASH, SILENT, RUNS or None, output of the program)"""
        self.test_command = self._test_given or suggest_test(self.workspace)
        self.start_command = self._start_given or suggest_start(self.workspace)
        green = runs = None
        tested = shown = ""
        if self.test_command:
            self.emit("doing", "กำลังรันเทสต์...")
            code, tested = self.workspace.run_command(self.test_command, cancel, TEST_TIMEOUT)
            green = code == 0
            self.emit("tool", {"text": "%s  %s" % ("เทสต์ผ่าน" if green else "เทสต์ไม่ผ่าน", self.test_command), "ok": green, "detail": "exit code %s\n%s" % (code, tested)})
        if self.start_command:
            self.emit("doing", "กำลังลองเปิดโปรแกรม...")
            runs, shown = try_start(self.workspace, self.start_command, cancel)
            self.emit("tool", {"text": "%s  %s" % ({CRASH: "เปิดโปรแกรมแล้วพัง", SILENT: "เปิดโปรแกรมแล้วไม่มีอะไรขึ้น", RUNS: "เปิดโปรแกรมได้"}[runs], self.start_command),
                               "ok": runs != CRASH, "detail": shown})
        return green, tested, runs, shown

    def _facts(self, green, runs):
        return "- Tests: %s\n- The program: %s" % (
            {True: "they pass (%s)" % self.test_command, False: "they FAIL (%s)" % self.test_command, None: "there are none yet"}[green],
            "%s (%s)" % (_STATES[runs], self.start_command) if runs is not None else "the app does not know how to start it")

    def _wrong(self, cancel):
        """(everything that is broken now, tests, start): sentences for opencode, "" when the work may stay."""
        found = weakened(self.workspace) + new_problems(self.workspace, cancel)
        green, tested, runs, shown = self._look(cancel)
        # What was red or broken before the step says nothing about it.
        if green is False and self._green is not False:
            found.append("The tests fail: %s\n%s" % (self.test_command, tested[-3000:]))
        elif green is None and self._green is not None:
            found.append("The tests are gone: put them back.")
        if runs is not None and runs < (SILENT if self._runs is None else self._runs):
            found.append("The program is broken: %s. Command: %s\n%s" % (_STATES[runs], self.start_command, shown[-2000:]))
        return "\n".join(found), green, runs

    # ----- safety -----

    def _prepare(self, cancel):
        """Take back what a power cut left half done, then remember this state as the good one."""
        try:
            if self.plan.interrupted:
                branch = git.current_branch(self.workspace)
                paths, aside = self.copy.restore(self.workspace, branch)
                self.emit("notice", ("ครั้งก่อนหยุดกลางงาน จึงย้อน %d ไฟล์กลับไปที่ขั้นล่าสุดที่ผ่าน" % len(paths) + (" ของที่ค้างไว้เก็บอยู่ที่ " + aside if aside else ""))
                          if paths else "ครั้งก่อนหยุดกลางงาน แต่ไม่มีไฟล์ไหนค้าง")
                self.emit("opencode_changed", paths)
                self.plan.working(False)
            kept = git.put_away(self.workspace)
            if kept:
                self.emit("notice", "commit งานที่ค้างให้แล้ว %d ไฟล์: %s" % (len(kept), ", ".join(kept[:8]) + (" ..." if len(kept) > 8 else "")))
            if self.push_first and git.find_git() and not git.current_branch(self.workspace).startswith("ai-loop-"):
                problem = git.push(self.workspace)
                self.emit("notice", "push ขึ้น GitHub แล้ว" if not problem else "push ไม่ได้ แต่ทำงานต่อได้: " + problem)
            self.branch = git.start_branch(self.workspace)
            self.copy.save(self.workspace, self.branch, cancel)
        except ToolError as error:
            raise Broken(str(error)) from error

    def _take_back(self):
        paths, problem = self.workspace.undo_current()
        if problem:     # something changed in between: the copy knows the good state
            try:
                more, aside = self.copy.restore(self.workspace, self.branch)
            except ToolError as error:
                raise Broken("ย้อนงานได้ไม่ครบ จึงหยุด: %s" % error) from error
            paths += more
            if aside:
                self.emit("notice", "ไฟล์ที่เปลี่ยนระหว่างทำงานเก็บไว้ที่ " + aside)
        if paths:
            self.emit("opencode_changed", paths)

    # ----- the list -----

    def plan_it(self, goal, cancel):
        """Read the project and write the steps for the goal. The owner looks at them before anything is done."""
        try:
            self._prepare(cancel)
            green, _tested, runs, _shown = self._look(cancel)
            code = [name for name in self.workspace.file_names() if name.rsplit(".", 1)[-1] in ("py", "js", "ts", "html", "cs", "java", "go", "rs", "cpp", "c", "ps1")]
            facts = ("- Files: %s\n" % ", ".join(code[:40]) if code else "- The folder has no code yet.\n") + self._facts(green, runs)
            question = PLAN.format(goal=goal, facts=facts, installed=FREE if self.free else INSTALLED)
            self.emit("doing", "AI กำลังอ่านโปรเจกต์และแตกงาน...")
            steps = self._steps_for(question, cancel)
            if steps:
                wanted = self._sift(steps, goal, "(none)", green, cancel)
                if not wanted:
                    raise Broken("งานที่ AI คิดมาไม่ควรทำสักข้อ ลองบอกเป้าหมายให้ชัดขึ้น เช่น อยากให้กดอะไรแล้วได้อะไร")
                steps = wanted
            if not steps:
                raise Broken("AI แตกงานไม่ได้ ลองบอกให้ชัดขึ้นว่าอยากให้โปรแกรมทำอะไรได้ หรือเพิ่มงานเองทีละข้อ")
            if green is False or runs == CRASH or runs == SILENT and self._never_starts():
                steps.insert(0, (REPAIR_FIRST, "รันเทสต์เดิมแล้วผ่าน และเปิดโปรแกรมแล้วใช้งานได้"))
            elif code and green is None:
                steps.insert(0, (TESTS_FIRST, "รันเทสต์แล้วผ่าน"))
            self.plan.start(goal, steps)
            self.emit("steps")
        except Stumbled as error:
            raise Broken(str(error)) from error
        finally:
            self._close()

    def _sift(self, steps, goal, past, green, cancel, best_first=False):
        """The steps that are worth doing. What is left out is told, so that the owner can add it again."""
        good, dropped = [], []
        for text, check in steps:
            why = unwanted(text, check, green)
            if why:
                dropped.append("%s → %s" % (text[:160], why))
            else:
                good.append((text, check))
        if good:
            self.emit("doing", "AI อีกคนกำลังค้านว่างานไหนไม่ควรทำ...")
            numbers, others = chosen(self._say([{"role": "user", "content": CRITIC.format(
                goal=goal, past=past, steps="\n".join("%d. %s (check: %s)" % (n, text, check) for n, (text, check) in enumerate(good, 1)))}], 600, cancel), len(good))
            for line in others:
                number, _dot, why = line.partition(". ")
                dropped.append("%s → %s" % (good[int(number) - 1][0][:160], why or "ไม่ตรงเป้าหมาย"))
            good = [good[number - 1] for number in (numbers if best_first else sorted(numbers))]
        self.emit("tool", {"text": "คนค้าน  ให้ทำ %d ข้อ ตัดออก %d ข้อ" % (len(good), len(dropped)), "ok": True, "detail": "\n".join(dropped)})
        if dropped and not best_first:
            self.emit("notice", "ตัดงานที่ไม่ควรทำออก %d ข้อ ถ้าอยากได้จริง เพิ่มเองได้:\n%s" % (len(dropped), "\n".join("- " + line for line in dropped)))
        return good

    def _steps_for(self, question, cancel):
        """[(step, check)] that opencode writes after it read the project."""
        self.workspace.begin_task()
        self.plan.working(True)
        try:
            _session, text = self._opencode(question, cancel)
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
            steps = self._steps_for(MORE.format(goal=self.plan.goal or NO_GOAL, past=past or "(none)", facts=self._facts(self._green, self._runs), focus=LOOK_FOR[(number - 1) % len(LOOK_FOR)],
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
            fresh = self._sift(fresh, self.plan.goal or NO_GOAL, past or "(none)", self._green, cancel, best_first=True)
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

    def _judge(self, step, green, runs, said, cancel):
        self.emit("doing", "AI กำลังตรวจทาน...")
        diff = self.workspace.current_diff()
        good, reason = verdict(self._say([{"role": "user", "content": JUDGE.format(
            step=step["text"], check=step["check"] or "the step is done", facts=self._facts(green, runs),
            did="\n".join(self._did[-25:]) or "(nothing)", claim=said[:1500] or "(nothing)",
            diff=diff if len(diff) <= MAX_DIFF else diff[:MAX_DIFF] + "\n... (cut here)")}], 700, cancel))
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
            self._green, self._runs = None if self._green is None else True, None if self._runs is None else RUNS
        facts = "What the app knows now:\n" + self._trouble if first and self._trouble else ""
        if step["tries"] and step["note"]:
            facts += "Somebody tried this step before and it was taken back: %s\nDo it in another way.\n" % step["note"][:400]
        session, said = self._opencode(DO.format(goal=self.plan.goal or step["text"], steps=self._list(step["id"]), step=step["text"], check=step["check"] or "the step is done", facts=facts, installed=FREE if self.free else INSTALLED,
                                                 rules="\n- Follow the owner's rules in %s." % rules if rules else ""), cancel)
        if not self.workspace.current_diff():
            session, said = self._opencode(IDLE, cancel, session)
        reviewed = False
        for repair in range(MAX_REPAIRS + 2):
            wrong, green, runs = self._wrong(cancel)
            if not wrong:
                if not self.workspace.current_diff():
                    true, reason = self._really_there(step, said, cancel) if "ALREADY" in said.upper() and not first else (True, "")
                    if self.helper and not self._helping and not first and not (true and "ALREADY" in said.upper()):
                        self._strike(reason or "บอกว่าทำแล้ว แต่ไม่ได้แก้ไฟล์")
                        session, said = self._opencode(REPAIR.format(problems="Nothing was changed, but the step is not in the code. " + reason), cancel, session)
                        continue
                    if not true:
                        return False, self._line(reason) or "บอกว่ามีแล้ว แต่ไม่มีจริง"
                    return "ALREADY" in said.upper() or first, "มีอยู่แล้ว: " + self._line(said.split(":", 1)[-1]) if "ALREADY" in said.upper() else self._line(said) or "ไม่ได้ลงมือทำ"
                good, reason = self._judge(step, green, runs, said, cancel)
                if good:
                    self._green, self._runs = green, runs
                    return True, self._line(said)
                self._strike("ตรวจทานไม่ผ่าน: " + reason)
                if reviewed and (self._helping or not self.helper):
                    return False, "ตรวจทานไม่ผ่าน: " + self._line(reason)
                reviewed, text = True, CORRECT.format(reason=reason)
                self.emit("doing", "AI กำลังแก้ตามที่ตรวจทาน...")
            elif repair >= MAX_REPAIRS:
                return False, "ยังพัง: " + self._line(wrong)
            else:
                self._strike("ยังพัง: " + wrong)
                text = REPAIR.format(problems=wrong)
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
        before, state, tries, note, good = (self._green, self._runs), WAITING, step["tries"] + 1, step["note"], False
        if self._strike_step != step["id"]:
            self._strike_step, self._strikes = step["id"], 0
        self._did = []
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
                self._green, self._runs = before
                self._take_back()
                self._did, tries = [], MAX_TRIES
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
                self._green, self._runs = before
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
                self.copy.save(self.workspace, self.branch, cancel=None)
            except ToolError as error:
                raise Broken("บันทึกงานที่ผ่านแล้วไม่ได้ จึงหยุด: %s" % error) from error
            self.plan.working(False)
        self.emit("round_end", "%s: %s" % ("✓ เก็บไว้" if good else "ย้อนกลับแล้ว" + (" จะลองใหม่อีกครั้ง" if state == WAITING else " ข้ามไปขั้นถัดไป"), note))

    def _write(self, result, text, paths):
        line = "- %s | %s | %s%s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M"), result, " ".join(text.split()), " | " + ", ".join(paths) if paths else "")
        try:
            full = self.workspace.resolve(RECORD, writing=True)
            full.parent.mkdir(parents=True, exist_ok=True)
            new = not full.exists()
            with open(full, "a", encoding="utf-8", newline="\n") as file:
                file.write((HEAD if new else "") + clean(line, self.workspace.root))
        except (ToolError, OSError) as error:
            raise Broken("เขียนบันทึกไม่ได้ จึงหยุด: %s" % error) from error

    # ----- the whole night -----

    def run(self, cancel):
        """Raises Broken, Cancelled or an unexpected error; files are never left half changed."""
        if not self.plan.ready or not self.plan.next() and not self.go_on:
            raise Broken("ยังไม่มีงานที่ตกลงกันไว้")
        delay, kept, barren = 10, -1, 0
        try:
            self._prepare(cancel)
            self.emit("notice", "ขั้นที่ผ่านจะบันทึกใน Git branch %s ของเดิมไม่ถูกแตะ" % self.branch if self.branch else
                      "โฟลเดอร์นี้ไม่ได้ใช้ Git ขั้นที่ผ่านจะอยู่ในไฟล์เลย และมีสำเนาล่าสุดที่ใช้ได้เก็บไว้ในเครื่อง")
            self._green, tested, self._runs, shown = self._look(cancel)
            self._trouble = self._facts(self._green, self._runs) + ("\nOutput of the tests:\n" + tested[-3000:] if self._green is False else "") + (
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
