# Codex AI Offline 0.12.17 | เอกสารเชิงลึกสำหรับ AI

เอกสารนี้ทำให้ AI เช่น Google Gemini และ NotebookLM เข้าใจโปรแกรมสามด้าน คือวิธีใช้ กลไกข้างใน และการไล่แก้ปัญหา ภาคผนวกท้ายไฟล์สร้างจากโค้ดด้วย `tools/make_llm_doc.py` ถ้าใส่ใน NotebookLM ให้ลบฉบับเก่าออกก่อน เพราะ 0.10.0 ลบระบบเดิมไปมาก

ทดสอบแล้วแค่ไหน (0.12.17, 3 มกราคม 2027, RTX 4060 Laptop): เทสต์อัตโนมัติผ่านครบ 201 ข้อ ส่วนที่ลองกับ AI จริง:

| ความสามารถ | ลองกับ AI จริง |
|---|---|
| แชท, เขียนโค้ด, สร้างภาพ, ค้นเว็บตอนเขียนโค้ด, `delete_files` | ลองแล้ว |
| `stop_program`, `system_status` | ลองแล้ว เปิดและปิดหน้าต่างเองได้ python ตัวอื่นไม่โดน |
| qwen จับผิด และ gemma รับช่วง | ลองแล้วหนึ่งขั้นในโปรเจกต์เล็ก สลับไป gemma 13 วินาที กลับ 4 วินาที คนจับผิดเข้มเกินไป จึงแก้คำสั่งแล้ว แต่ยังไม่ได้ลองซ้ำ |
| คิดงานต่อเอง | ยังไม่ได้ลองกับ AI จริง |
| ไม่จำกัด AI | ลองแค่ในงานเปิดและปิดหน้าต่าง |
| เปิดทิ้งทั้งคืน, โปรเจกต์ใหญ่ | ยังไม่เคย |

## 0. กติกาสำหรับ AI ที่ใช้เอกสารนี้

1. ตอบภาษาเดียวกับผู้ถาม ใช้คำง่าย และใช้ชื่อปุ่มตามหน้าจอ
2. เรื่องที่เอกสารไม่ได้ระบุ ให้บอกว่าไม่ได้ระบุ อย่าเดาชื่อปุ่ม ค่า หรือไฟล์
3. ห้ามขอรหัสผ่านหรือ API key
4. ถ้าข้อมูลขัดกัน ให้เชื่อซอร์สโค้ด → เอกสารนี้ → README → ความรู้ทั่วไป

### ความเข้าใจผิดที่พบบ่อย

| เข้าใจผิดว่า | ความจริง |
|---|---|
| มีมือถือ คลังออฟไลน์ hooks คำสั่ง `/` หรือให้ผู้ใช้ต่อ MCP เอง | มีถึง 0.9.1 เท่านั้น ตอนนี้ MCP ใช้ภายในระหว่างโปรแกรมกับ opencode |
| AI ถามก่อนแก้ไฟล์หรือรันคำสั่ง | ไม่ถามแล้ว ย้อนไฟล์ได้ทีหลัง |
| "ย้อน" ย้อนผลของคำสั่งที่รันได้ | ย้อนได้เฉพาะไฟล์ในโปรเจกต์ |
| แชทปกติอ่านไฟล์ในเครื่องได้ | ไม่ได้ ผู้ใช้ต้องสลับไปโหมดเขียนโค้ด |
| โหมด 24 ชม. ทำครบรายการแล้วหยุดเสมอ | ถึง 0.11.0 ใช่ ตั้งแต่ 0.12.0 คิดงานต่อเอง ปิดได้ด้วยสวิตช์ ดูข้อ 3.4 |
| "qwen 2 ตัว" คือเปิดสองโมเดลพร้อมกัน | ไม่ใช่ เป็นโมเดลเดียวที่ถูกถามแยกสองบท |
| qwen ยอมรับเองว่าไม่รู้แล้วเรียก gemma | ไม่ใช่ โปรแกรมนับความผิดปกติและเรียกให้ |
| ต้องมี API key หรือเน็ต | ไม่ต้อง เน็ตใช้ตอนค้นเว็บ ตรวจอัปเดต และดาวน์โหลด opencode กับตัวสร้างภาพครั้งแรก |
| ตัวติดตั้งมี Ollama โมเดล หรือ opencode มาด้วย | ไม่มี |
| กดปิดหน้าต่างแล้วโปรแกรมปิด | ไม่ โปรแกรมทำงานต่อข้างนาฬิกา ออกจริงที่เมนูคลิกขวาของไอคอน |

## 1. ภาพรวม

- ผู้ช่วย AI บน Windows 64 บิต ใช้โมเดลในเครื่องผ่าน Ollama มี 3 โหมด
- Python, PySide6 กับ Qt Quick (QML) บรรจุด้วย PyInstaller และ Inno Setup ต่อยอดจาก TDitbam Streamer Suite
- โค้ด: https://github.com/TDitbam/Codex-AI-offline

