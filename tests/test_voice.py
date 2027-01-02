"""No sound is played: the player is replaced."""
import unittest
import wave

from codex_offline.core.voice import CLIPS, PHRASES, SPEAKERS, SYSTEMS, Voice


class Speaking(unittest.TestCase):
    def setUp(self):
        self.on, self.mic, self.played, self.now = {"ollama", "work"}, set(), [], 100.0

    def voice(self, cable=7, error=None):
        def player(path, device, _stop):
            self.played.append((path.stem, device))
            if error:
                raise error
        return Voice(self.on.__contains__, self.mic.__contains__, player, lambda: cable, lambda: self.now)

    def test_off_and_repeats(self):
        voice = self.voice()
        self.assertFalse(voice.say("app_ready"))
        self.assertTrue(voice.say("work_done"))
        self.assertFalse(voice.say("work_done"))
        self.now += 5
        self.assertTrue(voice.say("work_done"))
        voice.close(finish=True)
        self.assertEqual(self.played, [("work_done", SPEAKERS)] * 2)

    def test_microphone(self):
        self.mic.add("ollama")
        voice = self.voice()
        voice.say("ollama_lost")
        voice.say("work_done")
        voice.close(finish=True)
        self.assertEqual(sorted(self.played), [("ollama_lost", 7), ("ollama_lost", SPEAKERS), ("work_done", SPEAKERS)])

    def test_no_cable_and_no_speakers(self):
        self.mic.add("ollama")
        voice = self.voice(cable=None, error=OSError("no device"))
        voice.say("ollama_lost")
        voice.say("work_done")
        voice.close(finish=True)
        self.assertEqual(self.played, [("ollama_lost", SPEAKERS), ("work_done", SPEAKERS)])


class Clips(unittest.TestCase):
    def test_every_phrase_has_a_clip(self):
        self.assertEqual({path.stem for path in CLIPS.glob("*.wav")}, set(PHRASES))
        self.assertEqual({key.split("_")[0] for key in PHRASES}, set(SYSTEMS))
        for key in PHRASES:
            with wave.open(str(CLIPS / (key + ".wav"))) as clip:
                seconds = clip.getnframes() / clip.getframerate()
                self.assertTrue(any(clip.readframes(clip.getnframes())), key)
            self.assertTrue(0.5 < seconds < 8, key)


if __name__ == "__main__":
    unittest.main()
