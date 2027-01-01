# Codex AI Offline 0.4.0 | เอกสารเชิงลึกสำหรับ AI

เอกสารนี้ทำให้ AI เช่น Google Gemini และ NotebookLM เข้าใจโปรแกรมสามด้าน คือวิธีใช้ กลไกข้างใน และการไล่แก้ปัญหา ภาคผนวกท้ายไฟล์สร้างจากโค้ดด้วย `tools/make_llm_doc.py` ถ้าใส่ใน NotebookLM ให้ลบฉบับเก่าออกก่อน

**อ่านตามงาน**: ถามวิธีใช้ → ข้อ 1–3 | มีปัญหา → ข้อ 5 | แก้โค้ด → ข้อ 4, 6, 7 | หาชื่อคำสั่งหรือค่า → ภาคผนวก

## 0. กติกาสำหรับ AI ที่ใช้เอกสารนี้

1. ตอบภาษาเดียวกับผู้ถาม ใช้คำง่าย และใช้ชื่อปุ่มตามหน้าจอ
2. เรื่องที่เอกสารไม่ได้ระบุ ให้บอกว่าไม่ได้ระบุ อย่าเดาชื่อปุ่ม ค่า หรือไฟล์
3. ถ้าเสนอความสามารถที่ยังไม่มี ให้บอกว่าเป็นข้อเสนอ รายการที่ยังไม่มีอยู่ใน `docs/FEATURES-TH.md`
4. ห้ามขอรหัสจับคู่มือถือ รหัสผ่าน หรือ API key
5. ถ้าข้อมูลขัดกัน ให้เชื่อซอร์สโค้ด → เอกสารนี้ → README → ความรู้ทั่วไป

### ความเข้าใจผิดที่พบบ่อย

| เข้าใจผิดว่า | ความจริง |
|---|---|
| ต้องมี API key หรือเน็ต | ไม่ต้อง ใช้ Ollama ในเครื่อง และไม่แสดงโมเดลแบบ cloud |
| ตัวติดตั้งมีโมเดลมาด้วย | ไม่มี ต้องลง Ollama และโมเดลเอง |
| เปิด "แก้ไฟล์โดยไม่ต้องถาม" แล้วคำสั่งรันเองด้วย | ไม่ คำสั่งยังถามทุกครั้ง ยกเว้นรันเทสต์ซ้ำในงานเดียวกัน |
| โหมด "วางแผนอย่างเดียว" แก้ไฟล์ได้ถ้ากดอนุญาต | ไม่ได้เลย ต้องปิดสวิตช์ก่อน |
| "ย้อน" ย้อนผลของคำสั่งที่รันได้ | ย้อนได้เฉพาะไฟล์ที่ AI แก้ผ่านเครื่องมือแก้ไฟล์ |
| ย้อนได้ตลอด | ได้จนกว่าจะปิดโปรแกรมหรือเปลี่ยนโฟลเดอร์ |
| `/commit` จะ commit ให้ | แค่ร่างข้อความ |
| `ai-log` ปลอดภัยพอให้อัปโหลดได้เลย | ปิดข้อมูลลับได้เฉพาะรูปแบบที่รู้จัก ต้องอ่านทวนก่อน |
| ใช้มือถือสั่งงานจากนอกบ้านได้ | ไม่ได้ รับเฉพาะเครือข่ายส่วนตัว |
| System TTS อ่านคำตอบของ AI | ไม่ใช่ เป็นเสียงแจ้งเตือนสั้น ๆ การอ่านคำตอบอยู่ที่หน้าเว็บบนมือถือ |

## 1. ภาพรวม

- ผู้ช่วยเขียนโค้ดบน Windows 64 บิต AI ทำงานในเครื่องผ่าน Ollama
- ผู้ใช้เลือกโฟลเดอร์โปรเจกต์ พิมพ์งาน AI อ่านโค้ด ขออนุญาต แก้ไฟล์ และรันคำสั่ง
- Python, PySide6 กับ Qt Quick (QML) บรรจุด้วย PyInstaller และ Inno Setup
- ต่อยอดจาก TDitbam Streamer Suite
- โค้ด: https://github.com/TDitbam/Codex-AI-offline

## 2. เริ่มใช้