## 2. เริ่มใช้

1. ติดตั้ง Ollama แล้วโหลดโมเดล (ลองแล้ว: `qwen3.5:4b`, `gemma4:12b`)
2. เปิดโปรแกรม เลือกโหมดทางซ้าย
3. โหมดเขียนโค้ดทั้งสอง: กด **เลือกโฟลเดอร์** และกด **ดาวน์โหลด opencode** ครั้งแรก

## 3. ความสามารถ

### 3.1 แชทปกติ

- คุยได้ทุกเรื่อง แนบรูปได้ 3 รูปถ้าโมเดลดูรูปได้ แชทยาวถูกย่อเองเมื่อใกล้เต็ม Context
- ค่าเริ่มต้นใช้ `qwen3.5:4b`
- สร้างภาพ (`core/images.py`): stable-diffusion.cpp กับ Z-Image-Turbo AI เรียกเครื่องมือ `create_image` เอง ไม่เกิน 4 ภาพต่อคำถาม ขนาด 768x768, 1024x576 หรือ 576x1024 เก็บใน `Pictures\Codex AI Offline` พักโมเดลแชทก่อนวาด ใช้ราว 1 นาทีบน RTX 4060 Laptop แก้ภาพเดิมไม่ได้ ต้องเป็นโมเดลที่ใช้เครื่องมือได้

### 3.2 ค้นเว็บ

- ปุ่ม **ค้นเว็บ ▾** มีสวิตช์สองตัว: แชทปกติ (`web` ปิดไว้ตั้งแต่แรก) และสองโหมดเขียนโค้ด (`web_code` เปิดไว้ตั้งแต่แรก) ต้องเป็นโมเดลที่ใช้เครื่องมือได้
- `web_search` ถามพร้อมกัน: Mwmbl (ค้นเว็บโอเพนซอร์ส), Wikipedia ไทยหรืออังกฤษ, Hacker News ถ้าขอข่าวจะอ่านฟีดทางการของ BBC ไทย, Thai PBS, มติชน, ข่าวสด, The Standard, ประชาไท, Blognone, BBC, The Guardian, NPR, Al Jazeera, Ars Technica แล้วจัดอันดับเอง
- ไม่ต้องสมัคร ถ้าใส่ API key ฟรีของ Ollama จะค้นทั้งเว็บผ่าน ollama.com เพิ่ม คีย์เข้ารหัสด้วย Windows (DPAPI)
- ไม่ใช้ Google เพราะ API ค้นทั้งเว็บของ Google ปิดรับคนใหม่และประกาศเลิกวันที่ 1 มกราคม 2027
- `open_page` อ่านหน้าเว็บสาธารณะเป็นข้อความ ยาวแบ่งเป็นตอน เปิดได้เฉพาะที่อยู่จากผลค้น จากหน้าที่เปิดแล้ว หรือที่ผู้ใช้พิมพ์ ไม่เข้าที่อยู่ในบ้านหรือเครื่องนี้
- อ่านไม่ได้: หน้าที่ต้องล็อกอิน, เว็บที่ปฏิเสธโปรแกรม (HTTP 403), PDF, หน้าที่ต้องใช้ JavaScript
- คำค้นถูกตัดรหัสและอีเมลที่รู้จักก่อนส่ง กดลิงก์ในคำตอบเพื่อเปิดในเบราว์เซอร์ปกติ

### 3.3 เขียนโค้ด

