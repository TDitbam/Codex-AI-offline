"""Reads the AI's answers aloud with the voices of Windows. Nothing here uses the internet."""
import base64
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

from .process import NO_WINDOW, popen
from .voice import SPEAKERS, play

log = logging.getLogger("codex")
PIECE = 300         # characters made at once: the first sentence starts early
MAX_PIECES = 40
THAI = re.compile(r"[\u0e00-\u0e7f]")
# The modern voices (Thai is one of them) exist only in WinRT. Gets one piece per line, answers with one file per line.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$maker = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$voices = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices
$number = 0
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $item = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line)) | ConvertFrom-Json
    $voice = $voices | Where-Object { $_.Language -like ($item.lang + '*') } | Select-Object -First 1
    if ($voice) { $maker.Voice = $voice }
    $task = $asTask.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null, @($maker.SynthesizeTextToStreamAsync($item.text)))
    $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($task.GetAwaiter().GetResult())
    $path = Join-Path $env:CODEX_SPEECH ("{0}.wav" -f $number++)
    $file = [IO.File]::Create($path)
    $stream.CopyTo($file); $file.Close(); $stream.Dispose()
    [Console]::Out.WriteLine($path); [Console]::Out.Flush()
}
"""


def has_thai():
    """Is a Thai voice installed in Windows?"""
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Speech_OneCore\Voices\Tokens") as key:
            return any("_thTH_" in winreg.EnumKey(key, number) for number in range(winreg.QueryInfoKey(key)[0]))
    except OSError:
        return False


def pieces(text):
    """[{lang, text}] to speak: no code, links or Markdown signs."""
    text = re.sub(r"(?ms)^\s*(```|~~~).*?(?:^\s*\1\s*$|\Z)", "\nมีโค้ดบนหน้าจอ\n" if THAI.search(text) else "\nThere is code on the screen.\n", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[*_`#>|~]+", " ", text)
    result = []
    for line in text.split("\n"):
        line = " ".join(line.split())
        while line:
            part = line
            if len(part) > PIECE:
                cut = part.rfind(" ", PIECE // 3, PIECE)    # Thai has spaces between phrases
                part = part[:cut if cut > 0 else PIECE]
            line = line[len(part):].strip()
            if re.search(r"\w", part):
                result.append({"lang": "th" if THAI.search(part) else "en", "text": part})
    return result[:MAX_PIECES]


class Reader:
    def __init__(self, player=play):
        self._play, self._lock, self._stop, self._process = player, threading.Lock(), None, None

    def say(self, text):
        """Stop what is being read and read ``text``."""
        self.stop()
        parts = pieces(text)
        if parts:
            stop = self._stop = threading.Event()
            threading.Thread(target=self._run, args=(parts, stop), name="reader", daemon=True).start()

    def stop(self):
        with self._lock:
            if self._stop is not None:
                self._stop.set()
            if self._process is not None and self._process.poll() is None:
                self._process.kill()
            self._process = None

    def _run(self, parts, stop):
        try:
            with tempfile.TemporaryDirectory(prefix="codex-speech-", ignore_cleanup_errors=True) as folder:
                with self._lock:
                    if stop.is_set():
                        return
                    process = self._process = popen(
                        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand",
                         base64.b64encode(SCRIPT.encode("utf-16-le")).decode("ascii")], {"CODEX_SPEECH": folder},
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **NO_WINDOW)
                lines = "".join(base64.b64encode(json.dumps(part).encode("utf-8")).decode("ascii") + "\n" for part in parts)
                # A thread: both pipes could fill up.
                threading.Thread(target=self._feed, args=(process, lines), daemon=True).start()
                for number in range(len(parts)):
                    if not process.stdout.readline() or stop.is_set():
                        break
                    self._play(Path(folder) / ("%d.wav" % number), SPEAKERS, stop)
                process.stdout.close()
                process.wait(10)
        except Exception as error:      # no speakers, for example: never disturb the work
            log.info("The answer could not be read aloud: %s", error)

    @staticmethod
    def _feed(process, lines):
        try:
            process.stdin.write(lines.encode("ascii"))
            process.stdin.close()
        except OSError:
            pass
