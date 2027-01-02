# ทำต่อเองแบบฟรี ด้วย AI ในเครื่อง

ไฟล์นี้สั้น ให้ AI ตัวเล็กอ่านได้ทั้งไฟล์ ส่วน `AI-OFFLINE-HANDOFF-TH.md` ยาวราว 20,000 โทเค็น เกินที่ AI ในเครื่องที่ตั้ง Context 16K อ่านไหว ให้ตัวใหญ่อ่านเท่านั้น

สถานะเมื่อ 2 มกราคม 2027

## 1. ถอยกลับไปตัวที่ใช้ได้

| อยากได้ | ใช้อันไหน |
|---|---|
| รุ่นล่าสุด ผ่านเทสต์ 201 ข้อ | `installer\Codex-AI-Offline-Setup-v0.12.17.exe` หรือหน้า Releases |
| รุ่นก่อนหน้า | `installer\Codex-AI-Offline-Setup-v0.10.0.exe` |
| โค้ดที่ผ่านเทสต์ครบ | tag `v0.12.17` |

## 2. ทำตามลำดับนี้

1. เปิดโปรแกรมจากโค้ด ดูว่าขึ้นไหม (คำสั่งข้อ 4)
2. รันเทสต์ จดชื่อไฟล์ที่ขึ้น FAILED
3. แก้ทีละไฟล์ด้วยข้อความในข้อ 3 แล้วรันเทสต์ไฟล์นั้นซ้ำ
4. ผ่านหมดแล้วลองโหมด 24 ชม. กับโปรเจกต์เล็กที่มีสำเนา ปิด "ไม่จำกัด AI" ไว้ก่อน นั่งดูสัก 30 นาที
5. ผ่านแล้วค่อย build, ติดตั้ง และเปิดทิ้งข้ามคืน

อย่าเพิ่มความสามารถใหม่จนกว่าข้อ 2 จะผ่านหมด

## 3. ข้อความสำหรับวางให้ AI

แก้เทสต์ที่ไม่ผ่าน (หนึ่งไฟล์ต่อหนึ่งแชท):

```text
เทสต์ไฟล์ tests/<ชื่อ>.py ไม่ผ่าน ข้อความที่ขึ้นคือ:
<วางข้อความ 30 บรรทัดสุดท้าย>
หาสาเหตุในโค้ดก่อน แล้วแก้ให้น้อยที่สุด ห้ามลบหรือแก้เทสต์ให้ผ่าน ห้ามแก้ไฟล์ที่ไม่เกี่ยว
เสร็จแล้วรัน: .\TDitbam-Streamer-Suite\.venv\Scripts\python.exe -X utf8 -m unittest tests.<ชื่อ>
```

งานอื่น:

```text
อ่าน docs/START-SMALL-AI-TH.md ก่อน งาน: <หนึ่งเรื่องเล็กๆ>
เปิดเฉพาะไฟล์ในตารางข้อ 5 ห้ามเดาชื่อฟังก์ชัน แก้แล้วรันเทสต์ของไฟล์นั้น ห้าม push
```

- `qwen3.5:4b` สำหรับงานเล็ก ถ้าแก้ 2 รอบไม่หาย เปลี่ยนเป็น `gemma4:12b` ถ้ายังไม่หาย ใช้ AI ฟรีบนเว็บ โดยวางเฉพาะฟังก์ชันกับข้อความที่ผิด ห้ามวางรหัสหรือข้อมูลส่วนตัว
- แชทใหม่ทุกงาน แชทยาวทำให้ตัวเล็กหลง

## 4. คำสั่ง

เปิดโปรแกรมจากโค้ด (ปิดตัวเดิมที่ข้างนาฬิกาก่อน):

```powershell
.\TDitbam-Streamer-Suite\.venv\Scripts\python.exe main.py
```

รันเทสต์ทั้งหมด:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File run_tests.ps1
```

สร้างตัวติดตั้ง:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File build_release.ps1
```

ก่อนให้ AI แก้ทุกครั้ง ให้ commit ใน GitHub Desktop ก่อน ถ้าแก้แล้วพัง กด Discard changes ที่ไฟล์นั้นได้

## 5. แก้เรื่องไหน เปิดไฟล์ไหน

| เรื่อง | โค้ด | เทสต์ |
|---|---|---|
| โหมด 24 ชม. ลำดับงาน | `codex_offline/core/night.py` | `test_night`, `test_night_trouble` |
| โหมด 24 ชม. เรียก opencode, gemma รับช่วง, หยุดเดา | `codex_offline/core/night_worker.py` | `test_night`, `test_night_helper` |
| คำสั่งที่ส่งให้โมเดล | `codex_offline/core/night_texts.py` | `test_night` |
| รายการงาน ตัวคัดแผน | `codex_offline/core/night_plan.py` | `test_night` |
| สั่ง opencode, คำสั่งที่ห้าม, ไม่จำกัด AI | `codex_offline/core/opencode.py` | `test_opencode` |
| ลบไฟล์ ปิดโปรแกรม | `codex_offline/core/tools.py`, `process.py` | `test_tools` |
| ดูเครื่อง โปรแกรมค้าง | `codex_offline/core/system.py` | `test_system` |
| แชท สร้างภาพ | `codex_offline/core/chat.py`, `images.py` | `test_chat`, `test_images` |
| ค้นเว็บ | `codex_offline/core/web.py` | `test_web` |
| ตัวกลางกับหน้าจอ | `codex_offline/ui/backend.py`, `part_app.py`, `part_project.py`, `part_chats.py`, `part_pictures.py`, `part_night.py` | `test_ui` |
| หน้าจอ คลิกขวา ปุ่มลบแชท | `codex_offline/ui/qml/components/` | `test_ui` |

ไฟล์ใหญ่ถูกแยกแล้ว ใหญ่สุดคือ `night.py` กับ `backend.py` ราว 7,000 โทเค็น

## 6. ห้าม

- ห้ามแก้ใน `TDitbam-Streamer-Suite/` เป็นคนละโปรแกรม
- ห้ามเปิด "ไม่จำกัด AI" พร้อมสิทธิ์ admin ตอนไม่ได้เฝ้า
- ห้ามใส่รหัส อีเมล หรือ IP ในโค้ด เพราะ repo เป็นสาธารณะ
