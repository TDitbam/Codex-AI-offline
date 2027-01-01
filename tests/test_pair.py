"""Two models that talk: what they say is scripted, files and tests are real."""
import unittest
from unittest import mock

from codex_offline.core import night, pair
from codex_offline.core.loop import KEPT, UNDONE
from codex_offline.core.workspace import Workspace

from .test_night import TEST
from .test_night import Base as NightBase

TWO = "def one():\n    return 1\n\n\ndef two():\n    return 2\n"


class Base(NightBase):
    def go(self, talk, *steps, jobs=()):
        """``talk``: (model, answer) in the order they must speak. The night ends with the last one."""
        self.steps, self.talk, self.prompts = list(steps) + [None] * 50, list(talk), []
        for job in jobs:
            self.queue.add(job)

        def turn(_self, model, prompt, cancel):
            self.prompts.append(prompt)
            who, answer = self.talk.pop(0)
            self.assertEqual(model, who, answer)
            if not self.talk:
                self.night.finish()
            return answer
        with mock.patch.object(pair.Pair, "_turn", turn), mock.patch.object(pair.Pair, "_say", lambda *_all: self.line):
            self.night = pair.Pair(mock.Mock(), Workspace(self.root), lambda kind, value=None: self.events.append((kind, value)), "small", 8192, "", False, "",
                                   self.queue, self.home, "large")
            self.night.run(self.cancel)
        self.assertEqual(self.talk, [])
        return self.night

    line = "PAUSE: x"


class Talking(Base):
    def test_they_discuss_do_and_judge(self):
        ran = self.go([("large", "ผมเห็นว่าไม่มี two\nJOB: app.py - เพิ่ม two - คืน 2"), ("small", "ไม่ต้องมีเทสต์เหรอ\nOBJECT"),
                       ("large", "จริงด้วย\nJOB: app.py - เพิ่ม two พร้อมเทสต์ - คืน 2"), ("small", "ได้เลย\nAGREE"),
                       ("large", "ยังไม่มีเทสต์\nFIX"), ("large", "ครบแล้ว\n**KEEP**"), ("large", "พักก่อน\nPAUSE: พอแล้ว")],
                      self.write("app.py", TWO, "เขียนเทสต์ครบแล้ว"), self.write("test_app.py", TEST + "\n    def test_two(self):\n        self.assertEqual(app.two(), 2)\n", "เพิ่มให้แล้ว"))
        self.assertEqual(ran.counts[KEPT], 1)
        self.assertIn("def two", self.app())
        self.assertIn("ไม่ต้องมีเทสต์เหรอ", self.prompts[2])        # each hears the other
        self.assertIn("พร้อมเทสต์", self.asked[0])
        self.assertIn("NONE, so no test was written", self.prompts[4])      # the app does not let a false claim stand
        self.assertIn("1 before, 2 now", self.prompts[5])
        self.assertIn("ยังไม่มีเทสต์", self.asked[1])
        again = night.Queue(self.home, self.root)
        self.assertIn("ครบแล้ว", "".join(entry["text"] for entry in again.talk))       # the next night goes on from here

    def test_the_owners_job_ends_when_the_leader_says_so(self):
        self.go([("large", "JOB: app.py - ขั้นแรก"), ("small", "AGREE"), ("large", "KEEP"), ("large", "JOB: app.py - ขั้นสอง"), ("small", "AGREE"), ("large", "KEEP"),
                 ("large", "ดูแล้วครบ\nDONE: ครบทุกข้อ")],
                self.write("app.py", TWO), self.write("more.py", "x = 1\n"), jobs=["งานใหญ่"])
        self.assertIn("งานใหญ่", self.prompts[0])
        self.assertEqual((self.states(), self.queue.jobs[0]["note"]), ([night.DONE], "ครบทุกข้อ"))

    def test_undo_and_broken_work(self):
        before = self.app()
        ran = self.go([("large", "JOB: ก"), ("small", "AGREE"), ("large", "แย่กว่าเดิม\nUNDO"), ("large", "JOB: ขขข"), ("small", "AGREE"), ("large", "PAUSE: พอ")],
                      self.write("app.py", TWO), self.write("app.py", "def one():\n    return 7\n"), self.write("app.py", "def one():\n    return 8\n"),
                      self.write("app.py", "def one():\n    return 9\n"))
        self.assertEqual((self.app(), ran.counts[UNDONE]), (before, 2))
        self.assertIn("taken back", self.prompts[3])
        self.assertIn("The tests fail", self.prompts[5])

    def test_same_step_again_is_not_done(self):
        self.go([("large", "JOB: app.py - เพิ่มฟังก์ชัน two"), ("small", "AGREE"), ("large", "KEEP"), ("large", "JOB: app.py - เพิ่มฟังก์ชัน two"), ("large", "PAUSE: หมดแล้ว")],
                self.write("app.py", TWO))
        self.assertIn("done before", self.prompts[4])

    def test_missing_last_line_is_asked_for(self):
        self.line = "JOB: app.py - เพิ่ม two"
        ran = self.go([("large", "ควรเพิ่ม two"), ("small", "AGREE"), ("large", "KEEP"), ("large", "PAUSE: พอ")], self.write("app.py", TWO))
        self.assertEqual(ran.counts[KEPT], 1)

    def test_crash_while_working(self):
        crash = lambda: ("ses", "", "ค้าง")
        self.go([("large", "JOB: ก"), ("small", "AGREE"), ("large", "JOB: ก"), ("small", "AGREE"), ("large", "KEEP"), ("large", "DONE: เสร็จ")], crash, self.write("app.py", TWO), jobs=["ก"])
        self.assertEqual((self.states(), self.queue.jobs[0]["tries"]), ([night.DONE], 1))


class Words(unittest.TestCase):
    def test_choice(self):
        words = ("JOB", "DONE", "PAUSE")
        self.assertEqual(pair.choice("พูด\n\n**JOB:** `a.py` - x\nต่อ", words), ("JOB", "a.py - x ต่อ"))
        self.assertEqual(pair.choice("JOB: a\nแต่\nDONE: ครบ", words), ("DONE", "ครบ"))
        self.assertEqual(pair.choice("no JOB here", words), ("", ""))


if __name__ == "__main__":
    unittest.main()
