"""Starting other programs from the packaged EXE.

PyInstaller points Windows' DLL search and some Qt variables at the app's own
files. Programs started from here would inherit that and could load the wrong
DLLs, so they get a clean environment instead.
"""
import os
import subprocess
import sys
import threading

_lock = threading.Lock()
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def clean_env(env, bundle):
    """``env`` without PyInstaller's variables and without paths inside ``bundle``."""
    if not bundle:
        return dict(env)
    inside = os.path.normcase(os.path.normpath(bundle))

    def ours(path):
        path = os.path.normcase(os.path.normpath(path))
        return path == inside or path.startswith(inside + os.sep)

    result = {}
    for key, value in env.items():
        if key.upper().startswith("_PYI"):
            continue
        parts = value.split(os.pathsep)
        kept = [part for part in parts if not (part and ours(part))]
        if len(kept) == len(parts):
            result[key] = value
        elif any(kept):
            result[key] = os.pathsep.join(kept)
    return result


def popen(arguments, extra_env=None, **options):
    bundle = getattr(sys, "_MEIPASS", None)
    env = clean_env(os.environ, bundle)
    env.update(extra_env or {})
    if not bundle or os.name != "nt":
        return subprocess.Popen(arguments, env=env, **options)
    import ctypes
    with _lock:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            return subprocess.Popen(arguments, env=env, **options)
        finally:
            ctypes.windll.kernel32.SetDllDirectoryW(ctypes.c_wchar_p(bundle))


