import gzip
import json
import os
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from codex_offline.core import web
from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.workspace import ToolError

PAGE = """<html><head><title>ราคา  ทอง</title><script>var x = "<p>no</p>";</script></head><body>
<nav><a href="/menu">เมนูหลัก</a></nav><p>วันนี้ <b>ราคา</b> ขึ้น</p><ul><li>หนึ่ง</li><li>สอง</li></ul>
<a href="next?a=1#top">อ่านต่อหน้าถัดไป</a><a href="javascript:bad()">กดตรงนี้สิ</a></body></html>"""


def answers(url, body=None, headers=None, limit=0):
    """What the sources would say."""
    if "mwmbl" in url:
        data = [{"url": "https://www.example.com/cats", "title": [{"value": "All about "}, {"value": "cats"}], "extract": [{"value": "cats sleep"}]},
                {"url": "https://example.com/dogs", "title": [{"value": "Dogs"}], "extract": None}]
    elif "wikipedia" in url:
        data = {"query": {"pages": {"1": {"index": 1, "title": "Cat", "fullurl": "https://en.wikipedia.org/wiki/Cat", "extract": "The cat"}}}}
    elif "ollama" in url:
        assert headers["Authorization"] == "Bearer k" and json.loads(body)["query"]
        data = {"results": [{"title": "Cats", "url": "http://example.com/cats/", "content": "best"}]}
    elif "algolia" in url:
        raise ToolError("HTTP 500")
    else:
        data = {}
    return url, "application/json", json.dumps(data).encode("utf-8")