- หนึ่งข้อความคือหนึ่งงานของ opencode รุ่น 2.7.0 (เก็บที่ `%USERPROFILE%\Codex-AI-models` ตรวจ SHA-256) แชทเดียวกันจำงานก่อนหน้าได้
- โปรแกรมเปิด Ollama แยกให้ opencode ด้วย Context 16K ถึง 32K เพราะค่าเริ่มต้นของ Ollama ใหญ่จนล้นการ์ดจอ
- `core/tools.py` เปิดเซิร์ฟเวอร์ MCP ในเครื่องให้ opencode ระหว่างทำงาน มี `delete_files`, `stop_program` และ `system_status` เสมอ และ `web_search` กับ `open_page` เมื่อเปิดค้นเว็บ ไฟล์ที่ลบย้ายไป `%APPDATA%\Codex-AI-offline\opencode\deleted` เก็บ 30 วัน
- `run_command` (`core/shells.py`) ให้ AI เลือก shell ได้: PowerShell, CMD และ PowerShell 7 ถ้ามี รอได้ถึง 30 นาที หรือเปิดทิ้งเบื้องหลัง เปิดไม่จำกัด AI ใช้ได้เกือบทุกคำสั่ง ปิดไว้จะห้ามลบ เปลี่ยน Git ต่อเน็ต และออกนอกโปรเจกต์เหมือนเดิม `taskkill` และ `Stop-Process` ถูกแปลงเป็น `stop_program` จึงไม่ปิดตัวเอง ไม่รองรับ WSL
- `run_tests`, `program_window`, `find_command` (`core/trying.py`, ตั้งแต่ 0.12.15): AI รันเทสต์เอง, ดู กด และพิมพ์ในหน้าต่างที่งานนั้นเปิดเอง (Qt/QML ได้ tkinter และ Windows Forms ไม่บอกปุ่ม), หาคำสั่งในเครื่องโดยไม่รันคำสั่งนั้น
- โมเดล cloud (ตั้งแต่ 0.12.12, ปิดไว้ตั้งแต่แรก): สวิตช์ในตั้งค่า ใช้เฉพาะโมเดลฟรีของ opencode กับสองโหมดเขียนโค้ด ไฟล์ที่ AI อ่านออกจากเครื่อง ไม่รู้โควตา แชทปกติใช้ Ollama ในเครื่องเสมอ
- ค้นเว็บ (ตั้งแต่ 0.12.17, `core/web.py`): `web_search` รับคำค้นและคำอังกฤษ (`english`) ค้นทั้งสองภาษา แล้วแนบข้อความเต็มของหน้าที่ดีที่สุดสูงสุด 3 หน้า (`_read`, `best_of`) หน้ายาวเลือกส่วนที่ตรงคำถาม เก็บหน้าไว้ 1 ชั่วโมง
- ในแชท (`core/chat.py`): หลังค้นแล้วโมเดลที่คิดได้จะคิดก่อนตอบเสมอ ลิงก์ที่ไม่ได้มาจากการค้น หน้าเว็บ หรือผู้ใช้ ถูกส่งกลับให้ค้นจริงหนึ่งครั้ง แล้วตัดออก (`invented`, `without_links`) โหมดเขียนโค้ดยังไม่มีด่านลิงก์นี้
- โมเดลในเครื่อง: เลือก `qwen3.5:9b` ก่อน แล้ว `qwen3.5:4b` เว้นแต่เจ้าของเลือกเอง
- `system_status` (`core/system.py`) ให้ AI ดูโปรแกรมที่เปิดอยู่ ตัวที่ค้าง (หน้าต่างไม่ตอบสนอง) CPU แรม การ์ดจอ NVIDIA ดิสก์ และ Service ดูได้อย่างเดียว ไม่ส่งชื่อหน้าต่างให้ AI `stop_program` ปิดโปรเซสของ Windows ไม่ได้ทุกกรณี
- สวิตช์ **ไม่จำกัด AI** (`free` ปิดไว้ตั้งแต่แรก อยู่ในหน้าตั้งค่า) ตัดข้อห้ามข้อถัดไปและพร็อกซีตายออก ยกเว้น `taskkill`, `Stop-Process` และ `kill` ที่ยังให้ใช้ `stop_program` แทน เพราะการปิดตามชื่อเคยปิด Codex AI ไปด้วย (เปิดไม่จำกัดแล้วปิดโปรแกรมอื่นได้ด้วยเลข PID) การตรวจงาน การย้อนไฟล์ในโปรเจกต์ และการรันเทสต์ยังทำงาน
- ห้าม opencode: ใช้คำสั่งลบ เปลี่ยน Git ออกนอกโปรเจกต์ และต่อเน็ต (พร็อกซีตาย) กฎดูจากข้อความคำสั่ง จึงกันโปรแกรมที่ AI เขียนเองไม่ได้ทั้งหมด
- โปรแกรมเทียบไฟล์ก่อนและหลัง จึงมีปุ่ม **ย้อนงานล่าสุด** แม้กดหยุดกลางงาน ไฟล์ที่ผู้ใช้แก้ต่อแล้วจะไม่ถูกทับ
- จบงานแล้วตรวจไวยากรณ์และชื่อที่หายใน Python และ JSON

### 3.4 เขียนโค้ด 24 ชม. (ทดลอง)

