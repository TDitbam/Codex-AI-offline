"""What runs on this PC and how busy it is, for the AI that writes code. It only looks; nothing is changed here.

So the AI can see that a program hangs and think about why, instead of ending programs at random.
"""
import json
import os
import shutil
import subprocess
import time

from .process import NO_WINDOW, popen
from .workspace import ToolError

TIMEOUT = 40        # a hanging window makes Windows wait some seconds for it
MOST = 15
# Ending one of these ends the session of the user or Windows itself.
WINDOWS = {"system", "registry", "memory compression", "secure system", "smss", "csrss", "wininit", "winlogon", "services", "lsass", "lsaiso", "svchost", "dwm", "explorer", "fontdrvhost",
           "sihost", "ctfmon", "taskhostw", "runtimebroker", "spoolsv", "msmpeng", "securityhealthservice", "conhost", "logonui", "userinit", "audiodg", "wudfhost", "dllhost", "searchindexer"}
# Two looks one second apart give the load of now. No window titles: they can be private.
PROGRAMS = """$first = @{}; Get-Process | ForEach-Object { $first[$_.Id] = $_.CPU }; Start-Sleep 1
$cores = [Environment]::ProcessorCount
@(Get-Process | ForEach-Object { $cpu = if ($null -ne $_.CPU -and $null -ne $first[$_.Id]) { [Math]::Round(($_.CPU - $first[$_.Id]) * 100 / $cores) } else { 0 }
    $since = try { [int]((Get-Date) - $_.StartTime).TotalMinutes } catch { -1 }
    [pscustomobject]@{ id = $_.Id; name = $_.ProcessName; cpu = $cpu; mb = [int]($_.WorkingSet64 / 1MB); hangs = ($_.MainWindowHandle -ne 0 -and -not $_.Responding); minutes = $since } }) | ConvertTo-Json -Compress"""
SERVICES = "@(Get-Service | ForEach-Object { [pscustomobject]@{ name = $_.Name; title = $_.DisplayName; state = [string]$_.Status } }) | ConvertTo-Json -Compress"


def _run(arguments, cancel, timeout=TIMEOUT):
    """The output of a small program, "" when it does not work."""
    try:
        process = popen(arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **NO_WINDOW)
    except OSError:
        return ""
    cancel.on_cancel(process.kill)
    try:
        output, _none = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        return ""
    finally:
        cancel.forget(process.kill)
    cancel.check()
    return output.decode("utf-8", "replace") if process.returncode == 0 else ""


def _list(script, cancel):
    text = _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + script], cancel)
    try:
        found = json.loads(text)
    except ValueError:
        raise ToolError("Windows did not answer. Try again later.") from None
    return [found] if isinstance(found, dict) else found


def programs(cancel):
    """[{id, name, cpu (percent of the whole PC), mb, hangs, minutes (-1: unknown)}]"""
    return _list(PROGRAMS, cancel)


def services(cancel):
    return _list(SERVICES, cancel)


def _memory():
    """(used, whole) in GB"""
    import ctypes

    class Status(ctypes.Structure):     # MEMORYSTATUSEX
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32), ("sizes", ctypes.c_uint64 * 7)]
    status = Status(length=ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return 0, 0
    return (status.sizes[0] - status.sizes[1]) / 2**30, status.sizes[0] / 2**30


def _processor():
    """Percent of the whole PC, over half a second."""
    import ctypes

    def times():
        values = [ctypes.c_uint64() for _ in range(3)]
        ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, values))
        return [value.value for value in values]
    before = times()
    time.sleep(0.5)
    idle, kernel, user = (new - old for new, old in zip(times(), before))
    return round(100 * (kernel + user - idle) / (kernel + user)) if kernel + user else 0        # "kernel" contains "idle"


def _graphics(cancel):
    tool = shutil.which("nvidia-smi")
    text = _run([tool, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"], cancel, 10) if tool else ""
    lines = []
    for line in text.strip().splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) == 5:
            lines.append("Graphics: %s, %s%% busy, %s of %s MB used, %s C" % tuple(parts))
    return lines or ["Graphics: unknown (only NVIDIA cards can be asked)"]


def machine(root, cancel):
    used, whole = _memory()
    disk = shutil.disk_usage(root)
    return "\n".join(["Processor: %d%% busy" % _processor(), "Memory: %.1f of %.1f GB used" % (used, whole), *_graphics(cancel),
                      "Disk of the project: %.0f of %.0f GB free" % (disk.free / 1e9, disk.total / 1e9)])


def table(rows, mine, wanted=""):
    """The programs worth knowing about: of this job, hanging ones, and the busiest."""
    wanted = wanted.strip().lower().removesuffix(".exe")
    if wanted:
        rows = [row for row in rows if wanted in row["name"].lower() or wanted == str(row["id"])]
        chosen = sorted(rows, key=lambda row: row["id"] not in mine)[:40]
    else:
        busy = sorted(rows, key=lambda row: -row["cpu"])[:MOST // 2] + sorted(rows, key=lambda row: -row["mb"])[:MOST // 2]
        chosen = [row for row in rows if row["id"] in mine or row["hangs"]]
        chosen += [row for number, row in enumerate(busy) if row not in chosen and row not in busy[:number]]
    if not chosen:
        return "No such program runs."
    return "\n".join("%s (%d): processor %d%%, memory %d MB%s%s%s" % (
        row["name"], row["id"], row["cpu"], row["mb"], ", runs for %d minutes" % row["minutes"] if row["minutes"] >= 0 else "",
        ", DOES NOT ANSWER (hangs)" if row["hangs"] else "", ", started by you" if row["id"] in mine else "") for row in chosen)


def is_windows(name):
    return os.path.basename(name).lower().removesuffix(".exe") in WINDOWS