class Search(unittest.TestCase):
    def setUp(self):
        self.cancel = CancelToken()

    def test_merges_sources_and_allows_only_what_was_found(self):
        mine = web.Web(given="ดู https://mine.example/page. ด้วย")
        with mock.patch.object(web, "fetch", side_effect=answers) as fetch:
            text = mine.search({"query": "cats"}, self.cancel)
            self.assertIn("1. All about cats\nhttps://www.example.com/cats\ncats sleep", text)
            self.assertIn("en.wikipedia.org/wiki/Cat", text)
            self.assertIn("No answer from: Hacker News", text)
            self.assertIn("your memory is old", text[-300:])
            self.assertFalse(any("ollama.com" in call.args[0] for call in fetch.call_args_list))
            for url in ("https://evil.example/?secret=1", "https://example.com/dogs?data=x", "http://127.0.0.1/"):
                with self.assertRaisesRegex(ToolError, "Search first"):
                    mine.open({"url": url}, self.cancel)
            fetch.side_effect = lambda url: (url, "text/html; charset=utf-8", PAGE.encode("utf-8"))
            page = mine.open({"url": "https://mine.example/page"}, self.cancel)
            self.assertIn("ราคา ทอง\n", page)
            self.assertIn("https://mine.example/next?a=1", mine.found)
            mine.open({"url": "https://mine.example/next?a=1"}, self.cancel)

    def test_key_source_comes_first_without_doubles(self):
        with mock.patch.object(web, "fetch", side_effect=answers):
            text = web.Web("k").search({"query": "cats"}, self.cancel)
        self.assertTrue(text.startswith("1. Cats\nhttp://example.com/cats/"))
        self.assertEqual(text.count("example.com/cats"), 1)

    def test_secrets_do_not_leave(self):
        with mock.patch.object(web, "fetch", side_effect=answers) as fetch:
            with self.assertRaisesRegex(ToolError, "ค้นไม่เจอ"):        # the sources only know cats
                web.Web().search({"query": "fix sk-abcdefghijklmnop1234 me@example.com error"}, self.cancel)
        sent = " ".join(call.args[0] for call in fetch.call_args_list)
        self.assertNotIn("abcdefghijklmnop", sent)
        self.assertNotIn("me%40", sent)

    def test_news(self):
        feed = """<rss><channel><item><title>%s</title><link>%s</link><pubDate>Fri, 01 Jan 2027 10:00:00 GMT</pubDate><description>&lt;p&gt;text&lt;/p&gt;</description></item></channel></rss>"""

        def answer(url, body=None, headers=None, limit=0):
            if "mwmbl" in url or "wikipedia" in url:
                return url, "application/json", b"{}" if "wiki" in url else b"[]"
            if "thaipbs" in url:
                return url, "text/xml", (feed % ("ฝุ่น กรุงเทพ วิกฤต", "https://pbs.example/1")).encode("utf-8")
            if "matichon" in url:
                return url, "text/xml", (feed % ("ฟุตบอลคืนนี้", "https://m.example/2")).encode("utf-8")
            raise ToolError("down")
        with mock.patch.object(web, "fetch", side_effect=answer), mock.patch.dict(web._headlines, clear=True):
            text = web.Web().search({"query": "ฝุ่น กรุงเทพ", "news": "yes"}, self.cancel)
            self.assertIn("ข่าว Thai PBS 2027-01-01 10:00: text", text)
            self.assertNotIn("m.example", text)
            for general in ("ข่าววันนี้", "ข่าวสำคัญในประเทศไทยวันนี้ 2026-12-31", "ข่าวไทยวันนี้ สำคัญ 1 มกราคม 2570"):
                self.assertIn("m.example", web.Web().search({"query": general}, self.cancel), general)
        self.assertEqual(web.topic("latest news 2026-12-31 earthquake Japan"), {"earthquake", "japan"})

    def test_large_answers_and_what_does_not_fit(self):
        big = json.dumps({"results": [{"title": "python tests", "url": "https://a.example/%d" % n, "content": "x" * 900_000} for n in range(5)]}).encode()
        with mock.patch.object(web, "fetch", lambda url, body=None, headers=None, limit=web.MAX_BYTES: (url, "application/json", big[:limit])):
            self.assertEqual(len(web.ollama("x", "key")), 5)
        packed = gzip.compress(json.dumps({"items": [{"title": "a &amp; b", "link": "https://stackoverflow.com/questions/5/a", "tags": ["python"]}]}).encode())
        with mock.patch.object(web, "fetch", lambda url, body=None, headers=None, limit=0: (url, "application/json", packed)):
            self.assertEqual(web.stackoverflow("x")[0][:2], ("a & b - Stack Overflow", "https://stackoverflow.com/questions/5/a"))
        self.assertEqual(web.rank("run python tests", [(0.2, [("Mare and twister", "https://a.example/1", "nothing of it")]), (0.3, [("Python tests", "https://a.example/2", "run")])]),
                         [("Python tests", "https://a.example/2", "run")])

    def test_thai_is_searched_in_english_too(self):
        source = lambda query: [("Copy files", "https://en.example/", "copy files fast")] if query == "copy files" else []
        for given, wanted in (({"english": "copy files"}, True), ({}, False), ({"english": "ก๊อป"}, False), ({"query": "คัดลอก copy files"}, True)):
            with mock.patch.object(web, "mwmbl", source), mock.patch.object(web, "wikipedia", lambda query, language: [("คัดลอก ไฟล์", "https://th.example/", "คัดลอก ไฟล์")] if language == "th" else []), \
                    mock.patch.object(web, "hackernews", return_value=[]), mock.patch.object(web, "fetch", side_effect=ToolError("down")):
                said = web.Web().search({"query": "คัดลอก ไฟล์", **given}, self.cancel)
            self.assertIn("https://th.example/", said)
            self.assertIn("answer in Thai", said)
            self.assertEqual("https://en.example/" in said, wanted)

    def test_the_text_of_the_best_pages_comes_along(self):
        long = "start\n" + "nothing here\n" * 3000 + "the whale eats krill\n" + "nothing here\n" * 3000
        pages = {"https://a.example/1": "<title>One</title><p>%s</p>" % ("whale text " * 40), "https://a.example/2": long.replace("\n", "<br>")}
        fetch = lambda url, *more: (url, "text/html; charset=utf-8", pages[url].encode()) if url in pages else (_ for _ in ()).throw(ToolError("down"))
        hits = [("Whale %d" % n, "https://a.example/%d" % n, "whale") for n in range(1, 5)]
        with mock.patch.object(web, "mwmbl", return_value=hits), mock.patch.object(web, "wikipedia", return_value=[]), mock.patch.object(web, "hackernews", return_value=[]), \
                mock.patch.object(web, "fetch", side_effect=fetch), mock.patch.dict(web._pages, clear=True):
            said = web.Web(max_chars=2000).search({"query": "whale krill"}, self.cancel)
        self.assertIn("=== Page 1: One\nhttps://a.example/1\nwhale text", said)
        self.assertIn("the whale eats krill", said)      # from the middle of a long page
        self.assertIn("Not the whole page", said)
        self.assertIn("4. Whale 4", said)
        self.assertLess(len(said), 8000)

    def test_long_questions_are_asked_again_shorter(self):
        self.assertEqual(web.shorter("PySide6 QApplication clipboard setText QClipboard"), ["setText QClipboard", "PySide6 clipboard"])
        self.assertEqual(web.shorter("PySide6 set text clipboard copy"), ["PySide6 clipboard"])
        self.assertEqual(web.shorter("robocopy mirror folder example"), ["robocopy folder"])
        self.assertEqual(web.shorter("PySide6 clipboard"), [])
        asked = []
        self.assertEqual(web.patiently(lambda words: (asked.append(words), [words] * (3 if len(words.split()) < 3 else 0))[1], "PySide6 set text clipboard copy"), ["PySide6 clipboard"] * 3)
        self.assertEqual(asked, ["PySide6 set text clipboard copy", "PySide6 clipboard"])
        hits = [(0.3, [("Text tools", "https://a.example/1", "copy text"), ("QClipboard Class", "https://a.example/2", "setText")])]
        self.assertEqual(web.rank("PySide6 copy text QClipboard setText", hits)[0][1], "https://a.example/2")      # names say more than common words

    def test_versions_are_one_word(self):
        found = web.rank("python 3.14", [(0, [("Python 3.10", "https://a.example", ""), ("Python 3.14", "https://b.example", "")])])
        self.assertEqual(found[0][0], "Python 3.14")

    def test_short_words_match_whole_words(self):
        self.assertTrue(web._has("ai", "new ai rules") and web._has("cat", "two cats") and web._has("ฝุ่น", "ค่าฝุ่นวันนี้"))
        self.assertFalse(web._has("ai", "he said it rained"))

    def test_offline_and_stop(self):
        with mock.patch.object(web, "fetch", side_effect=ToolError("no net")), self.assertRaisesRegex(ToolError, "ต่อเน็ต"):
            web.Web().search({"query": "x y"}, self.cancel)
        hold = threading.Event()
        self.addCleanup(hold.set)
        threading.Timer(0.2, self.cancel.set).start()
        with mock.patch.object(web, "fetch", side_effect=lambda *_: hold.wait(10)), self.assertRaises(Cancelled):
            web.Web().search({"query": "x y"}, self.cancel)