- **1. แตกงาน** ต้องมีเป้าหมาย AI อ่านโปรเจกต์และเขียน 1 ถึง 8 ขั้น พร้อมวิธีเช็ก ของเดิมพังจะมีขั้นซ่อมนำหน้า
- แผนที่ AI คิดถูกคัดก่อนถึงเจ้าของ: โปรแกรมตัดงานที่ซ่อนข้อมูลจากผู้ใช้ เขียน Registry แอบดูโปรแกรมอื่น บังคับสิทธิ์ หรือแก้แค่เทสต์ที่ผ่านอยู่ (`unwanted`) แล้วคนค้านตัดงานนอกเป้าหมาย ข้อที่ตัดแสดงพร้อมเหตุผล เจ้าของเพิ่มกลับเองได้ (หลัง 0.12.2)
- **2. เริ่มทำ** ทำทีละขั้น แต่ละขั้น: opencode ลงมือ → โปรแกรมตรวจโค้ด ดูว่าเทสต์เดิมไม่หาย ลองเปิดโปรแกรม 8 วินาที และรันเทสต์ Python (ตั้งแต่ 0.12.11) ข้อที่เคยผ่านแล้วตกนับเป็นพัง ข้อที่ตกอยู่ก่อนไม่นับ → AI ตรวจทานว่าตรงกับขั้นไหม
- ถ้าไม่มีตัวช่วย: ไม่ผ่านส่งกลับไปแก้ไม่เกิน 3 รอบ ยังไม่ผ่านย้อนทั้งขั้น ลองใหม่อีกครั้ง แล้วข้าม ถ้ามีตัวช่วย ดู "ใครทำอะไร"
- Ollama ล่มจะรอแล้วลองใหม่ ไม่นับเป็นความผิดของขั้นนั้น
- ไฟล์ทดลองที่ไม่มีใครใช้ถูกลบก่อนจบขั้น
- ใช้ Git: ตั้งแต่ 0.12.8 AI ทำบน branch ที่เจ้าของใช้อยู่ (ปกติคือ `main`) ขั้นละ commit ขึ้นต้นว่า `AI:` มี tag `before-ai-...` ก่อนเริ่ม ย้อนได้ที่ (ตั้งแต่ 0.12.9) ตัวเลือก > ย้อนงานทั้งหมด มีคำเตือนและรอ 3 วินาทีก่อนกดยืนยันได้ การย้อน (`git.go_back`) เป็น commit ใหม่ และทำ tag `before-undo-...` ก่อนย้อน จึงไม่มีประวัติหาย งานของ AI ไม่ถูก push งานของเจ้าของที่ค้างอยู่โปรแกรม commit ให้เองก่อนเริ่ม (หลัง 0.12.0) ยกเว้นไฟล์ที่น่าจะมีรหัส เช่น `.env` ซึ่งจะหยุดและบอกชื่อไฟล์ มีสวิตช์ push งานของเจ้าของขึ้น GitHub ก่อนเริ่ม (`push_first` ปิดไว้ตั้งแต่แรก) ไม่ใช้ Git: แก้ในไฟล์เลย
- ขั้นที่ผ่านเก็บสำเนาที่ `%APPDATA%\Codex-AI-offline\copies` ถ้าโปรแกรมหรือเครื่องดับกลางขั้น กดเริ่มใหม่จะย้อนไปที่สำเนา ของที่ค้างย้ายไปเก็บข้างกัน
- **หยุดหลังขั้นนี้** ทำขั้นที่ค้างให้จบก่อน **หยุดทันที** ย้อนขั้นที่ค้าง
- ผลทุกขั้นอยู่ที่ `ai-log/LOOP.md`

#### ใครทำอะไร

| บท | โมเดล | หน้าที่ |
|---|---|---|
| คนเขียน | `qwen3.5:4b` | อ่านโค้ด แก้ไฟล์ รันคำสั่ง ผ่าน opencode |
| คนจับผิด | `qwen3.5:4b` บทคุยแยก | ดูว่าคนเขียนมั่วไหม จากโค้ดที่เปลี่ยน คำสั่งที่รัน (และคำสั่งไหนพลาด) และคำพูดของคนเขียน |
| ตัวช่วย | `gemma4:12b` ถ้ามีในเครื่อง | ผิดปกติครบ 3 รอบในขั้นเดียว เริ่มขั้นนั้นใหม่จากสภาพที่ดี ทำทั้งเขียนและตรวจจนจบ แล้วกลับไปใช้ qwen |

- **ผิดซ้ำ 2 รอบในขั้นเดียว** AI ถูกสั่งให้หยุดเดา: อ่านโค้ดตรงที่ผิด ค้นเว็บด้วยข้อความ error (ถ้าเปิดค้นเว็บ) บอกสาเหตุ แล้วแก้ด้วยวิธีใหม่ ยังผิดรอบที่ 3 จึงเรียกตัวช่วย
- นับเป็นผิดปกติ: เปิดโปรแกรมไม่ได้หรือโค้ดพัง, คนจับผิดบอกไม่ผ่าน, บอกว่าทำแล้วแต่ไม่ได้แก้ไฟล์, บอกว่ามีอยู่แล้วแต่ตรวจแล้วไม่จริง, opencode ค้างหรือพัง
- เรียกตัวช่วยก่อนครบ 3 รอบได้ เมื่อคำสั่งเดิมพลาดซ้ำ 3 ครั้งในการทำงานรอบเดียว หรือเมื่อขั้นนั้นกำลังจะถูกข้าม
- ตัวช่วยทำไม่ได้ ขั้นนั้นถูกย้อนและบันทึกว่าไม่สำเร็จ ตัวช่วยเปิดไม่ได้ 2 ครั้ง จะเลิกเรียกจนจบรอบนั้น
- เลือกหรือปิดตัวช่วยที่ช่อง **ผิดปกติครบ 3 รอบ ให้ตัวนี้รับช่วง** การ์ดจอ 8 GB ใส่ทีละตัว จึงต้องรอโหลดตอนสลับ วัดได้ 13 วินาทีไป gemma และ 4 วินาทีกลับ
- ข้อจำกัด: คนเขียนกับคนจับผิดเป็นโมเดลเดียวกัน จึงเข้าใจผิดเรื่องเดียวกันได้ การเปิดโปรแกรมจริงเชื่อได้มากกว่าความเห็นของ AI ด่านรันเทสต์จับของเดิมที่เสียได้เท่าที่โปรเจกต์มีเทสต์ โปรเจกต์ที่ไม่มีเทสต์ยังพลาดแบบเงียบๆ ได้

