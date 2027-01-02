import hashlib
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from codex_offline.core import download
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
        download.fetch(self.entry, self.folder, counted.append, self.cancel)
        self.assertEqual((self.folder / "m.gguf").read_bytes(), DATA)
        self.assertEqual((self.ranges, sum(counted)), (["bytes=1000-"], len(DATA)))

    def test_wrong_content_is_thrown_away(self):
        (self.folder / "m.gguf.part").write_bytes(b"x" * 1000)
        with self.assertRaisesRegex(ToolError, "ไม่ตรง"):
            download.fetch(self.entry, self.folder, lambda count: None, self.cancel)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_stop(self):
        self.cancel.set()
        with self.assertRaises(Cancelled):
            download.fetch(self.entry, self.folder, lambda count: None, self.cancel)
        self.assertFalse((self.folder / "m.gguf").exists())


if __name__ == "__main__":
    unittest.main()
