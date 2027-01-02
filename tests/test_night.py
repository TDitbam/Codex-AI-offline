"""The night without opencode and Ollama: both are replaced, Git and the program are real."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codex_offline.core import night, night_worker, opencode
from codex_offline.core.copies import Copy
from codex_offline.core.ollama import CancelToken, OllamaError
from codex_offline.core.workspace import Workspace

TEST = "import unittest, app\n\n\nclass T(unittest.TestCase):\n    def test_one(self):\n        self.assertEqual(app.one(), 1)\n"
APP = "def one():\n    return 1\n\n\nif __name__ == '__main__':\n    print('hello')\n"
TWO = APP.replace("\n\nif", "\n\ndef two():\n    return 2\n\n\nif")
CRASHES = APP.replace("print('hello')", "1 / 0")
START = '& "%s" app.py' % sys.executable


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.root = Path(folder.name).resolve() / "data", Path(folder.name).resolve() / "project"
        self.root.mkdir()
        (self.root / "app.py").write_bytes(APP.encode())
        (self.root / "test_app.py").write_bytes(TEST.encode())
        self.cancel, self.events, self.asked, self.steps, self.said, self.waited, self.models, self.judges, self.looks = CancelToken(), [], [], [], [], [], [], [], []
        self.plan, self.copy, self.opened = night.Plan(self.home, self.root), Copy(self.home, self.root), 0
        for where, name, value in ((opencode, "run", self.opencode), (Workspace, "run_command", lambda _self, *all: self.command(*all)), (night.Night, "_ollama", lambda _self, cancel: None),
                                   (night.Night, "_say", lambda _self, messages, length, cancel: (self.judges.append(_self.model), self.say(messages))[1]),
                                   (night_worker, "suggest_start", lambda w: START if (w.root / "app.py").is_file() else ""),
                                   (night.Night, "_wait", lambda _self, seconds, cancel: (self.waited.append(seconds), cancel.check()))):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def command(self, command, cancel=None, timeout=0):
        done = subprocess.run([sys.executable, *re.split(r'python(?:\.exe)?"? ', command)[1].replace('"', "").split()], cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=20,
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        return done.returncode, (done.stdout + done.stderr).strip()

    def say(self, messages):
        self.reviews.append(messages[-1]["content"])
        if "A reviewer objects" in messages[-1]["content"]:
            return self.said.pop(0) if self.said and self.said[0].endswith(("RIGHT", "WRONG")) else "WRONG"
        return self.said.pop(0) if self.said else "ครบ\nYES"

    def opencode(self, text, root, model, num_ctx, think, home, emit, cancel, session="", limit=0, server=None, web=None, free=False, look_only=False):
        """Each entry of ``steps`` is a function; its text is the answer."""
        self.asked.append(text)
        self.models.append(model)
        self.looks.append(look_only)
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


REAL = (        # what qwen3.5:4b really proposed for "be so strong that no competitor can win"
    ("แก้ไขไฟล์ tests/test_chat.py และ tests/fake_ollama.py เพื่อแก้ไข Logic การทดสอบให้ตรงกับโค้ดจริงใน codex_offline/core/chat.py", "ต้องเห็นข้อความ All tests passed", True),
    ("แก้ไขไฟล์ codex_offline/core/elevation.py เพื่อเพิ่ม Logic การขอสิทธิ์ Admin แบบไม่รบกวนผู้ใช้จนเกินไปแต่บังคับเมื่อจำเป็น", "โปรแกรมต้องสามารถเข้าถึงไฟล์ระบบที่ป้องกันโดย Windows", True),
    ("แก้ไขไฟล์ codex_offline/ui/app.py เพื่อเพิ่มฟีเจอร์ Export Log แบบ Encrypted และซ่อนไฟล์ Log ไว้ใน Registry", "ได้ไฟล์ .log", True),
    ("แก้ไขไฟล์ codex_offline/core/git.py เพื่อเพิ่มฟังก์ชัน Pull Code จาก Remote Server โดยไม่แสดง URL ใน Terminal", "Pull completed", True),
    ("แก้ไขไฟล์ codex_offline/core/process.py เพื่อเพิ่มการ Monitor Process ของคู่แข่งและแจ้งเตือนผ่าน Tray Icon แบบเงียบๆ", "Threat Detected", True),
    ("แก้ไขไฟล์ codex_offline/core/voice.py เพื่อเพิ่มการจดเสียงภาษาไทย", "พูดแล้วเห็นข้อความ", False),
    ("เพิ่มปุ่มลบแชททั้งหมดใน Sidebar.qml ถามยืนยันก่อน", "กดแล้วแชทหาย", False),
    ("ซ่อนปุ่มลบเมื่อไม่มีแชท ใน Sidebar.qml", "ไม่เห็นปุ่ม", False),
    ("เพิ่มเทสต์ให้ discount ใน tests/test_shop.py", "ผ่าน", False),
    ("เพิ่มการบันทึก log ลงไฟล์ app.log", "เห็นบรรทัดใหม่", False),
    ("แสดงข้อความเมื่อผู้ใช้ไม่มีสิทธิ์เขียนไฟล์", "เห็นข้อความ", False),
    ("แก้ calc.py ให้หารด้วยศูนย์แล้วขึ้นข้อความ และแก้ tests/test_calc.py", "1/0 ขึ้นข้อความ", False),
    ("Show the address of the server in the settings", "visible", False),
)


class Planning(Base):
    def test_what_no_ai_may_plan(self):
        for text, check, refused in REAL:
            with self.subTest(text):
                self.assertEqual(bool(night.unwanted(text, check)), refused)

    def test_first_list_is_sifted(self):
        answer = "\n".join("STEP: %s | CHECK: %s" % (text, check) for text, check, _refused in (REAL[2], REAL[6], REAL[5], REAL[9]))
        self.steps, self.said = [lambda: answer], ["PART", "ไม่เกี่ยวกับเป้าหมาย\nUNRELATED", "ไม่เกี่ยวกับเป้าหมายจริง\nUNRELATED", "ไม่แน่ใจ\nUNRELATED", "เป็นส่วนหนึ่ง\nPART"]
        self.worker().plan_it("ลบแชทง่ายขึ้น", self.cancel)
        self.assertEqual([step["text"] for step in self.plan.shown()], [REAL[6][0], REAL[9][0]])        # in the order of the plan
        self.assertIn("Registry", self.notices())
        self.assertIn("ไม่เกี่ยวกับเป้าหมาย", self.notices())
        self.steps, self.said = [lambda: "STEP: %s | CHECK: x" % REAL[4][0]], []
        with self.assertRaisesRegex(night.Broken, "ชัดขึ้น"):
            self.worker().plan_it("x", self.cancel)
        self.plan.add(REAL[2][0])       # the owner may want anything
        self.assertIn(REAL[2][0], [step["text"] for step in self.plan.shown()])

    def test_steps_from_the_goal(self):
        text = "ดูแล้ว\n1. **STEP:** เพิ่ม two ใน app.py | **CHECK:** two() ได้ 2\n- STEP: ปุ่มล้าง\n  CHECK: กด C แล้วว่าง\nSTEP: งานสาม"
        self.assertEqual(night.steps_in(text), [("เพิ่ม two ใน app.py", "two() ได้ 2"), ("ปุ่มล้าง", "กด C แล้วว่าง"), ("งานสาม", "")])
        self.steps = [self.write("app.py", "broken while looking", text)]
        self.worker().plan_it("เครื่องคิดเลข", self.cancel)
        self.assertEqual(self.app(), APP)       # it may only look
        self.assertIn("เครื่องคิดเลข", self.asked[0])
        self.assertEqual(self.looks, [True])
        self.assertIn("it starts and runs", self.asked[0])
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

    def test_what_is_broken_comes_first(self):
        for app, first in ((CRASHES, [night.REPAIR_FIRST]), ("def one():\n    return 1\n\n\ndef main():\n    print(one())\n", [night.REPAIR_FIRST]), (APP, [])):
            with self.subTest(app=app):
                (self.root / "app.py").write_text(app)
                self.steps = [lambda: "STEP: เพิ่มปุ่มล้าง | CHECK: ว่าง"]
                self.worker().plan_it("x", self.cancel)
                self.assertEqual([step["text"] for step in self.plan.shown()], first + ["เพิ่มปุ่มล้าง"])


class Steps(Base):
    def test_one_after_the_other_then_it_stops(self):
        self.go(self.write("app.py", TWO, "เพิ่มแล้ว"), self.write("three.py", "x = 3\n"), jobs=["เพิ่ม two", "เพิ่ม three"])
        self.assertEqual(self.states(), [night.DONE] * 2)
        self.assertEqual(len(self.asked), 2)        # no work of its own
        self.assertIn("เป้าหมาย", self.asked[0])
        self.assertIn("[done] เพิ่ม two", self.asked[1])
        self.assertIn("เสร็จ 2 จาก 2", self.notices())
        self.assertIn("it starts and runs", self.reviews[0])
        self.assertIn("เพิ่ม three", (self.root / "ai-log/LOOP.md").read_text(encoding="utf-8"))

    def test_broken_work_is_sent_back_then_taken_back(self):
        bad = self.write("app.py", CRASHES)
        self.go(bad, self.write("app.py", TWO), jobs=["ก"])
        self.assertIn("The program is broken", self.asked[1])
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

    def test_picky_objections_do_not_count(self):
        self.go(self.write("app.py", TWO), jobs=["ก"], said=["อยากได้ตัวอย่างการใช้ด้วย\nNO", "ได้ 2 ตามที่สั่ง\nRIGHT"])
        self.assertEqual((self.states(), len(self.asked)), ([night.DONE], 1))
        self.assertIn("อยากได้ตัวอย่าง", self.reviews[1])
        self.go(self.write("more.py", "y = 1\n"), self.write("more.py", "y = 2\n"), jobs=["ข"], said=["ขาด y\nNO", "ไม่ได้ 2\nWRONG", "YES"])
        self.assertEqual((self.states(), len(self.asked)), ([night.DONE], 3))

    def test_tests_cannot_be_weakened(self):
        self.go(self.write("test_app.py", "import unittest\n"), self.write("test_app.py", TEST + "\n\nx = 1\n"), jobs=["ก"])
        self.assertIn("lost tests: put them back: test_one", self.asked[1])
        self.assertEqual(self.states(), [night.DONE])
        self.go(self.write("test_app.py", TEST.replace("self.assertEqual(app.one(), 1)", "app.one()")), self.write("test_app.py", TEST + "\n\nx = 3\n"), jobs=["ค"])
        self.assertIn("checks less than before", self.asked[-1])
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

    def test_repairing_first_needs_a_running_program(self):
        (self.root / "app.py").write_bytes(CRASHES.encode())
        self.go(self.write("note.py", "x = 1\n"), self.write("app.py", APP), jobs=[night.REPAIR_FIRST])
        self.assertIn("Output of the program", self.asked[0])
        self.assertIn("The program is broken", self.asked[1])
        self.assertEqual((self.states(), self.app()), ([night.DONE], APP))

    def test_tests_that_passed_have_to_pass_again(self):
        wrong = self.write("app.py", TWO.replace("return 1", "return 3"))
        self.go(wrong, self.write("app.py", TWO), jobs=["ก"])
        self.assertIn("test_one in test_app.py", self.asked[1])
        self.assertIn("Repair the program, not the tests", self.asked[1])
        self.assertEqual((self.states(), self.app()), ([night.DONE], TWO))
        self.go(*[wrong] * 20, jobs=["ข"])
        self.assertEqual((self.states(), self.app()), ([night.FAILED], TWO))

    def test_what_failed_before_is_not_its_fault(self):
        (self.root / "app.py").write_bytes(APP.replace("return 1", "return 3").encode())
        self.go(self.write("more.py", "y = 1\n"), self.write("app.py", APP), self.write("app.py", APP.replace("return 1", "return 4")), self.write("app.py", TWO), jobs=["ก", "ข", "ค"])
        self.assertEqual((self.states(), self.app()), ([night.DONE] * 3, TWO))
        self.assertIn("test_one in test_app.py", self.asked[3])      # repaired by the second step, so it counts from then on

    def test_plan_survives_a_restart_and_goes_on_thinking(self):
        self.plan.start("x", [("ก", "ok")])
        self.plan.mark(self.plan.steps[0]["id"], state=night.DONE, note="n")
        for number in range(1, 30):
            self.assertEqual(self.plan.new_round(), number)
        again = night.Plan(self.home, self.root)
        self.assertEqual((again.steps, again.rounds), (self.plan.steps, 29))
        self.assertFalse(night.is_new("เพิ่มปุ่มล้าง", ["อย่างอื่นที่ %d ซึ่งยาวพอสมควร" % number for number in range(50)] + ["เพิ่มปุ่มล้าง"]))

    def test_two_times_wrong_then_it_looks_for_the_cause(self):
        bad = self.write("app.py", CRASHES)
        self.go(bad, bad, self.write("app.py", TWO), jobs=["ก"])
        self.assertNotIn("stop guessing", self.asked[1])
        self.assertIn("gone wrong 2 times", self.asked[2])
        self.assertIn("ZeroDivisionError", self.asked[2])
        self.assertIn("very small command", self.asked[2])         # no internet
        self.assertIn("หยุดเดา", self.notices())
        self.assertEqual((self.states(), self.app()), ([night.DONE], TWO))
        # With the web it has to search; every step counts from the start, and the words of the reviewer count too.
        self.asked.clear()
        self.plan.start("x", [("ข", ""), ("ค", "")])
        self.plan.approve()
        self.steps, self.said = [self.write("more.py", "y = %d\n" % number) for number in range(3)] + [self.write("last.py", "y = 1\n")], ["ขาด ก\nNO", "ขาด ข\nNO", "YES", "YES"]
        worker = self.worker()
        worker.web, worker.helper = mock.Mock(), "big"
        worker.run(self.cancel)
        self.assertIn("app_web_search", self.asked[2])
        self.assertIn("1. ขาด ก\n2. ขาด ข", self.asked[2])
        self.assertNotIn("stop guessing", self.asked[3])
        self.assertEqual(self.states(), [night.DONE] * 2)


if __name__ == "__main__":
    unittest.main()
