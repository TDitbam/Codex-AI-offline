"""A tiny Ollama stand-in: answers /api/chat with prepared replies."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def call(name, **arguments):
    return {"function": {"name": name, "arguments": arguments}}


class FakeOllama:
    def __init__(self):
        self.replies = []       # each: dict(text=, calls=, error=, hang=, cut=)
        self.requests = []
        self.released = threading.Event()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self._send(200, {"models": [
                    {"name": "coder:1b", "capabilities": ["completion", "tools", "vision"]},
                    {"name": "plain:1b", "capabilities": ["completion"]},
                    {"name": "embed:1b", "capabilities": ["embedding"]},
                    {"name": "big-cloud", "capabilities": ["completion", "tools"]},
                    {"name": "remote:1b", "remote_host": "https://ollama.com", "capabilities": ["completion"]}]})

            def _send(self, status, value):
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(value).encode())

            def do_POST(self):
                fake.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                if self.path == "/api/generate" and fake.requests[-1].get("keep_alive") == 0:
                    return self._send(200, {"done": True, "done_reason": "unload"})
                if self.path == "/api/embed":       # likeness = the same letters
                    return self._send(200, {"embeddings": [[text.count(letter) + 0.01 for letter in "abcdefghijklmnopqrstuvwxyz"]
                                                           for text in fake.requests[-1]["input"]]})
                reply = fake.replies.pop(0)
                if reply.get("error"):
                    return self._send(400, {"error": reply["error"]})
                self.send_response(200)
                self.end_headers()
                for piece in reply.get("text", "").split("|"):
                    self._line({"message": {"content": piece}})
                if reply.get("hang"):
                    fake.released.wait(20)
                    return
                if reply.get("calls"):
                    self._line({"message": {"content": "", "tool_calls": reply["calls"]}})
                if not reply.get("cut"):
                    self._line({"message": {"content": ""}, "done": True, "done_reason": "stop",
                                "prompt_eval_count": 10, "eval_count": 5, "eval_duration": 10 ** 9})

            def _line(self, value):
                self.wfile.write(json.dumps(value).encode() + b"\n")
                self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        self.released.set()
        self.server.shutdown()
        self.server.server_close()
