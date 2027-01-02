# Codex AI Offline 0.11.0 | เอกสารเชิงลึกสำหรับ AI

เอกสารนี้ทำให้ AI เช่น Google Gemini และ NotebookLM เข้าใจโปรแกรมสามด้าน คือวิธีใช้ กลไกข้างใน และการไล่แก้ปัญหา ภาคผนวกท้ายไฟล์สร้างจากโค้ดด้วย `tools/make_llm_doc.py` ถ้าใส่ใน NotebookLM ให้ลบฉบับเก่าออกก่อน เพราะ 0.10.0 ลบระบบเดิมไปมาก

## 0. กติกาสำหรับ AI ที่ใช้เอกสารนี้

1. ตอบภาษาเดียวกับผู้ถาม ใช้คำง่าย และใช้ชื่อปุ่มตามหน้าจอ
2. เรื่องที่เอกสารไม่ได้ระบุ ให้บอกว่าไม่ได้ระบุ อย่าเดาชื่อปุ่ม ค่า หรือไฟล์
3. ห้ามขอรหัสผ่านหรือ API key
4. ถ้าข้อมูลขัดกัน ให้เชื่อซอร์สโค้ด → เอกสารนี้ → README → ความรู้ทั่วไป

### ความเข้าใจผิดที่พบบ่อย

| เข้าใจผิดว่า | ความจริง |
|---|---|
| มีมือถือ คลังออฟไลน์ MCP hooks หรือคำสั่ง `/` | มีถึง 0.9.1 เท่านั้น |
| AI ถามก่อนแก้ไฟล์หรือรันคำสั่ง | ไม่ถามแล้ว ย้อนไฟล์ได้ทีหลัง |
| "ย้อน" ย้อนผลของคำสั่งที่รันได้ | ย้อนได้เฉพาะไฟล์ในโปรเจกต์ |
| แชทปกติอ่านไฟล์ในเครื่องได้ | ไม่ได้ ผู้ใช้ต้องสลับไปโหมดเขียนโค้ด |
| โหมด 24 ชม. หางานทำเองไปเรื่อยๆ | ใช่ ตั้งแต่โค้ดหลัง 0.11.0 ทำรายการที่เจ้าของกดเริ่มก่อน ครบแล้วคิดงานต่อเอง (สวิตช์ `go_on` เปิดไว้ตั้งแต่แรก) หยุดเมื่อเจ้าของสั่ง หรือคิด 10 รอบติดกันแล้วไม่ได้อะไรเพิ่ม |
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
- `core/tools.py` เปิดเซิร์ฟเวอร์ MCP ในเครื่องให้ opencode ระหว่างทำงาน มี `delete_files` เสมอ และ `web_search` กับ `open_page` เมื่อเปิดค้นเว็บ ไฟล์ที่ลบย้ายไป `%APPDATA%\Codex-AI-offline\opencode\deleted` เก็บ 30 วัน
- สวิตช์ **ไม่จำกัด AI** (`free` ปิดไว้ตั้งแต่แรก อยู่ในหน้าตั้งค่า) ตัดข้อห้ามข้อถัดไปและพร็อกซีตายออกทั้งหมด การตรวจงาน การย้อนไฟล์ในโปรเจกต์ และการรันเทสต์ยังทำงาน
- ห้าม opencode: ใช้คำสั่งลบ เปลี่ยน Git ออกนอกโปรเจกต์ และต่อเน็ต (พร็อกซีตาย) กฎดูจากข้อความคำสั่ง จึงกันโปรแกรมที่ AI เขียนเองไม่ได้ทั้งหมด
- โปรแกรมเทียบไฟล์ก่อนและหลัง จึงมีปุ่ม **ย้อนงานล่าสุด** แม้กดหยุดกลางงาน ไฟล์ที่ผู้ใช้แก้ต่อแล้วจะไม่ถูกทับ
- จบงานแล้วตรวจไวยากรณ์และชื่อที่หายใน Python และ JSON

### 3.4 เขียนโค้ด 24 ชม. (ทดลอง)