#### คิดงานต่อเอง

- สวิตช์ **ทำครบแล้วให้ AI คิดงานต่อเอง จนกว่าจะกดหยุด** (`go_on`) เปิดไว้ตั้งแต่แรก เปลี่ยนระหว่างทำได้
- ครบรายการแล้ว AI อ่านโค้ดและเสนอไม่เกิน 5 ข้อ โปรแกรมตัดข้อที่ซ้ำของเดิม คนค้านตัดข้อที่ไม่จำเป็นและเรียงลำดับ แล้วทำต่อ ข้อพวกนี้มีป้าย **[AI คิดเอง]**
- แต่ละรอบมองคนละเรื่องวนไป: สิ่งที่ยังขาดจากเป้าหมาย, จุดผิด, ความสามารถที่ขาดที่สุด, โค้ดที่พังง่าย, จุดที่ใช้ยากหรือช้า
- 3 รอบติดกันไม่ได้ข้อใหม่ ให้ตัวช่วยคิดแทนหนึ่งรอบ 10 รอบติดกันไม่มีงานไหนถูกเก็บ จึงหยุดเอง
- รายการเก็บได้ 40 ขั้น เต็มแล้วขั้นเก่าที่จบแล้วออกจากหน้าจอ แต่ยังจำไว้กันทำซ้ำ

### 3.5 โปรเจกต์ บันทึกงาน และไฟล์กติกา

- ปุ่ม **โปรเจกต์** สร้าง `CODEX.md` และเปิดปิดบันทึกงานใน `ai-log` โหมดเขียนโค้ดจดทุกงาน ปิดรหัสและอีเมลที่รู้จักก่อน ต้องอ่านทวนก่อนเผยแพร่

### 3.6 คลิกขวา

- แชท: เปิด คัดลอกชื่อ ลบถาวร (ไม่ถามซ้ำ) | ไฟล์: เปิด แสดงใน File Explorer คัดลอกที่อยู่ | ข้อความ: คัดลอกที่เลือกหรือทั้งหมด | ภาพที่ AI วาด: เปิด คัดลอกภาพ แสดงใน File Explorer | ช่องพิมพ์: ตัด คัดลอก วาง เลือกทั้งหมด

### 3.7 ตั้งค่า

- **ขนาดตัวหนังสือและปุ่ม** (`ui_scale`): ปกติปรับตามขนาดหน้าต่าง เลือก 85% ถึง 200% เองได้ หน้าต่างแคบ แถบซ้ายจะซ่อน กดปุ่ม ≡ เพื่อเปิด ตัวเลือกของโหมด 24 ชม. อยู่ในปุ่ม **ตัวเลือก ▾**
- เวอร์ชันและตรวจอัปเดต (ไม่ดาวน์โหลดหรือติดตั้งเอง), ที่อยู่ Ollama (เฉพาะเครื่องนี้), Context, ไอคอนข้างนาฬิกา, เสียงแจ้งเตือน System TTS, คีย์ลัด 5 คำสั่ง, สิทธิ์ admin และไม่จำกัด AI
- ส่งเสียงแจ้งเตือนเข้าไมค์ต้องติดตั้ง VB-CABLE เองจาก vb-cable.com

## 4. กลไกข้างใน

```text
QML (ui/qml)              หน้าจอ อ่าน Backend.state เรียก Slot
ui/backend.py             ประกอบจาก part_app, part_project, part_chats, part_pictures, part_night สถานะทั้งหมด อยู่บนเธรดหน้าจอ เธรดทำงานส่งเหตุการณ์กลับผ่านคิว
core/chat.py              แชทปกติ → core/ollama.py
core/opencode.py          หนึ่งงานของ opencode
core/tools.py             เครื่องมือที่ให้ opencode ใช้ (MCP ในเครื่อง มีรหัสผ่านสุ่มต่องาน)
core/night.py             ลำดับงานทั้งคืน → night_worker (opencode โมเดล), night_plan (รายการ), night_checks (ข้อเท็จจริง), night_texts (คำสั่งถึงโมเดล)
core/images.py            สร้างภาพ → stable-diffusion.cpp
core/workspace.py         ไฟล์ การย้อน และคำสั่ง
```

- `Workspace.snapshot` ก่อนและ `adopt` หลัง opencode ทำงาน ทำให้ย้อนได้
- path ทุกตัวผ่าน `Workspace.resolve` ออกนอกโปรเจกต์และเขียนใน `.git` ไม่ได้
- ต่อได้เฉพาะ Ollama ที่ loopback และ QML ใช้เครือข่ายไม่ได้
- ข้อมูลผู้ใช้: `%APPDATA%\Codex-AI-offline` (`settings.json`, `sessions`, `plans`, `copies`, `images`, `app.log`)

