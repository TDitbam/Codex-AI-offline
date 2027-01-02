import os
import tempfile
import threading
import time
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import hotkeys
from codex_offline.core.single import Single


class Keys(unittest.TestCase):
    def test_tidy(self):
        self.assertEqual(hotkeys.tidy(" alt + ctrl+1"), "Ctrl+Alt+1")
        for bad in ("", None, "Ctrl", "Ctrl+Nope", "1+Ctrl", {}):
            self.assertEqual(hotkeys.tidy(bad), "")

    def test_keys_that_would_disturb_are_refused(self):
        for keys in ("A", "Shift+A", "Ctrl+C", "Alt+F4"):
            self.assertTrue(hotkeys.problem(keys), keys)
        for keys in ("F8", "Ctrl+Alt+C", "Win+Shift+1"):
            self.assertEqual(hotkeys.problem(keys), "", keys)

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_registering(self):
        """A combination nobody uses; Windows refuses the second owner."""
        first, second = hotkeys.HotkeyListener(lambda name: None), hotkeys.HotkeyListener(lambda name: None)
        keys = {"x": "Ctrl+Alt+Shift+F23"}
        try:
            self.assertEqual(first.set(keys), set())
            self.assertEqual(second.set(keys), {"x"})
            first.set({})
            self.assertEqual(second.set(keys), set())
        finally:
            first.stop()
            second.stop()


@unittest.skipUnless(os.name == "nt", "Windows")
class OneCopy(unittest.TestCase):
    def test_second_start_wakes_the_first(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second, other, woken = Single(folder), Single(folder), Single(folder + "x"), threading.Event()
            try:
                self.assertEqual(first.take(), "first")
                first.listen(woken.set)
                self.assertEqual(other.take(), "first")
                self.assertEqual(second.take(), "running")
                self.assertTrue(woken.wait(3))
            finally:
                first.close()
                other.close()
            self.assertEqual(second.take(), "first")
            second.close()

    def test_waits_for_a_copy_that_is_closing(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Single(folder), Single(folder)
            first.take()
            threading.Timer(0.3, first.close).start()
            started = time.monotonic()
            self.assertEqual(second.take(wait=5), "first")
            self.assertLess(time.monotonic() - started, 3)
            second.close()


class Starting(unittest.TestCase):
    """main.py as a program of its own, as an AI that works on this app would start it."""

    def start(self, *arguments, home):
        return subprocess.run([sys.executable, "-X", "utf8", "main.py", *arguments], cwd=Path(__file__).resolve().parents[1], env={**os.environ, "CODEX_OFFLINE_HOME": home},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=40)       # a question on the screen would wait for ever

    def test_self_test_says_how_it_went(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
            done = self.start("--self-test", home=home)
            self.assertEqual((done.returncode, "self-test is ok" in done.stdout), (0, True), done.stdout + done.stderr)
            self.assertEqual(list(Path(home).iterdir()), [])        # the settings of the user are not touched

    @unittest.skipUnless(os.name == "nt", "a named event of Windows")
    def test_second_copy_says_that_it_is_no_error(self):
        from codex_offline.core.store import data_dir
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home, mock.patch.dict(os.environ, CODEX_OFFLINE_HOME=home):
            first = Single(data_dir())
            self.assertEqual(first.take(), "first")
            try:
                done = self.start(home=home)
            finally:
                first.close()
            self.assertEqual(done.returncode, 0)
            self.assertIn("This is not an error", done.stdout)


if __name__ == "__main__":
    unittest.main()
