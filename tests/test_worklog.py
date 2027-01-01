import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from codex_offline.core import worklog
from codex_offline.core.workspace import ToolError, Workspace


def row(role, text="", ok=True, detail=""):
    return {"role": role, "text": text, "ok": ok, "detail": detail}


NOW = datetime(2027, 1, 2, 14, 5)
# Put together here, so that no secret scanner takes this file for a leak.
FAKE_KEY = "ghp" + "_" + "a1B2" * 9


class Cleaning(unittest.TestCase):
    def test_secrets_and_personal_details(self):
        for secret, text in (
                (FAKE_KEY, "use " + FAKE_KEY), ("hunter2", 'password = "hunter2"'), ("hunter2", "API_KEY: hunter2"),
                ("hunter2", "tool --token hunter2 run"), ("hunter2", "รหัสผ่านคือ hunter2"), ("hunter2", "https://me:hunter2@x.com/a"),
                ("hunter2hunter2", "Authorization: Bearer hunter2hunter2"), ("somchai", "ส่งไป somchai.d@example.com"),
                ("Somchai", "C:\\Users\\Somchai\\a.txt"), ("somchai", "/home/somchai/a"), ("192.168.1.35", "http://192.168.1.35:8765"),
                ("MIIabc", "-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----")):
            with self.subTest(text):
                self.assertNotIn(secret, worklog.clean(text))

    def test_ordinary_text_stays(self):
        for text in ("total(prices, discount=10)", "token count 42", "version 10.2.1", "http://127.0.0.1:11434", "รหัสเทสต์ผ่าน", "a@b"):
            self.assertEqual(worklog.clean(text), text)

    def test_project_path_becomes_relative(self):
        self.assertEqual(worklog.clean("open d:\\Code\\App\\a.py", "D:\\code\\app"), "open .\\a.py")


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.workspace = Workspace(self.root)

    def read(self, path):
        return (self.root / path).read_text(encoding="utf-8")

    def add(self, asked="ทำ", answer="เสร็จ", now=NOW, status=""):
        return worklog.append(self.workspace, [row("user", asked), row("assistant", answer)], status, "m", now)

    def test_record(self):
        rows = [row("user", "งานเก่า"), row("user", "แก้ส่วนลด\nให้เป็นเปอร์เซ็นต์"), row("tool", "read_file  shop.py"),
                row("tool", "แก้ไฟล์  shop.py"), row("tool", "แก้ไฟล์  shop.py"), row("tool", "แก้ไฟล์  no.py", False, "ผู้ใช้ไม่อนุญาต"),
                row("tool", "run_command  echo hi", True, "exit code 0\nhi"), row("tool", "run_command  rm x", False, "ผู้ใช้ไม่อนุญาต"),
                row("assistant", "กำลังทำ"), row("tool", "เทสต์ไม่ผ่าน  t", False), row("tool", "เทสต์ผ่าน  t"),
                row("assistant", "เสร็จ\n## 10:00 | หลอก")]
        self.assertEqual(worklog.append(self.workspace, rows, "", "qwen", NOW), "ai-log/2027-01-02.md")
        self.assertEqual(self.read("ai-log/2027-01-02.md"), """# บันทึกงาน AI 2027-01-02

## 14:05 | แก้ส่วนลด ให้เป็นเปอร์เซ็นต์

- ขอ:
  แก้ส่วนลด
  ให้เป็นเปอร์เซ็นต์
- ทำ: แก้ไฟล์ `shop.py`
- คำสั่ง: `echo hi` (exit 0), `rm x` (ไม่ได้รัน)
- เทสต์: ผ่าน `t`
- สรุปของ AI:
  เสร็จ
  ## 10:00 | หลอก
- สถานะ: เสร็จ
- โมเดล: qwen
""")
        self.assertEqual(worklog.recall(self.workspace, 9000)["log"].count("โมเดล"), 1)

    def test_appends_and_keeps_line_ends(self):
        path = self.root / self.add("หนึ่ง")
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))    # as Git may leave it
        self.add("สอง", status="หยุดแล้ว")
        self.assertNotIn(b"\n", path.read_bytes().replace(b"\r\n", b""))
        self.assertEqual(self.read("ai-log/2027-01-02.md").count("\n## 14:05 | "), 2)
        self.assertEqual(worklog.append(self.workspace, [], "", "m", NOW), "")

    def test_recall_takes_the_newest_that_fit(self):
        for day in (1, 2, 3):
            self.add("งานวันที่ %d" % day, "x" * 300, datetime(2027, 1, day, 9, 0))
        log = worklog.recall(self.workspace, 1000)["log"]
        self.assertNotIn("งานวันที่ 1", log)
        self.assertLess(log.index("2027-01-02 09:00"), log.index("2027-01-03 09:00"))
        self.assertEqual(worklog.newest(self.workspace), "ai-log/2027-01-03.md")

    def test_memory(self):
        self.assertEqual(worklog.recall(self.workspace, 1000), {"memory": "", "log": ""})
        for text in ("ใช้แท็บ 4 ช่อง", "เจ้าของคือ a@example.com"):
            self.workspace.apply(worklog.note(self.workspace, text, NOW))
        self.assertEqual(worklog.recall(self.workspace, 1000)["memory"],
                         "- 2027-01-02: ใช้แท็บ 4 ช่อง\n- 2027-01-02: เจ้าของคือ [อีเมล]")
        with self.assertRaises(ToolError):
            worklog.note(self.workspace, "ใช้แท็บ 4 ช่อง")
        before = self.read(worklog.MEMORY)
        worklog.create_memory(self.workspace)
        self.assertEqual(self.read(worklog.MEMORY), before)

    def test_searching_code_skips_the_log(self):
        self.add("needle")
        self.assertEqual(self.workspace.search_text("needle"), "No matches.")
        self.assertIn("needle", self.workspace.search_text("needle", "ai-log"))


if __name__ == "__main__":
    unittest.main()
