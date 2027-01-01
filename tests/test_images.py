import hashlib
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from codex_offline.core import images, speech
from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.workspace import ToolError

DATA = bytes(range(256)) * 9000


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder, self.cancel = Path(folder.name), CancelToken()


class Download(Base):
    def setUp(self):
        super().setUp()
        self.ranges = ranges = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                asked = self.headers.get("Range")
                ranges.append(asked)
                start = int(asked[6:-1]) if asked else 0
                self.send_response(206 if asked else 200)
                self.send_header("Content-Length", str(len(DATA) - start))
                self.end_headers()
                self.wfile.write(DATA[start:])
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.entry = ("m.gguf", "http://127.0.0.1:%d/m" % server.server_port, len(DATA), hashlib.sha256(DATA).hexdigest())

    def test_goes_on_after_a_stop(self):
        (self.folder / "m.gguf.part").write_bytes(DATA[:1000])
        counted = []
        images.fetch(self.entry, self.folder, counted.append, self.cancel)
        self.assertEqual((self.folder / "m.gguf").read_bytes(), DATA)
        self.assertEqual((self.ranges, sum(counted)), (["bytes=1000-"], len(DATA)))

    def test_wrong_content_is_thrown_away(self):
        (self.folder / "m.gguf.part").write_bytes(b"x" * 1000)
        with self.assertRaisesRegex(ToolError, "ไม่ตรง"):
            images.fetch(self.entry, self.folder, lambda count: None, self.cancel)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_stop(self):
        self.cancel.set()
        with self.assertRaises(Cancelled):
            images.fetch(self.entry, self.folder, lambda count: None, self.cancel)
        self.assertFalse((self.folder / "m.gguf").exists())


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


class Speech(unittest.TestCase):
    def test_pieces(self):
        text = "# หัวข้อ\n**สวัสดี** ดู [เว็บ](https://a.b) https://c.d/e\n```py\nx = 1\n```\n---\nHello"
        self.assertEqual(speech.pieces(text), [{"lang": "th", "text": "หัวข้อ"}, {"lang": "th", "text": "สวัสดี ดู เว็บ"},
                                               {"lang": "th", "text": "มีโค้ดบนหน้าจอ"}, {"lang": "en", "text": "Hello"}])
        long = speech.pieces("คำ " * 400)
        self.assertTrue(all(len(part["text"]) <= speech.PIECE for part in long))
        self.assertEqual("".join(part["text"] for part in long).count("คำ"), 400)

    @unittest.skipUnless(__import__("os").name == "nt", "Windows voices")
    def test_real_windows_voice(self):
        played, done = [], threading.Event()

        def player(path, _device, _stop):
            played.append(path.read_bytes()[:4])
            if len(played) == 2:
                done.set()
        speech.Reader(player).say("Hello.\nGood bye.")
        self.assertTrue(done.wait(20))
        self.assertEqual(played, [b"RIFF", b"RIFF"])


if __name__ == "__main__":
    unittest.main()
