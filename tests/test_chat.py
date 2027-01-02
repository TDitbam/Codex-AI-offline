import unittest
from unittest import mock

from codex_offline.core import chat, web
from codex_offline.core.ollama import CancelToken, Cancelled, OllamaClient, OllamaError

from .fake_ollama import FakeOllama, call


class Talking(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOllama()
        self.addCleanup(self.fake.close)
        self.events, self.cancel, self.history = [], CancelToken(), [{"role": "user", "content": "สวัสดี"}]

    def go(self, *replies, online=False, num_ctx=8192, summary=""):
        self.fake.replies = list(replies)
        self.chat = chat.Chat(OllamaClient(self.fake.url), lambda *event: self.events.append(event), web.Web(given="https://a.example/x") if online else None, summary)
        self.chat.run(self.history, "coder:1b", num_ctx, self.cancel)

    def test_made_up_links_never_reach_the_user(self):
        self.history = [{"role": "user", "content": "ค้นเว็บเรื่องแมว"}]
        lie = {"text": "แมว [NASA](https://nasa.example/cat) ดู https://x.example/b"}
        self.go(lie, lie, online=True)
        self.assertEqual(self.history[-1]["content"], "แมว NASA ดู ")
        self.assertEqual([kind for kind, *_ in self.events].count("retract"), 2)
        self.assertIn("IMPORTANT", self.fake.requests[-1]["messages"][0]["content"])
        self.history, self.events = [{"role": "user", "content": "สวัสดี"}], []
        self.go({"text": "ดู https://a.example/x"}, online=True)      # the user gave this one
        self.assertEqual(self.history[-1]["content"], "ดู https://a.example/x")
        self.assertNotIn("retract", [kind for kind, *_ in self.events])

    def test_answer_without_tools(self):
        self.go({"text": "ดี|ครับ"}, summary="เคยคุยเรื่องแมว")
        self.assertEqual(self.history[-1]["content"], "ดีครับ")
        request = self.fake.requests[-1]
        self.assertNotIn("tools", request)
        self.assertIn("no internet", request["messages"][0]["content"])
        self.assertIn("เคยคุยเรื่องแมว", request["messages"][0]["content"])
        self.assertEqual([value for kind, value in self.events if kind == "text"], ["ดี", "ครับ"])

    def test_reads_the_web_but_nothing_twice(self):
        page = call("open_page", url="https://a.example/x")
        with mock.patch.object(web, "fetch", return_value=("https://a.example/x", "text/plain", b"hello page")) as fetch:
            self.go({"calls": [page, call("edit_file", path="a")]}, {"calls": [page]}, {"text": "จบ"}, online=True)
        fetch.assert_called_once()
        self.assertEqual([message["role"] for message in self.history], ["user", "assistant", "tool", "tool", "assistant", "tool", "assistant"])
        self.assertIn("hello page", self.history[2]["content"])
        self.assertIn("no tool named", self.history[3]["content"])
        self.assertIn("already seen", self.history[5]["content"])

    def test_it_has_to_answer_in_the_end(self):
        with mock.patch.object(web.Web, "search", return_value="nothing"):
            self.go(*[{"calls": [call("web_search", query="x%d" % n)]} for n in range(chat.MAX_ROUNDS - 1)], {"text": "ไม่เจอ"}, online=True)
        self.assertEqual(self.history[-1]["content"], "ไม่เจอ")
        self.assertNotIn("tools", self.fake.requests[-1])

    def test_stop_and_errors_keep_what_was_seen(self):
        self.cancel.set()
        with self.assertRaises(Cancelled):
            self.go({"text": "x"})
        self.cancel = CancelToken()
        with self.assertRaises(OllamaError):
            self.go({"text": "ครึ่ง", "cut": True})
        self.assertEqual(self.history[-1], {"role": "assistant", "content": "ครึ่ง"})

    def test_long_chat_is_summed_up(self):
        self.history[:0] = [{"role": role, "content": "ยาว" * 700} for role in ("user", "assistant") * 2]
        self.go({"text": "สรุปสั้น"}, {"text": "ต่อ"})
        self.assertEqual((self.chat.summary, len(self.history)), ("สรุปสั้น", 2))
        self.assertIn(("summary", "สรุปสั้น"), self.events)
        self.assertIn("สรุปสั้น", self.fake.requests[-1]["messages"][0]["content"])


class Fitting(unittest.TestCase):
    def test_question_and_rules_always_stay(self):
        messages = [{"role": "system", "content": "s"}] + [{"role": role, "content": str(n) + "x" * 900} for n in range(8) for role in ("user", "tool", "assistant")] + [{"role": "user", "content": "last"}]
        short = chat.fit(messages, 1500)
        self.assertEqual((short[0]["content"], short[1]["role"], short[-1]["content"]), ("s", "user", "last"))
        self.assertLess(sum(map(chat.size_of, short)), 1501)
        self.assertEqual(len(chat.fit(messages, 10)), 2)


class WrittenCalls(unittest.TestCase):
    def test_what_small_models_write(self):
        tools = [chat.IMAGE_TOOL]
        for text in ('{ "action": "create_image", "action_input": "{ "prompt": "A knight, \'LIVE\' icon.", "shape": "wide" }" }\nจัดไปครับ!',
                     '```json\n{"name": "create_image", "arguments": {"prompt": "A knight, \'LIVE\' icon.", "shape": "wide"}}\n```',
                     '{"action": "create_image", "action_input": "{\\"prompt\\": \\"A knight, \'LIVE\' icon.\\", \\"shape\\": \\"wide\\"}"}',
                     'create_image(prompt="A knight, \'LIVE\' icon.", shape="wide")'):
            with self.subTest(text):
                self.assertEqual(chat.written_call(text, tools), {"function": {"name": "create_image", "arguments": {"prompt": "A knight, 'LIVE' icon.", "shape": "wide"}}})
        for text in ("ผมใช้ create_image วาดให้ได้ครับ", '{"action": "create_image"}', '{"name": "other", "prompt": "x"}', '{"prompt": "x"}', ""):
            self.assertIsNone(chat.written_call(text, tools), text)
        self.assertIsNone(chat.written_call('{"name": "create_image", "prompt": "x"}', []))


if __name__ == "__main__":
    unittest.main()
