"""The night without opencode and Ollama: both are replaced, Git, the tests and the program are real."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import night, opencode
from codex_offline.core.copies import Copy
from codex_offline.core.ollama import CancelToken, OllamaError
from codex_offline.core.workspace import Workspace

TEST = "import unittest, app\n\n\nclass T(unittest.TestCase):\n    def test_one(self):\n        self.assertEqual(app.one(), 1)\n"
APP = "def one():\n    return 1\n\n\nif __name__ == '__main__':\n    print('hello')\n"
TWO = APP.replace("\n\nif", "\n\ndef two():\n    return 2\n\n\nif")
COMMAND, START = '& "%s" -m unittest' % sys.executable, '& "%s" app.py' % sys.executable


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.root = Path(folder.name).resolve() / "data", Path(folder.name).resolve() / "project"
        self.root.mkdir()
        (self.root / "app.py").write_bytes(APP.encode())
        (self.root / "test_app.py").write_bytes(TEST.encode())
        self.cancel, self.events, self.asked, self.steps, self.said, self.waited, self.models, self.judges = CancelToken(), [], [], [], [], [], [], []
        self.plan, self.copy, self.opened = night.Plan(self.home, self.root), Copy(self.home, self.root), 0
        for where, name, value in ((opencode, "run", self.opencode), (Workspace, "run_command", lambda _self, *all: self.command(*all)), (night.Night, "_ollama", lambda _self, cancel: None),
                                   (night.Night, "_say", lambda _self, messages, length, cancel: (self.judges.append(_self.model), self.say(messages))[1]),
                                   (night, "suggest_test", lambda w: COMMAND if (w.root / "test_app.py").is_file() else ""),
                                   (night, "suggest_start", lambda w: START if (w.root / "app.py").is_file() else ""),
                                   (night.Night, "_wait", lambda _self, seconds, cancel: (self.waited.append(seconds), cancel.check()))):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def command(self, command, cancel=None, timeout=0):
        done = subprocess.run([sys.executable, *command.split('" ', 1)[1].split()], cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=20)
        return done.returncode, (done.stdout + done.stderr).strip()

    def say(self, messages):
        self.reviews.append(messages[-1]["content"])
        return self.said.pop(0) if self.said else "ครบ\nYES"

    def opencode(self, text, root, model, num_ctx, think, home, emit, cancel, session="", limit=0, server=None, web=None, free=False):
        """Each entry of ``steps`` is a function; its text is the answer."""
        self.asked.append(text)
        self.models.append(model)
        answer = self.steps.pop(0)() if self.steps else "เสร็จ"
        return answer if isinstance(answer, tuple) else ("ses", answer or "เสร็จ", "")

    def write(self, name, text, answer="เสร็จ"):
        def step():
            (self.root / name).write_bytes(text.encode("utf-8"))
            return answer
        return step

    def worker(self):
        self.reviews = []
        return night.Night(mock.Mock(), Workspace(self.root), lambda kind, value=None: self.events.append((kind, value)), "m", 16384, None, self.plan, self.copy, self.home)

    def go(self, *steps, jobs=(), said=(), go_on=False, helper=""):
        self.steps, self.said = list(steps), list(said)
        if jobs:
            self.plan.start("เป้าหมาย", [(job, "") for job in jobs])
        self.plan.approve()
        self.night = self.worker()
        self.night.go_on, self.night.helper = go_on, helper
        self.night.run(self.cancel)

    def states(self):
        return [step["state"] for step in self.plan.shown()]

    def notices(self):
        return "\n".join(value for kind, value in self.events if kind in ("notice", "round_end"))

    def app(self):
        return (self.root / "app.py").read_text()


class Planning(Base):
    def test_steps_from_the_goal(self):
        text = "ดูแล้ว\n1. **STEP:** เพิ่ม two ใน app.py | **CHECK:** two() ได้ 2\n- STEP: ปุ่มล้าง\n  CHECK: กด C แล้วว่าง\nSTEP: งานสาม"
        self.assertEqual(night.steps_in(text), [("เพิ่ม two ใน app.py", "two() ได้ 2"), ("ปุ่มล้าง", "กด C แล้วว่าง"), ("งานสาม", "")])
        self.steps = [self.write("app.py", "broken while looking", text)]
        self.worker().plan_it("เครื่องคิดเลข", self.cancel)
        self.assertEqual(self.app(), APP)       # it may only look
        self.assertIn("เครื่องคิดเลข", self.asked[0])
        self.assertIn("they pass", self.asked[0])
        again = night.Plan(self.home, self.root)
        self.assertEqual((again.goal, again.ready, len(again.steps), again.interrupted), ("เครื่องคิดเลข", False, 3, False))

    def test_nothing_runs_without_an_agreed_list(self):
        with self.assertRaises(night.Broken):
            self.worker().run(self.cancel)
        self.plan.start("x", [("งาน", "")])
        with self.assertRaises(night.Broken):
            self.worker().run(self.cancel)
        self.assertEqual(self.asked, [])

    def test_list_is_asked_for_again(self):
        self.steps, self.said = [lambda: "ไม่มีรูปแบบ"], ["STEP: เพิ่มปุ่มล้าง | CHECK: ว่าง"]
        self.worker().plan_it("x", self.cancel)
        self.assertEqual(self.plan.shown()[0]["text"], "เพิ่มปุ่มล้าง")
        self.steps, self.said = [lambda: "?"], ["?"]
        with self.assertRaisesRegex(night.Broken, "แตกงานไม่ได้"):
            self.worker().plan_it("x", self.cancel)

    def test_what_is_broken_or_untested_comes_first(self):
        answer = lambda: "STEP: เพิ่มปุ่มล้าง | CHECK: ว่าง"
        for app, test, first in ((APP.replace("return 1", "return 5"), TEST, night.REPAIR_FIRST), (APP.replace("print('hello')", "1 / 0"), TEST, night.REPAIR_FIRST),
                                 ("def one():\n    return 1\n\n\ndef main():\n    print(one())\n", TEST, night.REPAIR_FIRST), (APP, None, night.TESTS_FIRST)):
            with self.subTest(app=app, test=test):
                (self.root / "app.py").write_text(app)
                (self.root / "test_app.py").unlink() if test is None else (self.root / "test_app.py").write_text(test)
                self.steps = [answer]
                self.worker().plan_it("x", self.cancel)
                self.assertEqual([step["text"] for step in self.plan.shown()], [first, "เพิ่มปุ่มล้าง"])


class Steps(Base):
    def test_one_after_the_other_then_it_stops(self):
        self.go(self.write("app.py", TWO, "เพิ่มแล้ว"), self.write("three.py", "x = 3\n"), jobs=["เพิ่ม two", "เพิ่ม three"])
        self.assertEqual(self.states(), [night.DONE] * 2)
        self.assertEqual(len(self.asked), 2)        # no work of its own
        self.assertIn("เป้าหมาย", self.asked[0])
        self.assertIn("[done] เพิ่ม two", self.asked[1])
        self.assertIn("เสร็จ 2 จาก 2", self.notices())
        self.assertIn("they pass", self.reviews[0])
        self.assertIn("เพิ่ม three", (self.root / "ai-log/LOOP.md").read_text(encoding="utf-8"))

    def test_broken_work_is_sent_back_then_taken_back(self):
        bad = self.write("app.py", APP.replace("return 1", "return 7"))
        self.go(bad, self.write("app.py", TWO), jobs=["ก"])
        self.assertIn("The tests fail", self.asked[1])
        self.assertEqual((self.states(), self.app()), ([night.DONE], TWO))
        self.go(*[bad] * 20, jobs=["ข"])
        self.assertEqual((self.states(), self.app(), self.plan.steps[0]["tries"]), ([night.FAILED], TWO, night.MAX_TRIES))

    def test_program_that_no_longer_starts_is_taken_back(self):
        for app in (APP.replace("print('hello')", "one.x"), APP.split("\n\n\nif")[0] + "\n"):       # crashes; shows nothing any more
            with self.subTest(app):
                self.go(*[self.write("app.py", app)] * 20, jobs=["ก"])
                self.assertEqual((self.states(), self.app()), ([night.FAILED], APP))
                self.assertIn("The program is broken", self.asked[-1])

    def test_reviewer_says_no(self):
        self.go(self.write("app.py", TWO), self.write("more.py", "y = 1\n"), jobs=["ก"], said=["ขาด more\nNO"])
        self.assertEqual(self.states(), [night.DONE])
        self.assertIn("ขาด more", self.asked[1])
        self.go(*[self.write("more.py", "y = %d\n" % n) for n in range(2, 6)], jobs=["ข"], said=["ยังไม่ครบ\nNO"] * 4)
        self.assertEqual((self.states(), (self.root / "more.py").read_text()), ([night.FAILED], "y = 1\n"))

    def test_tests_cannot_be_weakened(self):
        self.go(self.write("test_app.py", "import unittest\n"), self.write("test_app.py", TEST + "\n\nx = 1\n"), jobs=["ก"])
        self.assertIn("lost tests: put them back: test_one", self.asked[1])
        self.assertEqual(self.states(), [night.DONE])
        # As many as before, but one was replaced.
        self.go(self.write("test_app.py", TEST.replace("test_one", "test_other")), self.write("test_app.py", TEST + "\n\nx = 2\n"), jobs=["ข"])
        self.assertIn("test_one", self.asked[-1])

    def test_already_there_or_nothing_done(self):
        self.go(lambda: "?", lambda: "ALREADY: app.py", lambda: "?", lambda: "ไม่ทำ", lambda: "?", lambda: "ไม่ทำ", jobs=["มีแล้ว", "ไม่ทำ"])
        self.assertEqual(self.states(), [night.DONE, night.FAILED])
        self.assertIn("มีอยู่แล้ว", self.plan.steps[0]["note"])

    def test_scratch_files_and_chinese(self):
        def work():
            for name, text in (("app2.py", "a = 1\n"), ("fix_indent3.py", "print(1)\n"), ("test_depth2.py", "print(1)\n"), ("SUMMARY_THAI.md", "x"), ("test_output.txt", "x"),
                               ("a.py.new", "x"), ("check_sum.py", "def add(): pass\n"), ("__init__.py", ""), ("test_more.py", "import check_sum\n\n\ndef test_x(): pass\n")):
                (self.root / name).write_text(text)
            return "已完成所有测试"
        self.go(work, jobs=["ก"])
        self.assertEqual({p.name for p in self.root.iterdir() if p.is_file()}, {"app.py", "app2.py", "test_app.py", "__init__.py", "check_sum.py", "test_more.py"})
        self.assertTrue(self.plan.steps[0]["note"].startswith("แก้ไฟล์: __init__.py, app2.py"))

    def test_files_of_the_owner_and_wanted_ones_stay(self):
        (self.root / "fix_mine.py").write_text("x = 1\n")
        self.go(self.write("output.txt", "x"), jobs=["เขียนผลลง output.txt"])
        self.assertTrue((self.root / "fix_mine.py").exists() and (self.root / "output.txt").exists())

    def test_repairing_first_needs_green_tests(self):
        (self.root / "app.py").write_bytes(APP.replace("return 1", "return 5").encode())
        self.go(self.write("note.py", "x = 1\n"), self.write("app.py", APP), jobs=[night.REPAIR_FIRST])
        self.assertIn("Output of the tests", self.asked[0])
        self.assertIn("The tests fail", self.asked[1])
        self.assertEqual((self.states(), self.app()), ([night.DONE], APP))


class Helper(Base):
    BAD = APP.replace("return 1", "return 7")

    def test_takes_over_after_three_times_and_goes_back(self):
        bad, seen = self.write("app.py", self.BAD), []

        def rescue():
            seen.append(self.app())
            return self.write("app.py", TWO)()
        self.go(bad, bad, bad, rescue, self.write("three.py", "x = 3\n"), jobs=["เพิ่ม two", "เพิ่ม three"], helper="big")
        self.assertEqual(self.models, ["m"] * 3 + ["big", "m"])
        self.assertEqual(self.judges, ["big", "m"])        # it does both jobs of that step
        self.assertEqual(seen, [APP])                       # from the good state, not in the mess
        self.assertEqual((self.states(), self.app()), ([night.DONE] * 2, TWO))
        self.assertIn("กลับไปใช้ m", self.notices())

    def test_reviewer_counts_too_and_sees_what_was_done(self):
        def work():
            self.night.emit("tool", {"text": "x", "ok": True, "detail": ""})
            return self.write("app.py", TWO, "ทดสอบครบแล้ว")()
        self.go(work, *[self.write("more.py", "y = %d\n" % n) for n in range(3)], jobs=["ก"], said=["มั่ว\nNO"] * 3, helper="big")
        self.assertEqual(self.models, ["m"] * 3 + ["big"])
        self.assertIn("ทดสอบครบแล้ว", self.reviews[0])
        self.assertEqual(self.states(), [night.DONE])

    def test_words_without_work(self):
        self.go(lambda: "ทำแล้ว", lambda: "ALREADY: app.py", lambda: "ไม่มีจริง\nNO", self.write("app.py", TWO), jobs=["เพิ่ม two"], helper="big")
        self.assertIn("often makes things up", self.asked[2])
        self.assertEqual((self.models, self.states()), (["m"] * 4, [night.DONE]))

    def test_the_same_failing_command(self):
        def run(text, root, model, num_ctx, think, home, emit, cancel, session="", limit=0, server=None, web=None, free=False):
            self.models.append(model)
            if model == "big":
                (self.root / "app.py").write_text(TWO)
                return "ses", "เสร็จ", ""
            for _again in range(50):
                emit("tool", {"text": "run_command  del x", "ok": False, "detail": "Permission denied"})
                cancel.check()
            return "ses", "เสร็จ", ""
        with mock.patch.object(opencode, "run", run):
            self.go(jobs=["ก"], helper="big")
        self.assertEqual((self.models, self.states()), (["m", "big"], [night.DONE]))
        self.assertEqual(sum(kind == "tool" and "del x" in value["text"] for kind, value in self.events), night.STRIKES)

    def test_helper_that_fails_or_does_not_run(self):
        bad = self.write("app.py", self.BAD)
        self.go(*[bad] * 20, jobs=["ก"], helper="big")
        self.assertEqual((self.states(), self.app()), ([night.FAILED], APP))

        def down():
            raise OllamaError("out of memory")
        self.go(*[bad, bad, bad, down] * 2, self.write("app.py", TWO), jobs=["ข"], helper="big")
        self.assertEqual((self.night.helper, self.states(), self.app()), ("", [night.DONE], TWO))

    def test_without_helper_nothing_changes(self):
        bad = self.write("app.py", self.BAD)
        self.go(*[bad] * 20, jobs=["ก"])
        self.assertEqual(set(self.models), {"m"})


class ThinkingOn(Base):
    def think(self, *steps):
        return lambda: "\n".join("STEP: %s | CHECK: ได้ผล" % step for step in steps)

    def stop_after(self, step):
        def last():
            self.night.finish()
            return step()
        return last

    def test_goes_on_with_its_own_steps(self):
        self.go(self.write("app.py", TWO), self.think("เพิ่มไฟล์ three", "เพิ่ม two อีก", "ก"), self.write("three.py", "x = 3\n"),
                self.think("บันทึกผลลงไฟล์"), self.stop_after(self.write("four.py", "x = 4\n")), jobs=["เพิ่ม two"], go_on=True)
        self.assertEqual([(step["text"], step["own"], step["state"]) for step in self.plan.shown()],
                         [("เพิ่ม two", False, night.DONE), ("เพิ่มไฟล์ three", True, night.DONE), ("บันทึกผลลงไฟล์", True, night.DONE)])
        self.assertIn(night.LOOK_FOR[0], self.asked[1])
        self.assertIn("[done] เพิ่ม two", self.asked[1])
        self.assertEqual(night.Plan(self.home, self.root).rounds, self.plan.rounds)

    def test_looking_changes_nothing_and_the_same_is_not_done_again(self):
        def look():
            (self.root / "app.py").write_text("broken while looking")
            return "STEP: เพิ่มฟังก์ชัน two ใน app.py | CHECK: ได้ 2"
        self.plan.start("เป้าหมาย", [("เพิ่มฟังก์ชัน two ใน app.py", "")])
        self.go(self.write("app.py", TWO), *[look] * 30, go_on=True)
        self.assertEqual((len(self.plan.shown()), self.app()), (1, TWO))
        self.assertEqual(len(self.asked), 1 + night.MAX_BARREN)     # then it gives up instead of burning power
        self.assertIn("ไม่ได้อะไรเพิ่ม", self.notices())
        self.assertEqual({focus for focus in night.LOOK_FOR if any(focus in text for text in self.asked)}, set(night.LOOK_FOR))

    def test_crash_while_thinking(self):
        self.go(self.write("app.py", TWO), lambda: ("ses", "", "พัง"), self.think("เพิ่มไฟล์ three"), self.stop_after(self.write("three.py", "x = 3\n")), jobs=["เพิ่ม two"], go_on=True)
        self.assertEqual(self.states(), [night.DONE] * 2)

    def test_full_list_makes_room_and_remembers(self):
        self.plan.start("x", [("งานที่ %d" % number, "") for number in range(night.MAX_STEPS)])
        self.assertFalse(self.plan.add("อีกข้อ"))       # all of them still wait
        self.plan.mark(self.plan.steps[0]["id"], state=night.DONE)
        self.assertTrue(self.plan.add("อีกข้อ"))
        again = night.Plan(self.home, self.root)
        self.assertEqual((len(again.steps), again.known()[0]), (night.MAX_STEPS, ("งานที่ 0", night.DONE)))

    def test_critic_drops_and_orders(self):
        self.assertEqual(night.chosen("KEEP 3\n- **DROP 1**: ซ้ำ\nKEEP 9\nblah", 4), ([3, 2, 4], ["1. ซ้ำ"]))
        self.assertEqual(night.chosen("ไม่เข้าใจ", 2), ([1, 2], []))
        self.go(self.write("app.py", TWO), self.think("เพิ่มประวัติการคำนวณ", "เปลี่ยนสีพื้นหลัง"), self.stop_after(self.write("three.py", "x = 3\n")),
                jobs=["เพิ่ม two"], said=["YES", "DROP 1: ไม่จำเป็น\nKEEP 2"], go_on=True)
        self.assertEqual([step["text"] for step in self.plan.shown()], ["เพิ่ม two", "เปลี่ยนสีพื้นหลัง"])

    def test_helper_thinks_after_three_empty_rounds(self):
        same = self.think("เพิ่ม two เข้าไป")
        self.go(self.write("app.py", TWO), same, same, same, self.think("บันทึกประวัติลงไฟล์"), self.stop_after(self.write("three.py", "x = 3\n")),
                jobs=["เพิ่ม two เข้าไป"], go_on=True, helper="big")
        self.assertEqual(self.models, ["m"] * 4 + ["big", "m"])
        self.assertEqual(self.states(), [night.DONE] * 2)

    def test_likeness(self):
        self.assertFalse(night.is_new("เพิ่มปุ่มล้างหน้าจอ ใน app.py", ["เพิ่มปุ่มล้างหน้าจอใน app.py"]))
        self.assertTrue(night.is_new("บันทึกประวัติลงไฟล์", ["เพิ่มปุ่มล้างหน้าจอใน app.py"]))


if __name__ == "__main__":
    unittest.main()