1. ติดตั้ง Ollama แล้วโหลดโมเดลที่ใช้เครื่องมือได้ (ลองแล้ว: `gemma4:12b`, `qwen3.5:4b`)
2. เปิดโปรแกรม กดปุ่ม **โปรเจกต์** ทางซ้าย เลือกโฟลเดอร์
3. เลือกโมเดลและ Context ที่แถบบน
4. พิมพ์งานแล้วกด Enter (Shift+Enter ขึ้นบรรทัดใหม่)
5. เมื่อมีการ์ดขออนุญาต อ่านส่วนที่จะแก้หรือคำสั่ง แล้วเลือกอนุญาตหรือไม่

## 3. ความสามารถ

### 3.1 คำสั่ง `/` และการแนบ `@`

พิมพ์ `/` หรือ `@` แล้วกด Tab เพื่อเลือกตัวแรก คำสั่งทั้งหมดอยู่ในภาคผนวก ก แนบได้ครั้งละไม่เกิน 3 ไฟล์ ชื่อไฟล์ที่มีช่องว่างแนบด้วย `@` ไม่ได้

สร้างคำสั่งเองได้โดยเขียนไฟล์ `.codex/commands/ชื่อ.md` ในโปรเจกต์ `$ARGUMENTS` ในไฟล์คือข้อความที่พิมพ์ต่อจากชื่อคำสั่ง ชื่อที่ซ้ำกับคำสั่งในตัวจะไม่ถูกใช้

`/review` และ `/commit` ต้องมี Git ในเครื่อง (ใช้ตัวที่มากับ GitHub Desktop ได้) โปรแกรมอ่านการแก้เท่านั้น ไม่เปลี่ยน repository

### 3.2 วางแผนอย่างเดียว

สวิตช์ที่แถบบน หรือใช้ `/plan` เฉพาะครั้ง AI มีแค่เครื่องมืออ่าน `/review`, `/explain` และ `/commit` ทำงานแบบอ่านอย่างเดียวเช่นกัน

### 3.3 บันทึกงานและความจำ (`ai-log`)

- `ai-log/YYYY-MM-DD.md` หนึ่งรายการต่อหนึ่งงาน: ขอ ทำ คำสั่ง เทสต์ สรุปของ AI สถานะ โมเดล **ตัวโปรแกรมเป็นคนเขียน** ยกเว้นบรรทัดสรุปซึ่งเป็นคำตอบของโมเดล
- `ai-log/MEMORY.md` เรื่องที่ต้องจำข้ามแชท AI เพิ่มด้วยเครื่องมือ `remember` และต้องได้รับอนุญาตเหมือนแก้ไฟล์ ผู้ใช้แก้หรือลบเองได้
- แชทใหม่อ่านความจำและงานล่าสุดเท่าที่พื้นที่พอ ค่านี้คงที่ตลอดแชทนั้น
- เปิดไว้ตั้งแต่แรก ปิดได้ทีละโปรเจกต์ที่ปุ่ม **โปรเจกต์ ▾**
- ก่อนเขียน โปรแกรมปิดรหัส key token อีเมล ชื่อผู้ใช้ในพาธ และ IP ในบ้านที่รู้จักรูปแบบ
- การค้นทั้งโปรเจกต์ข้าม `ai-log` ต้องระบุ path เป็น `ai-log`

### 3.4 รูป

ปุ่ม **รูป** หรือ Ctrl+V ในช่องพิมพ์ ไม่เกิน 3 รูปต่อครั้ง ย่อด้านยาวเหลือ 1280 จุด เก็บที่ `%APPDATA%\Codex-AI-offline\images` ใช้ได้เฉพาะโมเดลที่ Ollama ระบุว่ามี vision

### 3.5 ไฟล์กติกาและเทสต์

- AI อ่านไฟล์แรกที่พบจาก `CODEX.md`, `AGENTS.md`, `CLAUDE.md`
- ตั้งคำสั่งเทสต์ที่ปุ่ม **โปรเจกต์ ▾** ถ้าเปิดไว้ โปรแกรมรันเทสต์หลัง AI แก้ไฟล์ ถ้าไม่ผ่านให้ AI แก้แล้วรันซ้ำไม่เกิน 3 ครั้ง ถามอนุญาตครั้งเดียวต่องาน

### 3.6 แชทยาว