class Pages(unittest.TestCase):
    def test_readable(self):
        title, text, links = web.readable("https://a.example/x/", "text/html", PAGE.encode("utf-8"))
        self.assertEqual((title, text.split("\n")[:4]), ("ราคา ทอง", ["วันนี้ ราคา ขึ้น", "- หนึ่ง", "- สอง", "อ่านต่อหน้าถัดไปกดตรงนี้สิ"]))
        self.assertEqual(links, [("อ่านต่อหน้าถัดไป", "https://a.example/x/next?a=1")])
        old = '<meta charset="tis-620"><p>ไทยเก่า'.encode("cp874")
        self.assertEqual(web.readable("https://a.example", "text/html", old)[1], "ไทยเก่า")
        with self.assertRaises(ToolError):
            web.readable("https://a.example", "application/pdf", b"%PDF")

    def test_long_page_in_parts(self):
        mine = web.Web(given="https://a.example/t", max_chars=10)
        with mock.patch.object(web, "fetch", return_value=("https://a.example/t", "text/plain", b"0123456789abcde")):
            self.assertTrue(mine.open({"url": "https://a.example/t", "part": 2}, CancelToken()).endswith("(part 2 of 2)\n\nabcde"))


class Fetch(unittest.TestCase):
    def test_home_network_is_refused(self):
        for address in ("127.0.0.1", "192.168.1.1", "10.0.0.5", "169.254.169.254", "::1", "100.64.0.1"):
            with mock.patch.object(socket, "getaddrinfo", return_value=[(0, 0, 0, "", ("8.8.8.8", 80)), (0, 0, 0, "", (address, 80))]), self.assertRaisesRegex(ToolError, "public"):
                web.public_address("name.example", 80)
        for url in ("file:///c:/x", "ftp://a.example", "http://a.example:8080/", "http://user:pw@a.example/", "http://a.example:bad/"):
            with self.assertRaisesRegex(ToolError, "cannot be opened"):
                web.fetch(url)

    def test_redirects_are_checked_again(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                seen.append((self.headers["Host"], self.path))
                there = {"/a": "/b%20c", "/home": "http://router.example/"}.get(self.path)
                self.send_response(302 if there else 200)
                if there:
                    self.send_header("Location", there)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                if not there:
                    self.wfile.write(b"hello")
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        real = socket.create_connection

        def check(host, port):
            if host == "router.example":
                raise ToolError("not public")
            return "203.0.113.1"
        with mock.patch.object(web, "public_address", check), mock.patch.object(socket, "create_connection", lambda address, timeout: real(("127.0.0.1", server.server_port), timeout)):
            self.assertEqual(web.fetch("http://site.example/a")[0::2], ("http://site.example/b%20c", b"hello"))
            with self.assertRaisesRegex(ToolError, "not public"):
                web.fetch("http://site.example/home")
        self.assertEqual(seen, [("site.example", "/a"), ("site.example", "/b%20c"), ("site.example", "/home")])


@unittest.skipUnless(os.name == "nt", "Windows")
class Key(unittest.TestCase):
    def test_key_is_encrypted(self):
        saved = web.lock_key("my-key")
        self.assertNotIn("my-key", saved)
        self.assertEqual(web.unlock_key(saved), "my-key")
        for bad in ("", "AAAA", "not base64!"):
            self.assertEqual(web.unlock_key(bad), "")


if __name__ == "__main__":
    unittest.main()