- **1. แตกงาน** ต้องมีเป้าหมาย AI อ่านโปรเจกต์และเขียน 1 ถึง 8 ขั้น พร้อมวิธีเช็ก ของเดิมพังจะมีขั้นซ่อมนำหน้า มีโค้ดแต่ไม่มีเทสต์จะมีขั้นเขียนเทสต์นำหน้า
- **2. เริ่มทำ** ทำทีละขั้น แต่ละขั้น: opencode ลงมือ → โปรแกรมตรวจโค้ด ดูว่าเทสต์เดิมไม่หาย รันเทสต์ ลองเปิดโปรแกรม 8 วินาที → AI ตรวจทานว่าตรงกับขั้นไหม
- ไม่ผ่านส่งกลับไปแก้ไม่เกิน 3 รอบ ยังไม่ผ่านย้อนทั้งขั้น ลองใหม่อีกครั้ง แล้วข้าม Ollama ล่มจะรอแล้วลองใหม่
- ไฟล์ทดลองที่ไม่มีใครใช้ถูกลบก่อนจบขั้น
- ใช้ Git: งานอยู่ใน branch `ai-loop-...` ขั้นละ commit ไม่ push ต้อง commit งานของตัวเองก่อนเริ่ม ไม่ใช้ Git: แก้ในไฟล์เลย
- ขั้นที่ผ่านเก็บสำเนาที่ `%APPDATA%\Codex-AI-offline\copies` ถ้าโปรแกรมหรือเครื่องดับกลางขั้น กดเริ่มใหม่จะย้อนไปที่สำเนา ของที่ค้างย้ายไปเก็บข้างกัน
- **หยุดหลังขั้นนี้** ทำขั้นที่ค้างให้จบก่อน **หยุดทันที** ย้อนขั้นที่ค้าง
- ผลทุกขั้นอยู่ที่ `ai-log/LOOP.md`

### 3.5 โปรเจกต์ บันทึกงาน และไฟล์กติกา

- ปุ่ม **โปรเจกต์** สร้าง `CODEX.md` และเปิดปิดบันทึกงานใน `ai-log` โหมดเขียนโค้ดจดทุกงาน ปิดรหัสและอีเมลที่รู้จักก่อน ต้องอ่านทวนก่อนเผยแพร่

### 3.6 ตั้งค่า

- เวอร์ชันและตรวจอัปเดต (ไม่ดาวน์โหลดหรือติดตั้งเอง), ที่อยู่ Ollama (เฉพาะเครื่องนี้), Context, ไอคอนข้างนาฬิกา, เสียงแจ้งเตือน System TTS, คีย์ลัด 5 คำสั่ง และสิทธิ์ admin
- ส่งเสียงแจ้งเตือนเข้าไมค์ต้องติดตั้ง VB-CABLE เองจาก vb-cable.com

## 4. กลไกข้างใน