เมื่อแชทเก่าใช้พื้นที่เกินราวสามในสี่ของส่วนที่ว่าง โปรแกรมให้โมเดลย่อส่วนเก่าก่อนตอบ หรือสั่ง `/compact` เอง ถ้าย่อไม่สำเร็จจะตัดส่วนเก่าสุดออกแทน

### 3.7 มือถือ

ปุ่ม **มือถือ** เปิดเซิร์ฟเวอร์ที่พอร์ต 8765 (ปิดไว้ตั้งแต่แรก) เปิดที่อยู่ที่แสดงในเบราว์เซอร์มือถือที่อยู่ Wi-Fi เดียวกัน แล้วใส่รหัส 6 หลัก จับคู่ได้เฉพาะตอนแผงเปิดอยู่ที่คอม รหัสใช้ได้ครั้งเดียว ใส่ผิด 5 ครั้งต้องรอ 60 วินาที ข้อมูลส่งเป็น HTTP ไม่เข้ารหัส

### 3.8 สิทธิ์ admin และ System TTS

- **สิทธิ์ admin** ปิดไว้ตั้งแต่แรก ถ้าเปิด คำสั่งของ AI ที่อนุญาตจะได้สิทธิ์ admin ด้วย
- **System TTS** ไฟล์เสียงมากับโปรแกรม เปิดปิดแยก 4 ระบบ และส่งเข้าไมค์ผ่าน VB-CABLE ได้ ในแอปอื่นให้เลือกไมค์เป็น CABLE Output

## 4. กลไกข้างใน

```text
QML (ui/qml)              หน้าจอ อ่าน Backend.state เรียก Slot
  ↓
ui/backend.py             สถานะทั้งหมด อยู่บนเธรดหน้าจอ
  ↓ เธรดทำงาน             ↑ ส่งเหตุการณ์กลับผ่านคิว
core/agent.py             รอบ: ถามโมเดล → ใช้เครื่องมือ → ส่งผลกลับ
  ↓
core/ollama.py            /api/chat แบบ stream
core/workspace.py         ไฟล์และคำสั่ง
```

ลำดับเมื่อกดส่ง: `Backend.send` → `commands.expand` แปลง `/` และ `@` → อ่าน `worklog.recall` (ครั้งแรกของแชท) → `Agent.run` บนเธรดทำงาน → `_on_finished` บันทึกแชทและเขียน `worklog.append`

ข้อจำกัดที่ตั้งใจ:

- หนึ่งงานทำได้ไม่เกิน 30 รอบ และหยุดเมื่อโมเดลเรียกเครื่องมือเดิมซ้ำ 3 ครั้ง
- ในโหมดวางแผน ถ้าโมเดลพยายามแก้ไฟล์ รอบถัดไปจะไม่ได้เครื่องมือเลย เพื่อบังคับให้ตอบ
- ผลเทสต์ที่โปรแกรมส่งให้โมเดลมี `"auto": True` จึงไม่นับเป็นคำถามของผู้ใช้
- path ทุกตัวผ่าน `Workspace.resolve` ออกนอกโปรเจกต์ไม่ได้ และเขียนใน `.git` ไม่ได้
- ต่อได้เฉพาะ Ollama ที่ loopback และ QML ใช้เครือข่ายไม่ได้

