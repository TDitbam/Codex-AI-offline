"""Facts about the work of the night that need no AI: does the program start, do its tests pass, were tests weakened, what is scrap."""
import re
from concurrent.futures import ThreadPoolExecutor

from .project import python_of
from .worklog import FOLDER
from .workspace import decode, ToolError

START_SECONDS = 8       # a program that still runs then has started well
TEST_SECONDS = 120      # for one file of tests
AT_ONCE = 8             # files of tests at the same time
CRASH, SILENT, RUNS = 0, 1, 2
_STATES = {CRASH: "it CRASHES when it is started", SILENT: "it ends at once and shows nothing", RUNS: "it starts and runs"}
_TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*$|[._-](test|spec)\.[^/]+$|(^|/)conftest\.py$", re.I)
_ONE_TEST = re.compile(r"^\s*(?:async\s+)?(?:def\s+test|func\s+Test|(?:it|test)\s*[(.]|#\[test\]|@Test\b|\[(?:Fact|Test|TestMethod|Theory)\b)", re.M)
_ASSERT = re.compile(r"\bassert\w*\b|\bexpect\s*\(|\bt\.(?:Error|Fatal)", re.I)
_SKIP = re.compile(r"\bskip|xfail|\b(?:it|test|describe)\.only\b|\bxit\(|#\[ignore", re.I)
_RULES = {"codex.md", "agents.md", "claude.md"}
# Files small models leave behind when they try something.
_SCRATCH = re.compile(r"^(?:tmp|temp|debug|fix|check|find|try|scratch|summary|output|test_(?:output|results?))(?:[_\d-][^.]*)?\.(?:py|js|ts|txt|md|log|ps1|bat)$|\.(?:bak|orig|old|new|tmp)$", re.I)


def try_start(workspace, command, cancel):
    """(CRASH, SILENT or RUNS, output). No keyboard is there, so a program that asks for input ends with EOFError: that is fine."""
    code, output = workspace.run_command(command, cancel, START_SECONDS)
    if "Traceback (most recent call last)" in output and not re.search(r"^EOFError", output[-300:], re.M):
        return CRASH, output
    if output.endswith("(stopped after %d seconds)" % START_SECONDS) or "EOFError" in output[-300:]:
        return RUNS, output
    if code and code != 0 and ("usage" not in output.lower()):
        return CRASH, output
    return (RUNS if output else SILENT), output


def test_files(workspace):
    """{file: the program that runs it} for tests in Python."""
    found = {}
    for name in workspace.file_names():
        if re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", name):
            try:
                text = workspace.load(name).text
            except (ToolError, OSError):
                continue
            if re.search(r"^\s*(?:async\s+)?def test_", text, re.M):
                found[name] = "unittest" if "unittest" in text else "pytest -q"
    return found


def run_tests(workspace, files, cancel):
    """{test that fails: the end of what its file printed}. Each file runs by itself, so one that hangs does not stop the others."""
    def one(item):
        name, runner = item
        code, output = workspace.run_command('$env:QT_QPA_PLATFORM = "offscreen"; %s -X utf8 -m %s "%s"' % (python_of(workspace.root), runner, name), cancel, TEST_SECONDS)
        if not code or "No module named pytest" in output or re.search(r"^(?:Ran 0 tests|no tests ran)", output, re.M):
            return {}
        failed = re.findall(r"^(?:FAIL|ERROR): (\S+) \(", output, re.M) + re.findall(r"^(?:FAILED|ERROR) \S+?::(\S+)", output, re.M)
        return {"%s in %s" % (test, name): output for test in failed or ["(the whole file stops)"]}
    with ThreadPoolExecutor(AT_ONCE) as pool:
        return {test: output for part in pool.map(one, files.items()) for test, output in part.items()}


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
