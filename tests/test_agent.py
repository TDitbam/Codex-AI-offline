import tempfile
import threading
import time
import unittest
from pathlib import Path

from codex_offline.core import agent as agent_module
from codex_offline.core.agent import Agent, fit, size_of
from codex_offline.core.ollama import (CancelToken, Cancelled, OllamaClient, OllamaError, OllamaUnavailable, parse_url)
from codex_offline.core.workspace import Workspace

from .fake_ollama import FakeOllama, call


class Base(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOllama()
        self.addCleanup(self.fake.close)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "a.py").write_bytes(b"x = 1\n")
        self.client = OllamaClient(self.fake.url)
        self.events, self.asked, self.allow = [], [], True
        self.history = [{"role": "user", "content": "do it"}]
        self.cancel = CancelToken()
        self.extra = {}

    def run_agent(self, *replies, plan=None, test_command="", recall=None, **options):
        self.fake.replies = list(replies)

        def ask(request):
            self.asked.append(request)
            return self.allow

        return Agent(self.client, Workspace(self.root), lambda *event: self.events.append(event), ask, plan, test_command, recall, **self.extra).run(
            self.history, "coder:1b", 16384, self.cancel, **options)


class Client(Base):
    def test_only_this_pc(self):
        self.assertEqual(parse_url("localhost:1234"), ("localhost", 1234))
        for url in ("http://example.com", "https://127.0.0.1", "http://192.168.1.5:11434", "http://127.0.0.1.evil.com", "http://127.0.0.1:x"):
            with self.subTest(url), self.assertRaises(ValueError):
                parse_url(url)

    def test_models_hides_cloud_and_embedding(self):
        self.assertEqual([m["name"] for m in self.client.models()], ["coder:1b", "plain:1b"])

    def test_errors(self):
        self.fake.replies = [{"error": "model not found"}, {"text": "half", "cut": True}]
        with self.assertRaisesRegex(OllamaError, "model not found"):
            self.client.chat("x", [])
        with self.assertRaises(OllamaError):
            self.client.chat("x", [])
        with self.assertRaises(OllamaUnavailable):
            OllamaClient("http://127.0.0.1:9").models()

    def test_stop_interrupts_a_silent_server(self):
        self.fake.replies = [{"text": "part", "hang": True}]
        threading.Timer(0.3, self.cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(Cancelled):
            self.client.chat("x", [], cancel=self.cancel)
        self.assertLess(time.monotonic() - started, 3)


class Running(Base):
    def test_read_edit_answer(self):
        self.run_agent({"calls": [call("read_file", path="a.py")]},
                       {"text": "editing", "calls": [call("edit_file", path="a.py", old_text="x = 1", new_text="x = 2")]},
                       {"text": "do|ne"})
        self.assertEqual((self.root / "a.py").read_bytes(), b"x = 2\n")
        self.assertEqual([m["role"] for m in self.history], ["user", "assistant", "tool", "assistant", "tool", "assistant"])
        self.assertEqual(self.history[-1]["content"], "done")
        self.assertIn("x = 1", self.history[2]["content"])
        self.assertEqual(self.asked[0]["target"], "a.py")
        self.assertIn(("changed", "a.py"), self.events)
        self.assertEqual(self.fake.requests[0]["messages"][0]["role"], "system")

    def test_refused_change_and_command(self):
        self.allow = False
        self.run_agent({"calls": [call("write_file", path="a.py", content="bad"), call("run_command", command="echo hi > made.txt")]},
                       {"text": "ok"}, auto_edit=False)
        self.assertEqual((self.root / "a.py").read_bytes(), b"x = 1\n")
        self.assertFalse((self.root / "made.txt").exists())
        self.assertEqual(len(self.asked), 2)

    def test_auto_edit_still_asks_for_commands(self):
        self.run_agent({"calls": [call("write_file", path="b.py", content="ok = 1"), call("run_command", command="echo hi")]},
                       {"text": "ok"}, auto_edit=True)
        self.assertEqual([request["kind"] for request in self.asked], ["command"])
        self.assertIn("hi", self.history[3]["content"])

    def test_bad_calls_are_explained_to_the_model(self):
        self.run_agent({"calls": [call("format_disk"), call("read_file"), call("read_file", path="../x"),
                                  call("read_file", path="a.py", start_line="one"), {"function": {"name": "read_file", "arguments": "{"}}]},
                       {"text": "sorry"})
        results = [m["content"] for m in self.history if m["role"] == "tool"]
        self.assertEqual(len(results), 5)
        self.assertTrue(all(text.startswith("Error:") for text in results), results)

    def test_stop_during_tools_keeps_history_valid(self):
        def ask(_request):
            self.cancel.set()
            raise Cancelled()
        self.fake.replies = [{"calls": [call("run_command", command="echo 1"), call("read_file", path="a.py")]}]
        with self.assertRaises(Cancelled):
            Agent(self.client, Workspace(self.root), lambda *event: None, ask).run(self.history, "m", 8192, self.cancel)
        self.assertEqual([m["role"] for m in self.history], ["user", "assistant", "tool", "tool"])

    def test_partial_text_is_kept_after_an_error(self):
        with self.assertRaises(OllamaError):
            self.run_agent({"text": "half", "cut": True})
        self.assertEqual(self.history[-1], {"role": "assistant", "content": "half"})

    def test_endless_tool_use_stops(self):
        replies = [{"calls": [call("search_text", query=str(i))]} for i in range(agent_module.MAX_ROUNDS)]
        self.run_agent(*replies)
        self.assertEqual(self.events[-1][0], "notice")
        self.assertEqual(self.fake.replies, [])

    def test_stuck_model_stops_and_asks_only_once(self):
        self.allow = False
        self.run_agent(*[{"calls": [call("run_command", command="echo hi")]} for _ in range(6)])
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(len(self.fake.requests), agent_module.MAX_REPEATS)
        self.assertEqual(self.events[-1][0], "notice")


class Plan(Base):
    def test_plan_is_shown_and_repeated_to_the_model(self):
        self.run_agent({"calls": [call("update_plan", steps=["อ่าน", {"step": "แก้"}], current=1)]},
                       {"calls": [call("read_file", path="a.py")]}, {"calls": [call("update_plan", current=99)]}, {"text": "ok"})
        plans = [value for kind, value in self.events if kind == "plan"]
        self.assertEqual(plans, [{"steps": ["อ่าน", "แก้"], "current": 1}, {"steps": ["อ่าน", "แก้"], "current": 3}])
        self.assertIn("2. [later] แก้", self.fake.requests[2]["messages"][-1]["content"])
        self.assertNotIn("Your plan", self.fake.requests[3]["messages"][-1]["content"])   # finished
        self.assertNotIn("Your plan", str(self.history))

    def test_plan_needs_steps(self):
        self.run_agent({"calls": [call("update_plan", current=1)]}, {"text": "ok"})
        self.assertIn("no plan yet", self.history[2]["content"])


class Rules(Base):
    def prompt(self):
        return self.fake.requests[-1]["messages"][0]["content"]

    def test_rules_reach_the_model(self):
        self.run_agent({"text": "ok"})
        self.assertNotIn("<rules>", self.prompt())
        (self.root / "AGENTS.md").write_text("agents", encoding="utf-8")
        (self.root / "CODEX.md").write_text("ตอบสั้น {ok}", encoding="utf-8")
        self.run_agent({"text": "ok"})
        self.assertIn("ตอบสั้น {ok}", self.prompt())
        self.assertNotIn("agents", self.prompt())

    def test_long_rules_are_cut_and_told(self):
        (self.root / "CODEX.md").write_text("ก" * 9000, encoding="utf-8")
        self.run_agent({"text": "ok"})
        self.assertLess(self.prompt().count("ก"), 3000)
        self.assertEqual(self.events[0][0], "notice")


class Modes(Base):
    def test_plan_mode_cannot_change_anything(self):
        self.extra = {"plan_only": True}
        self.run_agent({"calls": [call("write_file", path="a.py", content="bad"), call("run_command", command="echo hi > made.txt"),
                                  call("read_file", path="a.py")]}, {"text": "แผน"}, auto_edit=True, test_command="exit 1")
        self.assertEqual((self.root / "a.py").read_bytes(), b"x = 1\n")
        self.assertFalse((self.root / "made.txt").exists())
        self.assertEqual(self.asked, [])
        self.assertEqual([m["content"].startswith("Error") for m in self.history if m["role"] == "tool"], [True, True, False])
        self.assertEqual({tool["function"]["name"] for tool in self.fake.requests[0]["tools"]}, set(agent_module.READING))

    def test_plan_mode_model_that_only_wants_to_edit(self):
        self.extra = {"plan_only": True}
        edit = {"calls": [call("write_file", path="a.py", content="bad")]}
        self.run_agent(edit, edit)
        self.assertEqual(len(self.fake.requests), 2)
        self.assertNotIn("tools", self.fake.requests[1])
        self.assertEqual(self.history[-1]["role"], "tool")

    def test_pictures(self):
        (self.root / "p.png").write_bytes(b"picture")
        self.history[0]["image_files"] = [str(self.root / "p.png"), str(self.root / "gone.png")]
        self.extra = {"vision": True}
        self.run_agent({"text": "ok"})
        sent = self.fake.requests[0]["messages"][1]
        self.assertEqual((sent["images"], "image_files" in sent), (["cGljdHVyZQ=="], False))
        self.extra = {}
        self.run_agent({"text": "ok"})
        self.assertNotIn("images", self.fake.requests[1]["messages"][1])

    def test_long_chat_is_summarised(self):
        self.history = [{"role": "user", "content": "เก่า " * 4000}, {"role": "assistant", "content": "ตอบเก่า"}, {"role": "user", "content": "ใหม่"}]
        self.run_agent({"text": "ผู้ใช้อยากได้ X"}, {"text": "ok"})
        self.assertEqual([m["content"] for m in self.history], ["ใหม่", "ok"])
        self.assertIn("ผู้ใช้อยากได้ X", self.fake.requests[1]["messages"][0]["content"])
        self.assertIn(("summary", "ผู้ใช้อยากได้ X"), self.events)

    def test_chat_goes_on_when_the_summary_fails(self):
        self.history = [{"role": "user", "content": "เก่า " * 4000}, {"role": "assistant", "content": "a"}, {"role": "user", "content": "ใหม่"}]
        self.run_agent({"error": "no"}, {"text": "ok"})
        self.assertEqual(len(self.history), 4)
        self.assertEqual(self.fake.requests[1]["messages"][-1]["content"], "ใหม่")


class Circles(Base):
    def looks(self):
        (self.root / "b.py").write_text("y = 1\n")
        return [{"calls": [call("read_file", path=name)]} for name in ("a.py", "b.py") * 9]

    def test_looking_in_circles_ends_with_an_answer(self):
        self.extra = {"plan_only": True}
        self.run_agent(*self.looks()[:5], {"text": "แผน"})
        self.assertIn("tools", self.fake.requests[4])
        self.assertNotIn("tools", self.fake.requests[5])

    def test_reminder_then_work(self):
        self.run_agent(*self.looks()[:5], {"calls": [call("write_file", path="c.py", content="z = 1")]}, {"calls": [call("read_file", path="a.py")]}, {"text": "ok"})
        self.assertIn("already seen", self.fake.requests[5]["messages"][-1]["content"])
        self.assertTrue((self.root / "c.py").exists())
        self.assertIn("tools", self.fake.requests[7])


class Talk(Base):
    def test_no_project_tools(self):
        self.extra = {"talk": True}
        (self.root / "CODEX.md").write_text("secret rule", encoding="utf-8")
        self.run_agent({"calls": [call("read_file", path="a.py")]}, {"text": "ok"})
        self.assertNotIn("tools", self.fake.requests[0])
        self.assertNotIn("secret rule", self.fake.requests[0]["messages"][0]["content"])
        self.assertIn("not available", next(m["content"] for m in self.history if m["role"] == "tool"))

    def test_picture(self):
        made = []
        self.extra = {"talk": True, "draw": lambda prompt, shape, cancel: made.append((prompt, shape)) or "p.png"}
        self.run_agent({"calls": [call("create_image", prompt="a cat", shape="Wide")]}, {"text": "นี่ครับ"})
        self.assertEqual(made, [("a cat", "wide")])
        self.assertIn(("picture", {"text": "a cat", "detail": "p.png"}), self.events)


class Memory(Base):
    def names(self):
        return [tool["function"]["name"] for tool in self.fake.requests[-1]["tools"]]

    def test_off(self):
        self.run_agent({"text": "ok"})
        self.assertNotIn("remember", self.names())
        self.assertNotIn("ai-log", self.fake.requests[-1]["messages"][0]["content"])

    def test_recall_and_remember(self):
        self.run_agent({"calls": [call("remember", text="ใช้ Python 3.14")]}, {"text": "ok"},
                       recall={"memory": "- {a}", "log": "2027-01-01 งานเก่า"}, test_command="exit 1")
        prompt = self.fake.requests[0]["messages"][0]["content"]
        self.assertIn("- {a}", prompt)
        self.assertIn("งานเก่า", prompt)
        self.assertEqual([(request["kind"], request["target"]) for request in self.asked], [("edit", "ai-log/MEMORY.md")])
        self.assertIn("ใช้ Python 3.14", (self.root / "ai-log/MEMORY.md").read_text(encoding="utf-8"))


class Tests(Base):
    """The "tests" pass when a.py says x = 2."""
    COMMAND = "if ((Get-Content a.py) -ne 'x = 2') { echo wrong; exit 1 }"

    def write(self, value):
        return {"calls": [call("write_file", path="a.py", content="x = %s\n" % value)]}

    def rows(self):
        return [(value["text"].split("  ")[0], value["ok"]) for kind, value in self.events
                if kind == "tool" and value["text"].startswith("เทสต์")]

    def run_tests(self, *replies, **options):
        return self.run_agent(*replies, test_command=self.COMMAND, auto_edit=True, **options)

    def test_repairs_until_green_and_asks_once(self):
        self.assertEqual(self.run_tests(self.write(5), {"text": "done"}, self.write(2), {"text": "fixed"}), "")
        self.assertEqual(self.rows(), [("เทสต์ไม่ผ่าน", False), ("เทสต์ผ่าน", True)])
        self.assertEqual([request["target"] for request in self.asked], [self.COMMAND])
        self.assertIn("wrong", self.fake.requests[2]["messages"][-1]["content"])
        self.assertNotIn("auto", self.fake.requests[2]["messages"][-1])

    def test_gives_up(self):
        replies = [reply for value in range(10, 14) for reply in (self.write(value), {"text": "try"})]
        self.assertIn("ยังไม่ผ่าน", self.run_tests(*replies))
        self.assertEqual(len(self.rows()), 1 + agent_module.MAX_FIXES)
        self.assertEqual(len(self.asked), 1)

    def test_stops_when_the_model_changes_nothing(self):
        self.assertIn("ยังไม่ผ่าน", self.run_tests(self.write(5), {"text": "done"}, {"text": "not my fault"}))
        self.assertEqual(len(self.rows()), 1)

    def test_not_without_changes_or_permission(self):
        self.assertEqual(self.run_tests({"text": "hello"}), "")
        self.assertEqual(self.asked, [])
        self.allow = False
        self.assertEqual(self.run_tests(self.write(5), {"text": "done"}), "")
        self.assertEqual(self.rows(), [("เทสต์", False)])

    def test_not_twice_when_the_model_ran_them(self):
        command = "&  " + self.COMMAND.replace("'x = 2'", '"x = 2"')     # written a little differently
        self.run_tests(self.write(5), {"text": "done"}, self.write(2), {"calls": [call("run_command", command=command)]}, {"text": "ok"})
        self.assertEqual(self.rows(), [("เทสต์ไม่ผ่าน", False), ("เทสต์ผ่าน", True)])
        self.assertEqual(len(self.asked), 1)


class Fitting(unittest.TestCase):
    def test_test_results_do_not_replace_the_question(self):
        messages = [{"role": "system", "content": "S"}, {"role": "user", "content": "old" * 900}, {"role": "assistant", "content": "a"},
                    {"role": "user", "content": "now"}]
        for _ in range(5):
            messages += [{"role": "assistant", "content": "a"}, {"role": "user", "content": "failed " * 200, "auto": True}]
        short = fit(messages, 1900)
        self.assertEqual(short[1]["content"], "now")
        self.assertIn("removed to save space", short[3]["content"])
        self.assertIn("failed", short[-1]["content"])

    def test_keeps_system_and_newest_question(self):
        messages = [{"role": "system", "content": "S"}]
        for i in range(20):
            messages += [{"role": "user", "content": "q%d" % i}, {"role": "assistant", "content": "", "tool_calls": []},
                         {"role": "tool", "content": "z" * 3000}, {"role": "assistant", "content": "a" * 600}]
        messages.append({"role": "user", "content": "now"})
        before = str(messages)
        short = fit(messages, 3000)
        self.assertLessEqual(sum(map(size_of, short)), 3000)
        self.assertEqual((short[0]["content"], short[1]["role"], short[-1]["content"]), ("S", "user", "now"))
        self.assertGreater(len(short), 3)
        self.assertEqual(str(messages), before)     # the saved chat is not touched
        self.assertEqual(len(fit(messages, 10 ** 9)), len(messages))


if __name__ == "__main__":
    unittest.main()