ข้อมูลผู้ใช้อยู่ที่ `%APPDATA%\Codex-AI-offline`: `settings.json`, `sessions\`, `images\`, `app.log`

## 5. ไล่ปัญหา

| อาการ | ดูอะไร |
|---|---|
| ติดต่อ Ollama ไม่ได้ | เปิด Ollama แล้วกด **เช็ก Ollama** |
| ไม่มีโมเดลให้เลือก | ยังไม่ได้โหลดโมเดล หรือมีแต่โมเดล cloud ซึ่งถูกซ่อน |
| AI ตอบแต่ไม่แก้ไฟล์ | โมเดลไม่รองรับเครื่องมือ หรือเปิด "วางแผนอย่างเดียว" อยู่ |
| ส่งรูปไม่ได้ | โมเดลไม่มี vision |
| คำตอบถูกตัด | เพิ่ม Context หรือใช้ `/compact` |
| ช้ามาก | ใช้โมเดลเล็กลง หรือลด Context ให้พอดีการ์ดจอ |
| ย้อนไฟล์ไม่ได้ | ไฟล์ถูกแก้หลังจาก AI แก้ โปรแกรมจึงไม่ทับ |
| `/review` บอกว่าไม่พบ Git | ติดตั้ง Git หรือ GitHub Desktop |
| มือถือเปิดหน้าไม่ได้ | ต้องอยู่ Wi-Fi เดียวกัน และดู Windows Firewall |
| หน้าจอผิดปกติ | เปิดด้วย `--graphics=software` |
| อื่น ๆ | ดู `app.log` |

## 6. สร้างและทดสอบ

- เทสต์: `run_tests.ps1` ใช้ Ollama ปลอม ไม่ต้องมีโมเดล
- สร้าง: `build_release.ps1` ได้ `dist\CodexAIOffline` และตัวติดตั้งใน `installer\`
- เลขรุ่นอยู่ที่เดียวใน `codex_offline/__init__.py`
- โฟลเดอร์ข้อมูลใหม่ต้องเพิ่มใน `datas` ของ `build_exe.spec` และไฟล์ QML ใหม่ต้องเพิ่มใน `qmldir`
- ตัวติดตั้งใช้แบบเดียวกับโปรแกรมฐาน และปิด Codex AI Offline ที่เปิดอยู่ให้เองก่อนติดตั้งหรือถอน ไฟล์ที่แก้ค้างในโปรแกรมและยังไม่บันทึกจะหาย
- ตัวติดตั้งยังไม่มีลายเซ็นดิจิทัล Windows อาจเตือน

## 7. กติกาเมื่อแก้โค้ด

1. แก้ให้น้อยที่สุด และเพิ่มเทสต์ให้พฤติกรรมใหม่
2. ห้ามแตะหน้าจอจากเธรดทำงาน ให้ส่งเหตุการณ์ผ่าน `Backend._post`
3. ไม่เพิ่มการต่อเน็ต
4. คำสั่งของ AI ต้องถามผู้ใช้เสมอ
5. ห้ามใส่รหัส อีเมล หรือ IP จริงในโค้ดและเอกสาร
6. ก่อนออก Release ให้รัน `tools/make_llm_doc.py` ปรับเอกสารนี้ และร่าง `RELEASE_DRAFT_TH.md`

<!-- ภาคผนวกข้างล่างสร้างโดย tools/make_llm_doc.py อย่าแก้ด้วยมือ -->

## ภาคผนวก ก. คำสั่ง

| คำสั่ง | หน้าที่ |
|---|---|
| `/help` | ดูคำสั่งทั้งหมด |
| `/plan` | วางแผนก่อน ยังไม่แก้ไฟล์ |
| `/review` | ตรวจการแก้ที่ยังไม่ commit |
| `/commit` | ร่างข้อความ commit |
| `/test` | เขียนเทสต์ให้โค้ด |
| `/explain` | อธิบายโค้ด |
| `/fix` | หาสาเหตุและแก้บั๊ก |
| `/init` | สำรวจโปรเจกต์แล้วเขียน CODEX.md |
| `/compact` | ย่อบทสนทนาให้สั้นลง |

## ภาคผนวก ข. เครื่องมือของ AI

| ชื่อ | พารามิเตอร์ | คำอธิบายที่โมเดลเห็น | ใช้ในโหมดวางแผน |
|---|---|---|---|
| `list_files` | path | List the files of the project or of one subfolder. | ได้ |
| `read_file` | path, start_line, end_line | Read a text file, up to 400 lines at a time. | ได้ |
| `outline` | path | List the classes and functions of the code with line numbers. Use it first to find your way in a larger project. | ได้ |
| `search_text` | query, path | Find text in the project's files (not case sensitive, not a regex). | ได้ |
| `edit_file` | path, old_text, new_text | Replace one piece of text in an existing file. | ไม่ได้ |
| `write_file` | path, content | Create a file, or replace the whole content of a file. | ไม่ได้ |
| `run_command` | command | Run a command in the project folder and get its output. | ไม่ได้ |
| `update_plan` | current, steps | Show the user your plan for a longer task, and which step you are working on. | ไม่ได้ |
| `remember` | text | Save one lasting fact about this project for future chats. | ไม่ได้ |

## ภาคผนวก ค. ค่าเริ่มต้นใน settings.json

| คีย์ | ค่า |
|---|---|
| `url` | `"http://127.0.0.1:11434"` |
| `model` | `""` |
| `num_ctx` | `16384` |
| `think` | `false` |
| `auto_edit` | `false` |
| `plan_only` | `false` |
| `run_as_admin` | `false` |
| `tts_off` | `[]` |
| `tts_mic` | `[]` |
| `tests` | `{}` |
| `remote` | `false` |
| `remote_phones` | `[]` |
| `log_off` | `[]` |
| `workspace` | `""` |

## ภาคผนวก ง. ประโยคของ System TTS

| ระบบ | คีย์ | ประโยค |
|---|---|---|
| AI ขออนุญาต | `ask_command` | เอไอขออนุญาตรันคำสั่ง |
| AI ขออนุญาต | `ask_edit` | เอไอขออนุญาตแก้ไฟล์ |
| งานของ AI | `work_done` | เอไอทำงานเสร็จแล้ว |
| งานของ AI | `work_error` | เอไอทำงานมีปัญหา |
| Ollama | `ollama_ready` | โอลลามาพร้อมใช้งานแล้ว |
| Ollama | `ollama_lost` | ติดต่อโอลลามาไม่ได้ |
| ตัวโปรแกรม | `app_ready` | โปรแกรมช่วยเขียนโค้ดพร้อมใช้งาน |
| ตัวโปรแกรม | `app_admin` | เปิดโปรแกรมด้วยสิทธิ์ผู้ดูแลระบบแล้ว |
| ตัวโปรแกรม | `app_refused` | ไม่ได้รับสิทธิ์ผู้ดูแลระบบ |

## ภาคผนวก จ. ไฟล์โค้ด

| ไฟล์ | คำอธิบายในโค้ด | คลาสและฟังก์ชัน |
|---|---|---|
| `codex_offline/__init__.py` | Codex AI Offline: a coding assistant that runs on local Ollama models. |  |
| `codex_offline/core/agent.py` | The coding agent: model -> tools -> model ... until the model answers without a tool. | system_prompt, size_of, fit, plan_text, remind, with_images, arguments_of, Agent |
| `codex_offline/core/commands.py` | What the user can type in the question: /commands and @files. | Request, custom, expand, help_text, suggest |
| `codex_offline/core/elevation.py` | Running the app with administrator rights. Windows asks the user (UAC), not us. | is_admin, command, start_as_admin |
| `codex_offline/core/git.py` | Reading the project's uncommitted changes. Nothing here changes the repository. | find_git, changes |
| `codex_offline/core/ollama.py` | Small Ollama client (standard library only), based on Streamer Suite's core/local_ai.py. | OllamaError, OllamaUnavailable, Cancelled, CancelToken, parse_url, is_cloud, OllamaClient |
| `codex_offline/core/process.py` | Starting other programs from the packaged EXE. | clean_env, popen |
| `codex_offline/core/project.py` | What a project tells the AI: its rules file, and a guess of its test command. | rules_file, read_rules, create_rules, suggest_test |
| `codex_offline/core/remote.py` | Remote control from a phone on the same home network, as a small web page. | home_address, own_addresses, digest, Pairing, RemoteServer |
| `codex_offline/core/store.py` | Settings and saved chats: JSON files in %APPDATA%\Codex-AI-offline. | data_dir, Store, new_session |
| `codex_offline/core/voice.py` | System TTS: short spoken notices, so the user need not watch the window. | find_cable, play, Voice |
| `codex_offline/core/worklog.py` | The project's work log and memory: Markdown files that people, Git and the AI can read. | clean, record, today, append, newest, recall, note, create_memory |
| `codex_offline/core/workspace.py` | The project folder the AI works in: reading, searching, changing files, running commands. | ToolError, TextFile, Change, decode, Workspace |
| `codex_offline/ui/app.py` | Starts Qt Quick and shows the window. | OfflineNetwork, setup_logging, create, self_test, hand_over, main |
| `codex_offline/ui/backend.py` | Everything QML talks to: chat, project files, editor, settings. | Backend |
| `codex_offline/ui/models.py` | List model for QML views, based on Streamer Suite's gui/qt/models.py. | RowsModel |
| `codex_offline/ui/text.py` | Chat text for QML: split into prose and code, and colour code. | safe_markdown, segments, Highlighter |