class Group:
    """Everything a program starts, also what its own parent left behind: a job object of Windows.

    While it is open, all of it ends when this app ends, however that happens. Programs of the Microsoft
    Store, such as the python.exe in WindowsApps, run outside of every job object: those are found by their
    parent, by looking several times a second, because the parent is often gone a moment later.
    """

    def __init__(self, watch=True):
        """``watch``: also look for programs outside of the job object."""
        self._job, self._closed, self._lock = None, threading.Event(), threading.Lock()
        self._known, self._gone = {}, {}        # process id: when it was made; when it was seen to be gone
        if os.name != "nt":
            return
        import ctypes
        from ctypes import wintypes
        self._api = api = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, result, arguments in (
                ("CreateJobObjectW", wintypes.HANDLE, (wintypes.LPVOID, wintypes.LPCWSTR)), ("AssignProcessToJobObject", wintypes.BOOL, (wintypes.HANDLE, wintypes.HANDLE)),
                ("SetInformationJobObject", wintypes.BOOL, (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)),
                ("QueryInformationJobObject", wintypes.BOOL, (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID)),
                ("TerminateJobObject", wintypes.BOOL, (wintypes.HANDLE, wintypes.UINT)), ("CloseHandle", wintypes.BOOL, (wintypes.HANDLE,)),
                ("OpenProcess", wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)), ("TerminateProcess", wintypes.BOOL, (wintypes.HANDLE, wintypes.UINT)),
                ("GetProcessTimes", wintypes.BOOL, (wintypes.HANDLE, wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID)),
                ("CreateToolhelp32Snapshot", wintypes.HANDLE, (wintypes.DWORD, wintypes.DWORD)),
                ("Process32FirstW", wintypes.BOOL, (wintypes.HANDLE, wintypes.LPVOID)), ("Process32NextW", wintypes.BOOL, (wintypes.HANDLE, wintypes.LPVOID)),
                ("GetSystemTimeAsFileTime", None, (wintypes.LPVOID,)),
                ("QueryFullProcessImageNameW", wintypes.BOOL, (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, wintypes.LPVOID))):
            function = getattr(api, name)
            function.restype, function.argtypes = result, arguments
        self._job = api.CreateJobObjectW(None, None) or None
        self._ends_with_app(True)
        if self._job and watch:
            threading.Thread(target=self._watch, name="programs of the job", daemon=True).start()

    def _ends_with_app(self, on):
        import ctypes

        class Limits(ctypes.Structure):     # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            _fields_ = [("times", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("sizes", ctypes.c_size_t * 2), ("active", ctypes.c_uint32), ("affinity", ctypes.c_size_t),
                        ("classes", ctypes.c_uint32 * 2), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]
        if self._job:
            limits = Limits(flags=0x2000 if on else 0)     # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            self._api.SetInformationJobObject(self._job, 9, ctypes.byref(limits), ctypes.sizeof(limits))

    def add(self, process):
        """A program that was just started; what it starts from now on belongs to it."""
        if self._job:
            self._assign(int(process._handle))
            with self._lock:
                self._known[process.pid] = self._made(process.pid)

    def _assign(self, handle):
        self._api.AssignProcessToJobObject(self._job, handle)

    def _watch(self):
        while not self._closed.wait(0.2):
            self._look()

    def _made(self, pid):
        """When the process was made, in 0.1 microseconds; 0 when it does not run or may not be seen."""
        import ctypes
        handle = self._api.OpenProcess(0x1000, False, pid)
        if not handle:
            return 0
        try:
            made, ended, kernel, user = (ctypes.c_uint64() for _ in range(4))
            if not self._api.GetProcessTimes(handle, *map(ctypes.byref, (made, ended, kernel, user))) or ended.value:
                return 0
            return made.value
        finally:
            self._api.CloseHandle(handle)

    def _pairs(self):
        """[(process id, id of its parent)] of everything that runs."""
        import ctypes

        class Entry(ctypes.Structure):      # PROCESSENTRY32W
            _fields_ = [("size", ctypes.c_uint32), ("usage", ctypes.c_uint32), ("pid", ctypes.c_uint32), ("heap", ctypes.c_size_t), ("module", ctypes.c_uint32), ("threads", ctypes.c_uint32),
                        ("parent", ctypes.c_uint32), ("priority", ctypes.c_long), ("flags", ctypes.c_uint32), ("name", ctypes.c_wchar * 260)]
        shot = self._api.CreateToolhelp32Snapshot(2, 0)
        if not shot or shot == ctypes.c_void_p(-1).value:
            return []
        entry, found = Entry(size=ctypes.sizeof(Entry)), []
        try:
            more = self._api.Process32FirstW(shot, ctypes.byref(entry))
            while more:
                found.append((entry.pid, entry.parent))
                more = self._api.Process32NextW(shot, ctypes.byref(entry))
        finally:
            self._api.CloseHandle(shot)
        return found

    def _look(self):
        """Learn about new programs. Windows uses process ids again, so the times must fit: nothing of the user may be taken for ours."""
        import ctypes
        with self._lock:
            if not self._job:
                return
            for pid in self._members():
                if pid not in self._known or self._known[pid] != (made := self._made(pid)) and made:
                    self._known[pid] = self._made(pid)
                    self._gone.pop(pid, None)
            now = ctypes.c_uint64()
            self._api.GetSystemTimeAsFileTime(ctypes.byref(now))
            for pid, made in self._known.items():
                if pid not in self._gone and self._made(pid) != made:
                    self._gone[pid] = now.value
            pairs, more = self._pairs(), True
            while more:         # until the children of children are known too
                more = False
                for pid, parent in pairs:
                    if parent in self._known and (pid not in self._known or pid in self._gone):
                        made = self._made(pid)
                        if made and self._known[parent] and self._known[parent] <= made <= self._gone.get(parent, made) and self._known.get(pid) != made:
                            self._known[pid], more = made, True
                            self._gone.pop(pid, None)
                            handle = self._api.OpenProcess(0x0101, False, pid)      # PROCESS_SET_QUOTA | PROCESS_TERMINATE
                            if handle:
                                self._assign(handle)        # may be refused; then it is only known
                                self._api.CloseHandle(handle)

    def programs(self):
        """{process id: name such as "python.exe"}"""
        self._look()
        with self._lock:
            found = {pid: self.name_of(pid) for pid in self._known if pid not in self._gone} if self._job else {}
        return {pid: name for pid, name in found.items() if name}      # no name: it is just ending

    def _members(self):
        """The process ids in the job object."""
        import ctypes

        class Ids(ctypes.Structure):        # JOBOBJECT_BASIC_PROCESS_ID_LIST
            _fields_ = [("assigned", ctypes.c_uint32), ("count", ctypes.c_uint32), ("ids", ctypes.c_size_t * 2048)]
        ids = Ids()
        if not self._api.QueryInformationJobObject(self._job, 3, ctypes.byref(ids), ctypes.sizeof(ids), None):
            return []
        return list(ids.ids[:ids.count])

    def name_of(self, pid):
        """"" when it does not run or may not be seen."""
        import ctypes
        handle = self._api.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            text, size = ctypes.create_unicode_buffer(1024), ctypes.c_uint32(1024)
            return os.path.basename(text.value) if self._api.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)) else ""
        finally:
            self._api.CloseHandle(handle)

    def end(self, pid):
        """End one process, whether it belongs here or not. True when Windows did it."""
        if not self._job:
            return False
        handle = self._api.OpenProcess(0x0001, False, pid)      # PROCESS_TERMINATE
        if not handle:
            return False
        try:
            return bool(self._api.TerminateProcess(handle, 1))
        finally:
            self._api.CloseHandle(handle)

    def close(self, end):
        """``end``: also everything that still runs."""
        if end:
            for pid in self.programs():
                self.end(pid)       # those outside of the job object
        self._closed.set()
        with self._lock:
            job, self._job = self._job, None
        if job:
            if end:
                self._api.TerminateJobObject(job, 1)
            else:
                self._job = job
                self._ends_with_app(False)
                self._job = None
            self._api.CloseHandle(job)
