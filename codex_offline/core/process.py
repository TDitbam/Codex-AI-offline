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
