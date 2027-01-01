import http.client
import json
import unittest

from codex_offline.core.remote import MAX_WRONG, PAUSE, Pairing, RemoteServer, digest, home_address


class Addresses(unittest.TestCase):
    def test_only_home(self):
        for text in ("192.168.1.5", "10.0.0.2", "172.20.1.1", "127.0.0.1", "::1"):
            self.assertTrue(home_address(text), text)
        for text in ("8.8.8.8", "26.1.2.3", "172.32.0.1", "evil.com", "", "192.168.1.5.evil.com"):
            self.assertFalse(home_address(text), text)


class Codes(unittest.TestCase):
    def setUp(self):
        self.now, self.changes = 0.0, 0
        self.pairing = Pairing([], self.changed, lambda: self.now)

    def changed(self):
        self.changes += 1

    def test_only_while_open_and_once(self):
        code = self.pairing.code
        self.assertIsNone(self.pairing.pair(code))
        self.pairing.open = True
        token = self.pairing.pair(code)
        self.assertTrue(self.pairing.known(token))
        self.assertEqual(self.pairing.phones, [digest(token)])
        self.pairing.code = "new"
        self.assertIsNone(self.pairing.pair(code))
        self.pairing.forget()
        self.assertFalse(self.pairing.known(token))
        self.assertFalse(self.pairing.known(None))

    def test_guessing_is_slow(self):
        self.pairing.open = True
        for _ in range(MAX_WRONG):
            self.assertIsNone(self.pairing.pair("x"))
        self.assertEqual(self.changes, 1)       # the PC shows a new code
        self.assertIsNone(self.pairing.pair(self.pairing.code))
        self.now += PAUSE + 1
        self.assertTrue(self.pairing.pair(self.pairing.code))


class Server(unittest.TestCase):
    def setUp(self):
        self.pairing, self.done = Pairing([], lambda: None), []
        self.server = RemoteServer(self.pairing, lambda: {"busy": False}, lambda data: self.done.append(data) or True,
                                   lambda name: b"png" if name == "a.png" else None, 0, "127.0.0.1")
        self.addCleanup(self.server.close)
        self.pairing.open = True
        self.token = self.pairing.pair(self.pairing.code)

    def ask(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=5)
        self.addCleanup(connection.close)
        headers = {name.replace("_", "-"): value for name, value in headers.items()}
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        connection.request(method, path, body if body is None or isinstance(body, str) else json.dumps(body), headers)
        reply = connection.getresponse()
        return reply.status, reply.read().decode("utf-8"), reply

    def test_page(self):
        status, body, reply = self.ask("GET", "/")
        self.assertEqual((status, "app.js" in body), (200, True))
        self.assertIn("default-src 'self'", reply.headers["Content-Security-Policy"])
        for path in ("/" + ".." + "/core/remote.py", "/%2e%2e/core/remote.py", "/index.html"):
            self.assertEqual(self.ask("GET", path)[0], 404)

    def test_picture(self):
        self.assertEqual(self.ask("GET", "/api/picture?name=a.png")[0], 401)
        self.assertEqual(self.ask("GET", "/api/picture?name=a.png", X_Token=self.token)[:2], (200, "png"))
        self.assertEqual(self.ask("GET", "/api/picture?name=..%2Fb", X_Token=self.token)[0], 404)

    def test_needs_a_token(self):
        self.assertEqual(self.ask("GET", "/api/state")[0], 401)
        self.assertEqual(self.ask("POST", "/api/do", {"do": "send"}, X_Token="wrong")[0], 401)
        self.assertEqual(self.done, [])
        self.assertEqual(self.ask("POST", "/api/do", {"do": "send"}, X_Token=self.token)[0], 200)
        self.assertEqual(self.done, [{"do": "send"}])

    def test_other_web_sites_are_refused(self):
        self.assertEqual(self.ask("GET", "/api/state", X_Token=self.token, Host="evil.com")[0], 403)
        self.assertEqual(self.ask("POST", "/api/do", "{}", X_Token=self.token, Content_Type="text/plain")[0], 400)
        self.assertEqual(self.ask("POST", "/api/do", "[]", X_Token=self.token)[0], 400)
        self.assertEqual(self.done, [])

    def test_unchanged_state_is_not_sent_again(self):
        first = json.loads(self.ask("GET", "/api/state", X_Token=self.token)[1])
        self.assertEqual(first["state"], {"busy": False})
        self.assertNotIn("state", json.loads(self.ask("GET", "/api/state?rev=" + first["rev"], X_Token=self.token)[1]))


if __name__ == "__main__":
    unittest.main()
