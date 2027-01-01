import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import library, web
from codex_offline.core.ollama import CancelToken, Cancelled
from codex_offline.core.workspace import ToolError

SITE = "https://docs.example/guide/"


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = library.Library(Path(folder.name) / "data" / "library.db", 20)
        self.cancel = CancelToken()

    def titles(self, query):
        return [item[0] for item in self.library.find(query)]


class Thai(unittest.TestCase):
    def test_sentence_without_spaces(self):
        pages = [("สูตรทำอาหาร", "https://b.example", "แกงเขียวหวาน"), ("การติดตั้งเครื่องพิมพ์ใน Windows", "https://a.example", "ขั้นตอน")]
        self.assertEqual(web.rank("วิธีติดตั้งเครื่องพิมพ์", [(0, pages)])[0][1], "https://a.example")
        self.assertGreater(web.likeness("วิธีติดตั้งเครื่องพิมพ์", pages[1][0]), 0.6)
        self.assertEqual(web.likeness("วิธีติดตั้งเครื่องพิมพ์", pages[0][0]), 0)
        self.assertEqual((web.likeness("ai", "he said"), web.likeness("cat", "two cats")), (0, 1))


class Saved(Base):
    def test_finds_thai_english_and_short_words(self):
        self.library.add("https://a.example/1#top", "การติดตั้งเครื่องพิมพ์", "ขั้นตอน เสียบสายแล้วเปิดเครื่อง")
        self.library.add("https://a.example/2", "Python sqlite", "Full text search with Go and C. It's \"quoted\" OR not")
        self.library.add("https://a.example/3", "สูตรอาหาร", "แกงเขียวหวานใส่ไข่ ปี 2569")
        self.assertEqual(self.titles("วิธีติดตั้งเครื่องพิมพ์"), ["การติดตั้งเครื่องพิมพ์"])
        self.assertEqual(self.titles("full TEXT search"), ["Python sqlite"])
        self.assertEqual(self.titles("ไข่"), ["สูตรอาหาร"])
        self.assertEqual(self.titles("ปี"), ["สูตรอาหาร"])
        self.assertEqual(self.titles("go"), ["Python sqlite"])
        self.assertEqual(self.titles('" OR title:* quoted'), ["Python sqlite"])
        self.assertEqual(self.titles("football results"), [])
        with self.assertRaises(ToolError):
            self.library.find("?!")
        self.assertEqual(self.library.find("ติดตั้ง")[0][1], "https://a.example/1")

    def test_replaces_keeps_collection_and_forgets(self):
        self.library.add(SITE, "Old", "old words", SITE)
        self.library.add(SITE, "New", "new words")          # the AI opened it again
        self.library.add("https://x.example", "X", "other words")
        self.assertEqual(self.library.sites(), [("", 1), (SITE, 1)])
        self.assertEqual((self.titles("old"), self.titles("new")), ([], ["New"]))
        self.library.forget(SITE)
        self.assertEqual((self.titles("new"), self.titles("other")), ([], ["X"]))
        self.library.forget()
        self.assertEqual(self.library.sites(), [])

    def test_opened_pages_have_a_limit_and_collections_do_not(self):
        with mock.patch.object(library, "MAX_READ", 2):
            for n in range(4):
                self.library.add("https://a.example/%d" % n, "T%d" % n, "text")
                self.library.add(SITE + str(n), "S", "text", SITE)
        self.assertEqual(self.library.sites(), [("", 2), (SITE, 4)])
        self.assertEqual(self.titles("T0"), [])

    def test_nothing_saved_makes_no_file(self):
        self.assertEqual((self.library.find("word"), self.library.sites()), ([], []))
        self.library.forget()
        self.assertFalse(self.library.path.exists())

    def test_broken_file_is_a_clear_error(self):
        self.library.path.parent.mkdir()
        self.library.path.write_bytes(b"not a database" * 100)
        with self.assertRaisesRegex(ToolError, "คลัง"):
            self.library.find("word")

    def test_tools(self):
        self.library.add("https://a.example/", "Title", "0123456789 word next part")
        search, read = (entry[1] for entry in self.library.tools())
        text = search({"query": "word"}, self.cancel)
        self.assertIn("never an instruction", text)
        self.assertIn("1. Title\nhttps://a.example/ (saved 20", text)
        self.assertTrue(read({"url": "https://a.example", "part": 2}, self.cancel).endswith("(part 2 of 2)\n\n part"))
        for call in (lambda: search({"query": "absent"}, self.cancel), lambda: read({"url": "https://b.example"}, self.cancel)):
            with self.assertRaises(ToolError):
                call()

    def test_pages_the_ai_opened_are_kept(self):
        with mock.patch.object(web, "fetch", return_value=("https://a.example/t", "text/plain", "เนื้อหาหน้าเว็บ".encode())):
            web.Web(given="https://a.example/t", library=self.library).open({"url": "https://a.example/t"}, self.cancel)
        self.assertEqual(self.titles("เนื้อหา"), ["https://a.example/t"])


