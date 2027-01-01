"""Remote control from a phone on the same home network, as a small web page.

Whoever gets in can let the AI run commands on this PC, so: off until the user
turns it on, only private network addresses, and only phones paired with a code
that works while its panel is open on the PC. The traffic is plain HTTP.
"""
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PORT = 8765
WEB = Path(__file__).resolve().parents[1] / "web"
PAGES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/app.css": ("app.css", "text/css")}
MAX_BODY = 64 * 1024
MAX_WRONG = 5       # wrong codes before a new code and a pause
PAUSE = 60
MAX_PHONES = 10
log = logging.getLogger("codex")


def home_address(text):
    """Is this an address of a private network or of this PC?"""
    try:
        address = ipaddress.ip_address(text.split("%")[0])
    except ValueError:
        return False
    return address.is_loopback or address.is_link_local or any(
        address in network for network in _HOME if network.version == address.version)


_HOME = [ipaddress.ip_network(text) for text in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def own_addresses():
    """IPv4 addresses a phone could use; the one of the default network first."""
    found = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # only picks a route; UDP connect sends nothing
            found.append(probe.getsockname()[0])
        except OSError:
            pass
    try:
        found += [item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    return [address for address in dict.fromkeys(found)
            if home_address(address) and not address.startswith(("127.", "169.254."))]


def digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Pairing:
    """The code on the PC's screen, and the phones that used it. Only hashes are kept."""

    def __init__(self, phones, changed, clock=time.monotonic):
        self.phones, self._changed, self._clock = list(phones), changed, clock
        self._lock, self._wrong, self._until = threading.Lock(), 0, 0.0
        self.code, self.open = self._new_code(), False

    @staticmethod
    def _new_code():
        return "%06d" % secrets.randbelow(10 ** 6)

    def pair(self, code):
        """A new token, or None."""
        with self._lock:
            if not self.open or self._clock() < self._until:
                return None
            good = hmac.compare_digest(str(code).encode("utf-8"), self.code.encode("utf-8"))
            self._wrong = 0 if good else self._wrong + 1
            token = None
            if good:
                token = secrets.token_urlsafe(32)
                self.phones = (self.phones + [digest(token)])[-MAX_PHONES:]
            elif self._wrong >= MAX_WRONG:
                self._wrong, self._until = 0, self._clock() + PAUSE
            else:
                return None
            self.code = self._new_code()  # each code works once
        self._changed()
        return token

    def known(self, token):
        mine = digest(token or "")
        return any([hmac.compare_digest(mine, phone) for phone in self.phones])

    def forget(self):
        with self._lock:
            self.phones = []
        self._changed()


class RemoteServer:
    """``state()`` and ``act(data)`` return JSON values, ``picture(name)`` a PNG or None; they are called on server threads."""

    def __init__(self, pairing, state, act, picture=lambda name: None, port=PORT, host="0.0.0.0"):
        server = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 20
            server_version, sys_version = "Codex", ""

            def log_message(self, *args):
                pass

            def _allowed(self):
                # The Host check stops web sites that point their own name at this PC.
                host = urlsplit("//" + (self.headers.get("Host") or "")).hostname or ""
                return home_address(self.client_address[0]) and (home_address(host) or host == "localhost")

            def _reply(self, status, body, kind="application/json"):
                body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                for name, value in (("Content-Type", kind if kind.startswith("image/") else kind + "; charset=utf-8"), ("Content-Length", str(len(body))),
                                    ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                                    ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
                                    ("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'")):
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def _serve(self, work):
                try:
                    if not self._allowed():
                        return self._reply(403, {"error": "forbidden"})
                    work()
                except (OSError, TimeoutError):  # the phone went away, or the app is closing
                    self.close_connection = True
                except Exception:
                    log.exception("Remote request failed")
                    self._reply(500, {"error": "failed"})

            def _known(self):
                if pairing.known(self.headers.get("X-Token")):
                    return True
                self._reply(401, {"error": "not paired"})
                return False

            def do_GET(self):
                self._serve(self._get)

            def do_POST(self):
                self._serve(self._post)

            def _get(self):
                url = urlsplit(self.path)
                if url.path in PAGES:
                    name, kind = PAGES[url.path]
                    return self._reply(200, (WEB / name).read_bytes(), kind)
                if url.path == "/api/picture":
                    if self._known():
                        data = picture((parse_qs(url.query).get("name") or [""])[0])
                        self._reply(200, data, "image/png") if data else self._reply(404, {"error": "not found"})
                    return
                if url.path != "/api/state":
                    return self._reply(404, {"error": "not found"})
                if self._known():
                    body = json.dumps(state(), ensure_ascii=False)
                    revision = digest(body)[:16]
                    same = parse_qs(url.query).get("rev") == [revision]
                    self._reply(200, {"rev": revision} if same else {"rev": revision, "state": json.loads(body)})

            def _post(self):
                # A JSON type and our own header: a page of another site cannot send these.
                length = self.headers.get("Content-Length") or ""
                if not length.isdigit() or int(length) > MAX_BODY or self.headers.get_content_type() != "application/json":
                    self.close_connection = True
                    return self._reply(400, {"error": "bad request"})
                try:
                    data = json.loads(self.rfile.read(int(length)))
                except ValueError:
                    data = None
                if not isinstance(data, dict):
                    return self._reply(400, {"error": "bad request"})
                if self.path == "/api/pair":
                    token = pairing.pair(data.get("code"))
                    return self._reply(200, {"token": token}) if token else self._reply(403, {"error": "wrong code"})
                if self.path != "/api/do":
                    return self._reply(404, {"error": "not found"})
                if self._known():
                    self._reply(200, {"ok": bool(act(data))})

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = False  # on Windows it would let two programs share the port

            def handle_error(self, request, client_address):
                log.info("Remote connection ended early")

        self._server = Server((host, port), Handler)
        self.port = self._server.server_port
        threading.Thread(target=server._server.serve_forever, kwargs={"poll_interval": 0.2}, name="remote", daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()