## 5. ไล่ปัญหา

| อาการ | ดูอะไร |
|---|---|
| ติดต่อ Ollama ไม่ได้ | กด **เปิด Ollama** ที่แถบบน หรือ **เช็กอีกครั้ง** ในหน้าตั้งค่า |
| ไม่มีโมเดลให้เลือก | ยังไม่ได้โหลด หรือโมเดลใช้เครื่องมือไม่ได้ (โหมดเขียนโค้ด) โมเดล cloud ของ Ollama ถูกซ่อน `qwen2.5-coder` ไม่แสดงในโหมดเขียนโค้ด |
| เริ่มโหมด 24 ชม. ไม่ได้ | มีไฟล์ที่อาจมีรหัสยังไม่ได้ commit, Git กำลังรวมงานค้าง หรือมีไฟล์เปิดแก้ค้าง ข้อความสีส้มบอกสาเหตุ |
| บอกว่าโปรแกรมพังทั้งที่ปกติ | ใส่คำสั่งในช่อง "เปิดโปรแกรมด้วย" |
| ย้อนไฟล์ไม่ได้ | ไฟล์ถูกแก้หลังจาก AI แก้ โปรแกรมจึงไม่ทับ |
| ขึ้น `Permission denied: shell` | โปรแกรมห้ามคำสั่งนั้น กดที่แถวเพื่อดู AI มักไปต่อเองได้ ถ้าต้องใช้คำสั่งนั้นจริง เปิดไม่จำกัด AI หลังสำรองไฟล์สำคัญ |
| แชทบอกว่าสร้างภาพไม่ได้ | กดปุ่ม **สร้างภาพ** ดูว่าดาวน์โหลดแล้วหรือยัง และใช้โมเดลที่ใช้เครื่องมือได้ |
| โหมด 24 ชม. ดับเองกลางงาน | ก่อนแก้ AI เคยสั่ง `taskkill` ปิด `python.exe` ทุกตัว รวมตัวโปรแกรมที่เปิดจากโค้ด โค้ดล่าสุดห้ามแล้ว |
| ไฟล์ที่ AI ลบหายไป | กด **ย้อนงานล่าสุด** หรือดูใน `%APPDATA%\Codex-AI-offline\opencode\deleted` (เก็บ 30 วัน เฉพาะที่ลบด้วยเครื่องมือของโปรแกรม) |
| gemma ไม่ถูกเรียก | ดูช่องตัวช่วยในโหมด 24 ชม. ต้องมีโมเดลในเครื่อง และต้องไม่ใช่โมเดลหลัก |
| ช้ามาก | ใช้โมเดลเล็กลง หรือลด Context |
| หาหน้าต่างไม่เจอ | คลิกไอคอนข้างนาฬิกา หรือเปิดโปรแกรมซ้ำ |
| หน้าจอผิดปกติ | เปิดด้วย `--graphics=software` |
| อื่น ๆ | ดู `app.log` |

## 6. สร้างและทดสอบ

