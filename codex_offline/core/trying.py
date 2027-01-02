"""Tools with which the AI tries its own work: run the tests, use a window of the program, find the right command.

run_tests: the tests of the project, each file by itself, see night_checks.py.
program_window: sees and uses the windows of programs that the running job started, and no others: not this app,
not other programs of the user. It works through UI Automation of Windows, so the mouse stays where it is. Qt and QML tell everything; tkinter and Windows Forms do not.
find_command: looks on this PC which command there is and how it is written; nothing is run for that.
"""
import json
import re

from .chat import tool_of
from .night_checks import run_tests, test_files
from .process import NO_WINDOW, popen
from .shells import decode
from .workspace import _kill_tree, ToolError

TESTS_TOOL = tool_of("run_tests", "Run the tests of the project and see which ones fail and why. Use it after you changed code.", [],
                     file=("string", "Only files with this in their name, for example test_calc.py. Without it all of them run"))
WINDOW_TOOL = tool_of("program_window", "See and use the window of a program that you started with run_command (background=yes): read its texts and buttons, click a button, write into a field.", ["action"],
                      action=("string", "look, click or write"), name=("string", "click, write: the name of the button or field, or its number from look, such as #3"),
                      text=("string", "write: the new text of the field"))
COMMAND_TOOL = tool_of("find_command", "Find the right command on this PC and how it is written. Use it before you guess, and when a command was not found or refused its options.", ["about"],
                       about=("string", "The name of a command such as Get-ChildItem or robocopy, or a few English words such as: list process port"))
HINT = """After a change run the tests with {name}_run_tests. To try a program with a window: start it with {name}_run_command and background=yes, then use {name}_program_window with action look, click or write, and end it with {name}_stop_program.
When you do not know a command, or one failed as not found or with wrong options, do not guess again: ask {name}_find_command, then the internet if you have it.
"""
MAX_TEXT = 5000
SECONDS = 40
_SHELL_WORDS = {"the", "a", "an", "of", "in", "on", "for", "to", "how", "command", "powershell", "windows", "and", "with", "by", "all"}

_WINDOW = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$ask = $env:CODEX_ASK | ConvertFrom-Json
$A = [System.Windows.Automation.AutomationElement]; $all = [System.Windows.Automation.Condition]::TrueCondition
function Get-Parts {
    $number = 0
    foreach ($window in $A::RootElement.FindAll('Children', $all)) {
        if ($ask.pids -notcontains $window.Current.ProcessId) { continue }
        [pscustomobject]@{ Number = 0; Element = $window; Kind = 'window'; Name = $window.Current.Name }
        foreach ($part in $window.FindAll('Descendants', $all)) {
            $now = $part.Current
            $kind = $now.ControlType.ProgrammaticName -replace '^ControlType\.', ''
            if ($kind -in 'TitleBar', 'Thumb', 'ScrollBar', 'Separator') { continue }
            $value = ''; $pattern = $null
            if ($part.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern) -and -not $now.IsPassword) { $value = $pattern.Current.Value }
            if (-not $now.Name -and -not $value -and $kind -notin 'Edit', 'Button', 'CheckBox', 'ComboBox') { continue }
            $number++
            if ($number -gt 150) { return }
            [pscustomobject]@{ Number = $number; Element = $part; Kind = $kind; Name = $now.Name; Value = $value; Off = -not $now.IsEnabled }
        }
    }
}
function Show-Parts {
    foreach ($part in Get-Parts) {
        if ($part.Kind -eq 'window') { "Window: " + $part.Name; continue }
        "#$($part.Number) $($part.Kind) '$($part.Name)'" + $(if ($part.Value) { " = '$($part.Value)'" }) + $(if ($part.Off) { ' (switched off)' })
    }
}
if ($ask.action -ne 'look') {
    $parts = @(Get-Parts | Where-Object Number)
    $found = @($parts | Where-Object { "#$($_.Number)" -eq $ask.name })
    if (-not $found) { $found = @($parts | Where-Object { $_.Name -eq $ask.name }) }
    if ($ask.action -eq 'write' -and $found.Count -gt 1) { $fields = @($found | Where-Object Kind -eq 'Edit'); if ($fields) { $found = $fields } }
    if ($ask.action -eq 'click' -and $found.Count -gt 1) { $buttons = @($found | Where-Object Kind -eq 'Button'); if ($buttons) { $found = $buttons } }
    if (-not $found) { "ERROR There is nothing named '$($ask.name)'."; Show-Parts; exit }
    $element = $found[0].Element; $pattern = $null; $done = $false
    if ($ask.action -eq 'write') {
        if ($element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) { $pattern.SetValue([string]$ask.text); $done = $true }
    } else {
        foreach ($way in @(@([System.Windows.Automation.InvokePattern], 'Invoke'), @([System.Windows.Automation.TogglePattern], 'Toggle'), @([System.Windows.Automation.SelectionItemPattern], 'Select'), @([System.Windows.Automation.ExpandCollapsePattern], 'Expand'))) {
            if ($element.TryGetCurrentPattern($way[0]::Pattern, [ref]$pattern)) { $pattern.($way[1])(); $done = $true; break }
        }
    }
    if (-not $done) { "ERROR '$($found[0].Name)' ($($found[0].Kind)) does not take this action."; Show-Parts; exit }
    Start-Sleep -Milliseconds 600
}
Show-Parts
"""
_COMMAND = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ask = $env:CODEX_ASK | ConvertFrom-Json
$exact = @(Get-Command -Name $ask.about -ErrorAction SilentlyContinue | Select-Object -First 3)
foreach ($one in $exact) {
    if ($one.CommandType -eq 'Alias') { "$($one.Name) is a short name of $($one.Definition)"; $one = Get-Command $one.Definition -ErrorAction SilentlyContinue }
    if (-not $one) { continue }
    if ($one.CommandType -in 'Cmdlet', 'Function') { "PowerShell command $($one.Name)"; (Get-Command $one.Name -Syntax | Out-String).Trim() }
    else { "Program $($one.Name): $($one.Source)"; "See its options with: $($one.Name) --help   or   $($one.Name) /?" }
}
if ($ask.about -match '^\w+$') { $text = (cmd.exe /d /c "help $($ask.about)" | Out-String).Trim(); if ($text -and $text -notmatch 'not supported by the help utility') { "Command of cmd:"; $text } }
if (-not $exact) {
    $words = @($ask.words)
    if ($words) {
        Get-Command -CommandType Cmdlet, Function -ErrorAction SilentlyContinue | ForEach-Object {
            $name = $_.Name; $hits = @($words | Where-Object { $name -like "*$_*" }).Count
            if ($hits) { [pscustomobject]@{ Name = $name; Hits = $hits; Module = $_.Source } }
        } | Sort-Object @{ Expression = 'Hits'; Descending = $true }, @{ Expression = { $_.Name.Length } } | Select-Object -First 15 | ForEach-Object { "$($_.Name)  ($($_.Module))" }
    }
}
"""
# PowerShell names things in its own way.
_VERBS = {"list": "get", "show": "get", "find": "get", "read": "get", "delete": "remove", "kill": "stop", "end": "stop", "create": "new", "make": "new", "run": "start", "open": "start",
          "change": "set", "port": "nettcp", "file": "childitem", "files": "childitem", "folder": "childitem", "download": "webrequest", "processes": "process", "services": "service"}


