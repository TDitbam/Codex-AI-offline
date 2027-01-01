"""Makes the System TTS clips in codex_offline/voice. Run after changing PHRASES.

Needs the internet (Google TTS) and the gTTS and pygame-ce packages, both in the
.venv of TDitbam-Streamer-Suite. The app itself needs none of these.
"""
import io
import os
import sys
import wave
from pathlib import Path

os.environ["SDL_AUDIODRIVER"] = "dummy"  # only converts, never plays
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gtts import gTTS  # noqa: E402
from pygame import mixer  # noqa: E402

from codex_offline.core.voice import CLIPS, PHRASES  # noqa: E402

RATE = 24000
mixer.init(RATE, -16, 1, allowedchanges=0)
CLIPS.mkdir(exist_ok=True)
for old in CLIPS.glob("*.wav"):
    if old.stem not in PHRASES:
        old.unlink()
for key, text in PHRASES.items():
    mp3 = io.BytesIO()
    gTTS(text=text, lang="th", timeout=20).write_to_fp(mp3)
    mp3.seek(0)
    data = mixer.Sound(mp3).get_raw()
    with wave.open(str(CLIPS / (key + ".wav")), "wb") as clip:
        clip.setparams((1, 2, RATE, 0, "NONE", ""))
        clip.writeframes(data)
    print("%-14s %.1f s" % (key, len(data) / RATE / 2))
