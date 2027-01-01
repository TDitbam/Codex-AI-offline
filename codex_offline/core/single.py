"""One running copy for each data folder: a second start only brings the first window back.

A named event of Windows does both jobs: it exists while a copy runs, and setting it wakes that copy.
"""
import ctypes
import hashlib
import os
import threading
import time

ALREADY_EXISTS, ACCESS_DENIED, FOREVER = 183, 5, 0xFFFFFFFF


class Single:
    def __init__(self, folder):
        self.name = "Local\\CodexAIOffline-" + hashlib.sha256(str(folder).lower().encode("utf-8")).hexdigest()[:24]
        self._event, self._closing, self._thread = None, False, None
        if os.name == "nt":
            self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self._kernel.CreateEventW.restype = ctypes.c_void_p
            self._kernel.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
            for function in (self._kernel.SetEvent, self._kernel.CloseHandle):
                function.argtypes = [ctypes.c_void_p]
            self._kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]

    def take(self, wait=0.0):
        """"first", "running" (that copy was asked to show itself) or "refused" (it runs as admin, we do not).

        ``wait``: seconds to let a copy that is just closing go away.
        """
        if os.name != "nt":
            return "first"
        end = time.monotonic() + wait
        while True:
            handle = self._kernel.CreateEventW(None, False, False, self.name)
            error = ctypes.get_last_error()
            if not handle:
                if time.monotonic() >= end:
                    return "refused" if error == ACCESS_DENIED else "first"
            elif error != ALREADY_EXISTS:
                self._event = handle
                return "first"
            else:
                late = time.monotonic() >= end
                if late:
                    ctypes.WinDLL("user32").AllowSetForegroundWindow(FOREVER)   # or its window only blinks in the taskbar
                    self._kernel.SetEvent(handle)
                self._kernel.CloseHandle(handle)
                if late:
                    return "running"
            time.sleep(0.1)

    def listen(self, show):
        """Call ``show()``, on a thread of its own, each time the app is started again."""
        if self._event is None:
            return

        def run():
            while self._kernel.WaitForSingleObject(self._event, FOREVER) == 0 and not self._closing:
                show()
        self._thread = threading.Thread(target=run, name="single", daemon=True)
        self._thread.start()

    def close(self):
        if self._event is None:
            return
        self._closing = True
        if self._thread is not None:
            self._kernel.SetEvent(self._event)
            self._thread.join(2)
        self._kernel.CloseHandle(self._event)
        self._event = None