def _ask(script, question, root, cancel):
    """What a fixed script prints. The words of the AI reach it only as data."""
    import subprocess
    import tempfile
    import time
    with tempfile.TemporaryFile() as output:
        process = popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], {"CODEX_ASK": json.dumps(question)},
                        cwd=root, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, **NO_WINDOW)
        end = time.monotonic() + SECONDS
        while process.poll() is None:
            if cancel.is_set() or time.monotonic() > end:
                _kill_tree(process)
                cancel.check()
                raise ToolError("It took too long.")
            time.sleep(0.05)
        output.seek(0)
        return decode(output.read()).replace("\r\n", "\n").strip()


class Trier:
    """``running()``: {process id: name} of what the job started."""

    def __init__(self, workspace, running):
        self.workspace, self.running = workspace, running

    def tools(self):
        return [(TESTS_TOOL, self.tests), (WINDOW_TOOL, self.window), (COMMAND_TOOL, self.command)]

    def tests(self, given, cancel):
        wanted = str(given.get("file") or "").strip().replace("\\", "/").lower()
        files = {name: runner for name, runner in test_files(self.workspace).items() if wanted in name.lower()}
        if not files:
            return "There is no test file" + (" with this name." if wanted else " in this project.")
        failed = run_tests(self.workspace, files, cancel)
        if not failed:
            return "All tests pass: " + ", ".join(sorted(files))
        shown, parts = set(), []
        for test, output in sorted(failed.items()):
            if output not in shown:     # one output for all tests of a file
                shown.add(output)
                parts.append(output[-2500:])
        return ("%d tests fail: %s\n\n" % (len(failed), ", ".join(sorted(failed))) + "\n\n".join(parts))[:8000]

    def window(self, given, cancel):
        action = str(given.get("action") or "look").strip().lower()
        action = {"type": "write", "press": "click", "read": "look", "list": "look"}.get(action, action)
        if action not in ("look", "click", "write"):
            raise ToolError("action must be look, click or write")
        name = str(given.get("name") or "").strip()
        line = re.match(r"(#\d+)\b|\w+ '(.*?)'", name)       # a whole line of "look", as small models copy it
        name = (line.group(1) or line.group(2)) if line else name
        if action != "look" and not name:
            raise ToolError("Say the name of the button or field.")
        pids = sorted(self.running())
        if not pids:
            raise ToolError("You have not started a program. Start it with run_command and background=yes.")
        said = _ask(_WINDOW, {"pids": pids, "action": action, "name": name, "text": str(given.get("text") or "")}, self.workspace.root, cancel)
        if not said:
            return "No window of your program is open (yet). Wait a moment, or look with system_status whether it still runs."
        if said.startswith("ERROR "):
            raise ToolError(said[6:][:MAX_TEXT])
        if "\n#" not in said:
            said += "\n(This window tells Windows nothing about its buttons, as with tkinter. You cannot use it from here: test its functions directly instead.)"
        return said[:MAX_TEXT]

    def command(self, given, cancel):
        about = " ".join(str(given.get("about") or "").split())[:100]
        if not about:
            raise ToolError("about is empty")
        words = [word for word in re.findall(r"[a-z]{2,}", about.lower()) if word not in _SHELL_WORDS]
        words = sorted({_VERBS.get(word, word) for word in words})
        plain = about if re.fullmatch(r"[\w.-]+", about) else ""        # no patterns: they would match everything
        found = _ask(_COMMAND, {"about": plain or "-", "words": words}, self.workspace.root, cancel)
        return (found[:MAX_TEXT] or "Nothing on this PC fits. Try other English words") + "\n(For how to use one, ask again with its exact name.)"
