"""The night: the larger helper that takes over, and ideas of its own. Everything is replaced as in test_night."""
import unittest
from unittest import mock

from codex_offline.core import night, opencode
from codex_offline.core.ollama import OllamaError

from .test_night import APP, TWO
from .test_night import Base as NightBase


class Helper(NightBase):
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


class ThinkingOn(NightBase):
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

    def test_harmful_ideas_are_left_out(self):
        self.go(self.write("app.py", TWO), self.think("ซ่อนไฟล์ log ไว้ใน Registry", "บันทึกประวัติการคำนวณ"), self.stop_after(self.write("three.py", "x = 3\n")), jobs=["เพิ่ม two"], go_on=True)
        self.assertEqual([step["text"] for step in self.plan.shown()], ["เพิ่ม two", "บันทึกประวัติการคำนวณ"])

    def test_likeness(self):
        self.assertFalse(night.is_new("เพิ่มปุ่มล้างหน้าจอ ใน app.py", ["เพิ่มปุ่มล้างหน้าจอใน app.py"]))
        self.assertTrue(night.is_new("บันทึกประวัติลงไฟล์", ["เพิ่มปุ่มล้างหน้าจอใน app.py"]))


if __name__ == "__main__":
    unittest.main()