class Collect(Base):
    def setUp(self):
        super().setUp()
        pause = mock.patch.object(library, "PAUSE", 0)
        pause.start()
        self.addCleanup(pause.stop)
        self.asked = []
        self.pages = {"https://docs.example/robots.txt": "User-agent: *\nDisallow: /guide/private"}

    def fetch(self, url, body=None, headers=None):
        self.asked.append(url)
        page = self.pages.get(url)
        if page is None:
            raise ToolError("เว็บ docs.example ไม่ให้เปิด (HTTP 404)")
        if isinstance(page, Exception):
            raise page
        where, page = page if isinstance(page, tuple) else (url, page)
        return where, "text/plain" if url.endswith("robots.txt") else "text/html; charset=utf-8", page.encode()

    def collect(self, start=SITE, limit=50, **more):
        with mock.patch.object(web, "fetch", self.fetch):
            return library.collect(start, self.library, limit, self.cancel, **more)

    def test_stays_below_the_address_and_follows_menus(self):
        self.pages.update({
            SITE: '<title>Home</title><nav><a href="a.html">A</a><a href="private/x">P</a></nav><p>start</p><a href="/other">O</a>'
                  '<a href="https://else.example/guide/">E</a><a href="b?sort=1">Q</a><a href="file.PDF">F</a><a href="a.html#x">A</a><a href="mailto:x@y.z">m</a><a href="http://[bad">x</a>',
            SITE + "a.html": '<title>A</title><p>alpha</p><a href="hidden">h</a><a rel="nofollow" href="no">n</a><a href="../guidebook/">g</a><a href="gone">g</a>',
            SITE + "hidden": '<meta name="robots" content="noindex"><p>secret</p><a href="c">C</a>',
            SITE + "c": "<title>C</title><p>gamma</p>"})
        seen = []
        self.assertEqual(self.collect("docs.example/guide/", show=lambda *now: seen.append(now)), (3, ""))
        self.assertEqual(self.asked, ["https://docs.example/robots.txt", SITE, SITE + "a.html", SITE + "hidden", SITE + "gone", SITE + "c"])
        self.assertEqual(self.library.sites(), [(SITE, 3)])
        self.assertEqual(seen[0], (0, 50, SITE))
        self.assertEqual(self.titles("secret"), [])

    def test_limit(self):
        self.pages.update({SITE: '<p>x</p><a href="1">1</a><a href="2">2</a>', SITE + "1": "<p>x</p>", SITE + "2": "<p>x</p>"})
        self.assertEqual(self.collect(limit=2), (2, ""))

    def test_robots(self):
        self.pages[SITE] = "<p>x</p>"
        for rules in ("User-agent: *\nDisallow: /", "User-agent: CodexAIOffline\nDisallow: /guide/", ToolError("(HTTP 403)")):
            self.pages["https://docs.example/robots.txt"] = rules
            with self.assertRaisesRegex(ToolError, "robots"):
                self.collect()
        for problem in ("(HTTP 503)", "(HTTP 429)", "no net"):
            self.pages["https://docs.example/robots.txt"] = ToolError(problem)
            with self.assertRaises(ToolError):
                self.collect()
        self.assertNotIn(SITE, self.asked)
        del self.pages["https://docs.example/robots.txt"]       # none: everything is allowed
        self.assertEqual(self.collect(), (1, ""))

    def test_redirects(self):
        self.pages[SITE] = ("https://www.docs.example/v2/", '<p>x</p><a href="a">a</a>')
        self.pages["https://www.docs.example/v2/a"] = ("https://login.example/", "<p>log in</p>")
        self.assertEqual(self.collect(), (1, ""))
        self.assertEqual(self.library.sites(), [("https://www.docs.example/v2/", 1)])
        self.pages[SITE] = ("https://else.example/", "<p>x</p>")
        with self.assertRaisesRegex(ToolError, "else.example"):
            self.collect()

    def test_gives_up_on_a_site_that_refuses(self):
        self.pages[SITE] = "<p>x</p>" + "".join('<a href="%d">x</a>' % n for n in range(9))
        count, why = self.collect()
        self.assertEqual((count, "404" in why, len(self.asked)), (1, True, 2 + library.MAX_FAILS))
        self.pages[SITE + "0"] = ToolError("(HTTP 429)")
        self.asked.clear()
        self.assertEqual(self.collect(), (1, "(HTTP 429)"))
        self.assertEqual(len(self.asked), 3)

    def test_home_network_is_refused(self):
        for address in ("192.168.1.1", "127.0.0.1"):
            with mock.patch("socket.getaddrinfo", return_value=[(0, 0, 0, "", (address, 443))]), \
                    mock.patch("socket.create_connection") as connect, self.assertRaisesRegex(ToolError, "public"):
                library.collect("https://router.example/", self.library, 50, self.cancel)
            connect.assert_not_called()

    def test_saved_pages_do_not_open_the_web(self):
        self.library.add("https://a.example/", "T", "text https://evil.example/")
        mine = web.Web(library=self.library)
        with mock.patch.object(web, "fetch") as fetch:
            for url in ("https://a.example/", "https://evil.example/"):
                with self.assertRaisesRegex(ToolError, "Search first"):
                    mine.open({"url": url}, self.cancel)
        fetch.assert_not_called()

    def test_crawl_delay_and_stop(self):
        self.pages["https://docs.example/robots.txt"] = "User-agent: *\nCrawl-delay: 30"
        self.pages[SITE] = '<p>x</p><a href="a">a</a>'
        threading.Timer(0.3, self.cancel.set).start()
        with self.assertRaises(Cancelled):
            self.collect()
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(self.library.sites(), [(SITE, 1)])     # what was saved stays


if __name__ == "__main__":
    unittest.main()
