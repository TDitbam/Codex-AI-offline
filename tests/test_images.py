import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from codex_offline.core import images
from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.workspace import ToolError

class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder, self.cancel = Path(folder.name), CancelToken()


class Download(Base):
    def test_everything_that_is_missing(self):
        def fetch(entry, place, progress, cancel):
            place.mkdir(parents=True, exist_ok=True)
            if entry is images.ENGINE:
                with zipfile.ZipFile(place / entry[0], "w") as archive:
                    for name in ("sd-cli.exe", "bin/a.dll", "../evil.txt", "sd-server.exe"):
                        archive.writestr(name, b"x")
            else:
                with open(place / entry[0], "wb") as file:
                    file.truncate(entry[2])
            progress(entry[2])
        small = tuple(entry[:2] + (100 + number, "") for number, entry in enumerate(images.MODELS))
        percent = []
        with mock.patch.object(images, "MODELS", small), mock.patch.object(images, "program_folder", return_value=self.folder), \
                mock.patch.object(images, "fetch", fetch), mock.patch.object(images.sys, "frozen", True, create=True):
            self.assertFalse(images.ready())
            self.assertEqual(images.need(), images.ENGINE[2] + 303)
            images.download(percent.append, self.cancel)
            self.assertTrue(images.ready())
            self.assertEqual((percent[-1], images.need()), (100, 0))
            self.assertEqual(sorted(path.name for path in images.engine_folder().iterdir()), ["a.dll", "evil.txt", "sd-cli.exe"])       # flat, inside


class Draw(Base):
    def setUp(self):
        super().setUp()
        for name, _url, size, _digest in images.MODELS:
            with open(self.folder / name, "wb") as file:
                file.truncate(0)
        sizes = mock_sizes(self.folder)
        self.addCleanup(setattr, images, "MODELS", images.MODELS)
        images.MODELS = sizes

    def program(self, *lines):
        path = self.folder / "sd.bat"
        path.write_text("@echo off\r\n" + "\r\n".join(lines) + "\r\n", encoding="ascii")
        return path

    def test_progress_and_file(self):
        target, steps = self.folder / "out.png", []
        program = self.program("echo   ^|==^>   ^| 3/8 - 1.00s/it", "echo   ^|=====^| 8/8 - 1.00s/it", "echo x> \"%s\"" % target)
        images.draw("a cat", "odd shape", target, self.cancel, steps.append, program, self.folder)
        self.assertEqual((steps, target.is_file()), ([3, 8], True))

    def test_failure_shows_the_reason(self):
        with self.assertRaisesRegex(ToolError, "out of memory"):
            images.draw("x", "wide", self.folder / "o.png", self.cancel, program=self.program("echo out of memory", "exit 1"), folder=self.folder)

    def test_stop(self):
        threading.Timer(0.5, self.cancel.set).start()
        with self.assertRaises(Cancelled):
            images.draw("x", "tall", self.folder / "o.png", self.cancel, program=self.program("echo go", ":again", "goto again"), folder=self.folder)


def mock_sizes(folder):
    return tuple((name, url, (folder / name).stat().st_size, digest) for name, url, _size, digest in images.MODELS)


if __name__ == "__main__":
    unittest.main()