- เทสต์: `run_tests.ps1` ไม่ต้องมีโมเดล
- สร้าง: `build_release.ps1` ได้ `dist\CodexAIOffline` และตัวติดตั้งใน `installer\` เลขรุ่นอยู่ที่ `codex_offline/__init__.py`
- โฟลเดอร์ข้อมูลใหม่ต้องเพิ่มใน `datas` ของ `build_exe.spec` และไฟล์ QML ใหม่ต้องเพิ่มใน `qmldir`
- ตัวติดตั้งปิดโปรแกรมที่เปิดอยู่เอง และยังไม่มีลายเซ็นดิจิทัล

## 7. กติกาเมื่อแก้โค้ด

1. แก้ให้น้อยที่สุด และเพิ่มเทสต์ให้พฤติกรรมใหม่
2. ห้ามแตะหน้าจอจากเธรดทำงาน ให้ส่งเหตุการณ์ผ่าน `Backend._post`
3. ไม่เพิ่มการต่อเน็ตที่ผู้ใช้ไม่ได้กดหรือเปิดเอง ยกเว้นค้นเว็บในโหมดเขียนโค้ดที่เปิดไว้ตั้งแต่แรก ตามที่เจ้าของสั่ง
4. อย่าเชื่อคำของโมเดลว่าเสร็จ ให้โปรแกรมตรวจเอง
5. ห้ามใส่รหัส อีเมล หรือ IP จริงในโค้ดและเอกสาร

<!-- ภาคผนวกข้างล่างสร้างโดย tools/make_llm_doc.py อย่าแก้ด้วยมือ -->

## ภาคผนวก ก. เครื่องมือที่โปรแกรมให้ AI

| ชื่อ | โหมด | พารามิเตอร์ | คำอธิบายที่โมเดลเห็น |
|---|---|---|---|
| `web_search` | ทุกโหมด เมื่อเปิดค้นเว็บ | query, english, news | Search the internet. Returns the text of the best pages, and titles and addresses of more; read on with open_page. |
| `open_page` | ทุกโหมด เมื่อเปิดค้นเว็บ | url, part | Read a web page from the search results, from another page or from the user. |
| `create_image` | แชทปกติ | prompt, shape | Make a new picture and show it to the user. Not for sexual pictures or for fakes of real people. |
| `delete_files` | เขียนโค้ด | paths | Delete files or folders of the project. Commands such as del, rm and Remove-Item are refused, so use this. |
| `stop_program` | เขียนโค้ด | program | End a program that you started, for example a window that stays open. Commands such as taskkill and Stop-Process are refused, so use this. Without a name it lists what runs. |
| `system_status` | เขียนโค้ด | about, name | Look at this PC: running programs with their load, which of them hang, processor, memory, graphics card, disk, or the services of Windows. It changes nothing. |
| `run_command` | เขียนโค้ด | shell, command, seconds, background | Run a command in the shell you name: powershell, cmd (batch commands, dir, &&) or pwsh (PowerShell 7). It starts in the project folder and gives back the exit code and the output. |

## ภาคผนวก ข. ค่าเริ่มต้นใน settings.json

| คีย์ | ค่า |
|---|---|
| `url` | `"http://127.0.0.1:11434"` |
| `mode` | `"chat"` |
| `model` | `""` |
| `model_code` | `""` |
| `model_night` | `""` |
| `helper` | `""` |
| `num_ctx` | `16384` |
| `think` | `false` |
| `run_as_admin` | `false` |
| `tts_off` | `[]` |
| `tts_mic` | `[]` |
| `starts` | `{}` |
| `log_off` | `[]` |
| `workspace` | `""` |
| `web` | `false` |
| `web_code` | `true` |
| `free` | `false` |
| `cloud` | `false` |
| `cloud_model` | `""` |
| `go_on` | `true` |
| `push_first` | `false` |
| `web_key` | `""` |
| `update_auto` | `false` |
| `update_last` | `""` |
| `ui_scale` | `0` |
| `to_tray` | `true` |
| `notify` | `true` |
| `keys` | `{}` |

## ภาคผนวก ค. ประโยคของ System TTS

| ระบบ | คีย์ | ประโยค |
|---|---|---|
| งานของ AI | `work_done` | เอไอทำงานเสร็จแล้ว |
| งานของ AI | `work_error` | เอไอทำงานมีปัญหา |
| Ollama | `ollama_ready` | โอลลามาพร้อมใช้งานแล้ว |
| Ollama | `ollama_lost` | ติดต่อโอลลามาไม่ได้ |
| ตัวโปรแกรม | `app_ready` | โปรแกรมช่วยเขียนโค้ดพร้อมใช้งาน |
| ตัวโปรแกรม | `app_admin` | เปิดโปรแกรมด้วยสิทธิ์ผู้ดูแลระบบแล้ว |
| ตัวโปรแกรม | `app_refused` | ไม่ได้รับสิทธิ์ผู้ดูแลระบบ |

## ภาคผนวก ง. ไฟล์โค้ด

| ไฟล์ | คำอธิบายในโค้ด | คลาสและฟังก์ชัน |
|---|---|---|
| `codex_offline/__init__.py` | Codex AI Offline: a coding assistant that runs on local Ollama models. |  |
| `codex_offline/core/chat.py` | The ordinary chat: question -> model -> answer, with web search when the user turned it on, and pictures. | tool_of, size_of, fit, with_images, arguments_of, written_call, without_links, Chat |
| `codex_offline/core/check.py` | Finds what a change broke, without running any code: syntax, unknown names, and names other files still use. | Module, new_problems |
| `codex_offline/core/copies.py` | The last good state of a project, kept outside of it, so that half finished work can be taken back. | Copy |
| `codex_offline/core/download.py` | Downloads one large file, only when the user pressed a button. Fixed address, checked with SHA-256. | program_folder, fetch |
| `codex_offline/core/elevation.py` | Running the app with administrator rights. Windows asks the user (UAC), not us. | is_admin, command, start_as_admin |
| `codex_offline/core/git.py` | Git for the project. The AI works on the branch of the owner, every good step is a commit that begins with "AI: ". | find_git, environment, put_away, push, to_main, start, backups, go_back, place, current_branch, commit |
| `codex_offline/core/history.py` | บันทึกประวัติการทำงานทั้งหมดเข้า SQLite ใน codex_offline/core/history.py | create_database, insert_work_log, insert_summary, get_work_by_task, get_recent_logs, get_statistics, close_database |
| `codex_offline/core/hotkeys.py` | Keyboard keys that work in every program (RegisterHotKey). From Streamer Suite. | tidy, problem, codes, key_name, HotkeyListener |
| `codex_offline/core/images.py` | Making pictures on this PC with stable-diffusion.cpp and the Z-Image-Turbo model. | engine_folder, engine, missing, ready, need, download, draw, new_name |
| `codex_offline/core/night.py` | The mode for 24 hours: the owner says what they want, agrees to a list of steps, and opencode does one after the other. | Night, keep_awake |
| `codex_offline/core/night_checks.py` | Facts about the work of the night that need no AI: does the program start, do its tests pass, were tests weakened, what is scrap. | try_start, test_files, run_tests, weakened, scratch |
| `codex_offline/core/night_plan.py` | The goal and the steps of the night on disk, and reading what the models write about steps. | Plan, steps_in, is_new, unwanted, verdict |
| `codex_offline/core/night_texts.py` | What the night says to the models. Only words; who says them when is in night.py. |  |
| `codex_offline/core/night_worker.py` | The tools of the night: opencode, the models, looking at the program, and taking work back. | Broken, Stumbled, Stuck, Worker |
| `codex_offline/core/ollama.py` | Small Ollama client (standard library only), based on Streamer Suite's core/local_ai.py. | OllamaError, OllamaUnavailable, Cancelled, CancelToken, parse_url, is_cloud, OllamaClient |
| `codex_offline/core/opencode.py` | Lets opencode (https://opencode.ai, MIT) do a whole job by itself, with a model of Ollama on this PC. | Unready, folder, program, download, is_cloud, cloud_models, Cloud, config, Server, row, run |
| `codex_offline/core/process.py` | Starting other programs from the packaged EXE. | clean_env, popen, Group |
| `codex_offline/core/project.py` | What a project tells the AI: its rules file, and a guess of how it is started. | python_of, is_itself, about_itself, rules_file, create_rules, suggest_start |
| `codex_offline/core/shells.py` | Running a command for the AI in any shell of Windows: PowerShell, cmd and PowerShell 7. | decode, refusal, arguments, Runner |
| `codex_offline/core/single.py` | One running copy for each data folder: a second start only brings the first window back. | Single |
| `codex_offline/core/store.py` | Settings and saved chats: JSON files in %APPDATA%\Codex-AI-offline. | data_dir, Store, new_session |
| `codex_offline/core/system.py` | What runs on this PC and how busy it is, for the AI that writes code. It only looks; nothing is changed here. | programs, services, machine, table, is_windows |
| `codex_offline/core/tools.py` | What the app lends opencode while it works: a small MCP server on this PC only. | Deleter, Stopper, ToolServer |
| `codex_offline/core/trying.py` | Tools with which the AI tries its own work: run the tests, use a window of the program, find the right command. | Trier |
| `codex_offline/core/update.py` | Asks GitHub whether a newer version was released. It never downloads or installs anything. | number, newest, is_newer, format_diff |
| `codex_offline/core/verify_db.py` | Verify the history database exists and show its contents |  |
| `codex_offline/core/voice.py` | System TTS: short spoken notices, so the user need not watch the window. | find_cable, play, Voice |
| `codex_offline/core/web.py` | Our own web search: asks several open sources at once and ranks the answers, without an account. | public_address, fetch, decode, readable, mwmbl, wikipedia, hackernews, shorter, patiently, stackoverflow, microsoft, answers_of, topic, news, ollama, words_of, pieces_of, likeness, part_of, best_of, rank, Web, lock_key, unlock_key |
| `codex_offline/core/worklog.py` | The project's work log: ai-log/2027-01-02.md, one record per task, written by the app and not by the model. | clean, record, today, append, newest |
| `codex_offline/core/workspace.py` | The project folder: its files, what the AI changed in them, and running commands there. | ToolError, TextFile, Change, decode, Workspace |
| `codex_offline/ui/app.py` | Starts Qt Quick and shows the window. | OfflineNetwork, setup_logging, create, self_test, check_itself, say, somebody_there, replace_other, tidy_copies, hand_over, main |
| `codex_offline/ui/backend.py` | Everything QML talks to: the three modes, project files, editor, settings. | Backend |
| `codex_offline/ui/common.py` | Names that the parts of the backend share. |  |
| `codex_offline/ui/models.py` | List model for QML views, based on Streamer Suite's gui/qt/models.py. | RowsModel |
| `codex_offline/ui/part_app.py` | Backend: the icon beside the clock, keys, updates, spoken notices, rights and the download of opencode. | AppPart |
| `codex_offline/ui/part_chats.py` | Backend: saved chats, and pictures for a question. | ChatPart |
| `codex_offline/ui/part_night.py` | Backend: the mode for 24 hours; the work itself is in core/night.py. | NightPart |
| `codex_offline/ui/part_pictures.py` | Backend: pictures that the AI makes, and its download. | PicturePart |
| `codex_offline/ui/part_project.py` | Backend: the three modes, the project folder, its files and the editor. | ProjectPart |
| `codex_offline/ui/text.py` | Chat text for QML: split into prose and code, and colour code. | safe_markdown, segments, Highlighter |
| `codex_offline/ui/tray.py` | The icon beside the clock, like the one of Streamer Suite: the app goes on working while its window is hidden. | Tray |
