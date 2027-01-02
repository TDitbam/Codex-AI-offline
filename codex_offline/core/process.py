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

    While it is open, all of it ends when this app ends, however that happens.
    """

    def __init__(self):
        self._job = None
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
                ("QueryFullProcessImageNameW", wintypes.BOOL, (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, wintypes.LPVOID))):
            function = getattr(api, name)
            function.restype, function.argtypes = result, arguments
        self._job = api.CreateJobObjectW(None, None) or None
        self._ends_with_app(True)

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
            self._api.AssignProcessToJobObject(self._job, int(process._handle))

    def programs(self):
        """{process id: name such as "python.exe"}"""
        if not self._job:
            return {}
        import ctypes

        class Ids(ctypes.Structure):        # JOBOBJECT_BASIC_PROCESS_ID_LIST
            _fields_ = [("assigned", ctypes.c_uint32), ("count", ctypes.c_uint32), ("ids", ctypes.c_size_t * 2048)]
        ids = Ids()
        if not self._api.QueryInformationJobObject(self._job, 3, ctypes.byref(ids), ctypes.sizeof(ids), None):
            return {}
        return {pid: self.name_of(pid) for pid in ids.ids[:ids.count]}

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
        job, self._job = self._job, None
        if job:
            if end:
                self._api.TerminateJobObject(job, 1)
            else:
                self._job = job
                self._ends_with_app(False)
                self._job = None
            self._api.CloseHandle(job)