```text
QML (ui/qml)              หน้าจอ อ่าน Backend.state เรียก Slot
ui/backend.py             สถานะทั้งหมด อยู่บนเธรดหน้าจอ เธรดทำงานส่งเหตุการณ์กลับผ่านคิว
core/chat.py              แชทปกติ → core/ollama.py
core/opencode.py          หนึ่งงานของ opencode
core/night.py             รายการงานทั้งคืน → opencode, check, copies, git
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
| ไม่มีโมเดลให้เลือก | ยังไม่ได้โหลด หรือโมเดลใช้เครื่องมือไม่ได้ (โหมดเขียนโค้ด) โมเดล cloud ถูกซ่อน |
| เริ่มโหมด 24 ชม. ไม่ได้ | มีงานใน Git ที่ยังไม่ commit หรือมีไฟล์เปิดแก้ค้าง ข้อความสีส้มบอกสาเหตุ |
| บอกว่าโปรแกรมพังทั้งที่ปกติ | ใส่คำสั่งในช่อง "เปิดโปรแกรมด้วย" |
| ย้อนไฟล์ไม่ได้ | ไฟล์ถูกแก้หลังจาก AI แก้ โปรแกรมจึงไม่ทับ |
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
3. ไม่เพิ่มการต่อเน็ตที่ผู้ใช้ไม่ได้กดหรือเปิดเอง
4. อย่าเชื่อคำของโมเดลว่าเสร็จ ให้โปรแกรมตรวจเอง
5. ห้ามใส่รหัส อีเมล หรือ IP จริงในโค้ดและเอกสาร

<!-- ภาคผนวกข้างล่างสร้างโดย tools/make_llm_doc.py อย่าแก้ด้วยมือ -->

## ภาคผนวก ก. เครื่องมือของ AI ในแชทปกติ

| ชื่อ | พารามิเตอร์ | คำอธิบายที่โมเดลเห็น |
|---|---|---|
| `web_search` | query, news | Search the internet. Returns titles, addresses and short extracts; read a good one with open_page. |
| `open_page` | url, part | Read a web page from the search results, from another page or from the user. |

## ภาคผนวก ข. ค่าเริ่มต้นใน settings.json

| คีย์ | ค่า |
|---|---|
| `url` | `"http://127.0.0.1:11434"` |
| `mode` | `"chat"` |
| `model` | `""` |
| `model_code` | `""` |
| `model_night` | `""` |
| `num_ctx` | `16384` |
| `think` | `false` |
| `run_as_admin` | `false` |
| `tts_off` | `[]` |
| `tts_mic` | `[]` |
| `tests` | `{}` |
| `starts` | `{}` |
| `log_off` | `[]` |
| `workspace` | `""` |
| `web` | `false` |
| `web_code` | `true` |
| `free` | `false` |
| `web_key` | `""` |
| `update_auto` | `false` |
| `update_last` | `""` |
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
| `codex_offline/core/chat.py` | The ordinary chat: question -> model -> answer, with web search when the user turned it on, and pictures. | tool_of, size_of, fit, with_images, arguments_of, Chat |
| `codex_offline/core/check.py` | Finds what a change broke, without running any code: syntax, unknown names, and names other files still use. | Module, new_problems |
| `codex_offline/core/copies.py` | The last good state of a project, kept outside of it, so that half finished work can be taken back. | Copy |
| `codex_offline/core/download.py` | Downloads one large file, only when the user pressed a button. Fixed address, checked with SHA-256. | program_folder, fetch |
| `codex_offline/core/elevation.py` | Running the app with administrator rights. Windows asks the user (UAC), not us. | is_admin, command, start_as_admin |
| `codex_offline/core/git.py` | Git for the project: a branch of its own for what the AI does alone. | find_git, environment, start_branch, current_branch, commit |
| `codex_offline/core/hotkeys.py` | Keyboard keys that work in every program (RegisterHotKey). From Streamer Suite. | tidy, problem, codes, key_name, HotkeyListener |
| `codex_offline/core/images.py` | Making pictures on this PC with stable-diffusion.cpp and the Z-Image-Turbo model. | engine_folder, engine, missing, ready, need, download, draw, new_name |
| `codex_offline/core/night.py` | The mode for 24 hours: the owner says what they want, agrees to a list of steps, and opencode does one after the other. | Broken, Stumbled, Plan, steps_in, verdict, try_start, weakened, scratch, Night, keep_awake |
| `codex_offline/core/ollama.py` | Small Ollama client (standard library only), based on Streamer Suite's core/local_ai.py. | OllamaError, OllamaUnavailable, Cancelled, CancelToken, parse_url, is_cloud, OllamaClient |
| `codex_offline/core/opencode.py` | Lets opencode (https://opencode.ai, MIT) do a whole job by itself, with a model of Ollama on this PC. | Unready, folder, program, download, config, Server, row, run |
| `codex_offline/core/process.py` | Starting other programs from the packaged EXE. | clean_env, popen |
| `codex_offline/core/project.py` | What a project tells the AI: its rules file, and a guess of how it is tested and started. | rules_file, create_rules, suggest_test, suggest_start |
| `codex_offline/core/single.py` | One running copy for each data folder: a second start only brings the first window back. | Single |
| `codex_offline/core/store.py` | Settings and saved chats: JSON files in %APPDATA%\Codex-AI-offline. | data_dir, Store, new_session |
| `codex_offline/core/tools.py` | What the app lends opencode while it works: a small MCP server on this PC only. | Deleter, ToolServer |
| `codex_offline/core/update.py` | Asks GitHub whether a newer version was released. It never downloads or installs anything. | number, newest, is_newer |
| `codex_offline/core/voice.py` | System TTS: short spoken notices, so the user need not watch the window. | find_cable, play, Voice |
| `codex_offline/core/web.py` | Our own web search: asks several open sources at once and ranks the answers, without an account. | public_address, fetch, decode, readable, mwmbl, wikipedia, hackernews, topic, news, ollama, words_of, pieces_of, likeness, part_of, rank, Web, lock_key, unlock_key |
| `codex_offline/core/worklog.py` | The project's work log: ai-log/2027-01-02.md, one record per task, written by the app and not by the model. | clean, record, today, append, newest |
| `codex_offline/core/workspace.py` | The project folder: its files, what the AI changed in them, and running commands there. | ToolError, TextFile, Change, decode, Workspace |
| `codex_offline/ui/app.py` | Starts Qt Quick and shows the window. | OfflineNetwork, setup_logging, create, self_test, hand_over, main |
| `codex_offline/ui/backend.py` | Everything QML talks to: the three modes, project files, editor, settings. | Backend |
| `codex_offline/ui/models.py` | List model for QML views, based on Streamer Suite's gui/qt/models.py. | RowsModel |
| `codex_offline/ui/text.py` | Chat text for QML: split into prose and code, and colour code. | safe_markdown, segments, Highlighter |
| `codex_offline/ui/tray.py` | The icon beside the clock, like the one of Streamer Suite: the app goes on working while its window is hidden. | Tray |
