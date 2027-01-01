"""System TTS: short spoken notices, so the user need not watch the window.

The clips are made once by tools/make_voice.py and shipped with the app, so
nothing here uses the internet. They play on the speakers and, if wanted, also
into CABLE Input (VB-CABLE), which other programs can use as a microphone.
"""
import ctypes
import logging
import os
import queue
import threading
import time
import wave
from pathlib import Path

CLIPS = Path(__file__).resolve().parents[1] / "voice"
# The key is also the first word of the system's phrases.
SYSTEMS = {"ask": "AI ขออนุญาต", "work": "งานของ AI", "ollama": "Ollama", "app": "ตัวโปรแกรม"}
PHRASES = {
    "ask_command": "เอไอขออนุญาตรันคำสั่ง",
    "ask_edit": "เอไอขออนุญาตแก้ไฟล์",
    "work_done": "เอไอทำงานเสร็จแล้ว",
    "work_error": "เอไอทำงานมีปัญหา",
    "ollama_ready": "โอลลามาพร้อมใช้งานแล้ว",
    "ollama_lost": "ติดต่อโอลลามาไม่ได้",
    "app_ready": "โปรแกรมช่วยเขียนโค้ดพร้อมใช้งาน",
    "app_admin": "เปิดโปรแกรมด้วยสิทธิ์ผู้ดูแลระบบแล้ว",
    "app_refused": "ไม่ได้รับสิทธิ์ผู้ดูแลระบบ",
}
REPEAT_GAP = 4.0  # seconds in which the same phrase is not said again
SPEAKERS = 0xFFFFFFFF  # WAVE_MAPPER: the default device of Windows
log = logging.getLogger("codex")


class _Format(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", ctypes.c_ushort), ("channels", ctypes.c_ushort), ("rate", ctypes.c_uint32),
                ("bytes_per_second", ctypes.c_uint32), ("block", ctypes.c_ushort), ("bits", ctypes.c_ushort),
                ("extra", ctypes.c_ushort)]


class _Header(ctypes.Structure):
    _fields_ = [("data", ctypes.c_char_p), ("length", ctypes.c_uint32), ("recorded", ctypes.c_uint32),
                ("user", ctypes.c_size_t), ("flags", ctypes.c_uint32), ("loops", ctypes.c_uint32),
                ("next", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]


class _Caps(ctypes.Structure):
    _fields_ = [("maker", ctypes.c_ushort), ("product", ctypes.c_ushort), ("version", ctypes.c_uint32),
                ("name", ctypes.c_wchar * 32), ("formats", ctypes.c_uint32), ("channels", ctypes.c_ushort),
                ("reserved", ctypes.c_ushort), ("support", ctypes.c_uint32)]


def find_cable():
    """Number of the CABLE Input device, or None."""
    if os.name != "nt":
        return None
    winmm = ctypes.WinDLL("winmm")
    caps = _Caps()
    for number in range(winmm.waveOutGetNumDevs()):
        if not winmm.waveOutGetDevCapsW(ctypes.c_size_t(number), ctypes.byref(caps), ctypes.sizeof(caps)) \
                and caps.name.startswith("CABLE Input"):
            return number
    return None


def play(path, device, stop):
    """Play a WAV file on one device and wait until it ends or ``stop`` is set."""
    with wave.open(str(path), "rb") as source:
        channels, width, rate = source.getparams()[:3]
        data = source.readframes(source.getnframes())
    winmm = ctypes.WinDLL("winmm")
    block = channels * width
    sound = _Format(1, channels, rate, rate * block, block, width * 8, 0)
    header = _Header(data=data, length=len(data))
    handle, size = ctypes.c_void_p(), ctypes.sizeof(header)

    def check(code):
        if code:
            raise OSError("Windows audio error %d" % code)

    check(winmm.waveOutOpen(ctypes.byref(handle), ctypes.c_uint32(device), ctypes.byref(sound), None, None, 0))
    try:
        check(winmm.waveOutPrepareHeader(handle, ctypes.byref(header), size))
        try:
            check(winmm.waveOutWrite(handle, ctypes.byref(header), size))
            end = time.monotonic() + len(data) / (rate * block) + 2  # a device that was unplugged never finishes
            while not header.flags & 1 and time.monotonic() < end and not stop.wait(0.03):
                pass
        finally:
            winmm.waveOutReset(handle)
            winmm.waveOutUnprepareHeader(handle, ctypes.byref(header), size)
    finally:
        winmm.waveOutClose(handle)


class Voice:
    """``enabled(system)`` and ``to_mic(system)`` are asked again right before speaking."""

    def __init__(self, enabled, to_mic, player=play, cable=find_cable, clock=time.monotonic):
        self._enabled, self._to_mic, self._play, self._cable, self._clock = enabled, to_mic, player, cable, clock
        self._queue, self._stop, self._last, self._thread = queue.Queue(), threading.Event(), {}, None

    def say(self, phrase):
        """Queue a phrase; False when its system is off or it was just said."""
        now = self._clock()
        if not self._enabled(phrase.split("_")[0]) or now - self._last.get(phrase, -REPEAT_GAP) < REPEAT_GAP:
            return False
        self._last[phrase] = now
        self._queue.put(phrase)
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="voice", daemon=True)
            self._thread.start()
        return True

    def _run(self):
        while True:
            phrase = self._queue.get()
            if phrase is None or self._stop.is_set():
                return
            system = phrase.split("_")[0]
            if not self._enabled(system):  # turned off while it waited
                continue
            devices = [SPEAKERS]
            if self._to_mic(system):
                cable = self._cable()
                if cable is not None:
                    devices.append(cable)
            players = [threading.Thread(target=self._one, args=(phrase, device), daemon=True) for device in devices]
            for player in players:
                player.start()
            for player in players:
                player.join()

    def _one(self, phrase, device):
        try:
            self._play(CLIPS / (phrase + ".wav"), device, self._stop)
        except Exception as error:  # no speakers, for example: never disturb the work
            log.info("System TTS could not play %s: %s", phrase, error)

    def close(self, finish=False):
        """``finish``: let what is being said end first, a few seconds at most."""
        self._queue.put(None)
        if finish and self._thread is not None:
            self._thread.join(4)
        self._stop.set()
        if self._thread is not None:
            self._thread.join(1)
