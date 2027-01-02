# Codex AI Offline 0.9.1 | เอกสารเชิงลึกสำหรับ AI

> เอกสารนี้อธิบายรุ่น 0.9.1 บน `main` ถ้าโค้ดที่เห็นมีแค่ 3 โหมด (branch `three-modes`) ให้อ่าน [PLAN-3-MODES-TH.md](PLAN-3-MODES-TH.md) แทน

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
| สร้างรูปผ่าน Ollama | ไม่ใช่ ใช้ stable-diffusion.cpp แยกต่างหาก และพักโมเดลแชทระหว่างสร้าง |
| แชททั่วไปอ่านไฟล์ในเครื่องได้ | ไม่ได้ ส่วนค้นเว็บได้เมื่อเปิดสวิตช์ |
| ต้องมี API key หรือเน็ต | ไม่ต้อง ใช้ Ollama ในเครื่อง เน็ตใช้เฉพาะเมื่อผู้ใช้เปิดค้นเว็บ และไม่แสดงโมเดลแบบ cloud |
| ตัวติดตั้งมีโมเดลมาด้วย | ไม่มี ต้องลง Ollama และโมเดลเอง |
| เปิด "แก้ไฟล์โดยไม่ต้องถาม" แล้วคำสั่งรันเองด้วย | ไม่ คำสั่งมีสวิตช์ของตัวเองคือ "รันคำสั่งโดยไม่ต้องถาม" (ปิดไว้ตั้งแต่แรก) และแม้เปิดแล้ว คำสั่งที่ดูเสี่ยงยังถาม |
| โหมด "วางแผนอย่างเดียว" แก้ไฟล์ได้ถ้ากดอนุญาต | ไม่ได้เลย ต้องปิดสวิตช์ก่อน |
| "ย้อน" ย้อนผลของคำสั่งที่รันได้ | ย้อนได้เฉพาะไฟล์ที่ AI แก้ผ่านเครื่องมือแก้ไฟล์ |
| ย้อนได้ตลอด | ได้จนกว่าจะปิดโปรแกรมหรือเปลี่ยนโฟลเดอร์ |
| `/commit` จะ commit ให้ | แค่ร่างข้อความ ถ้าอยากให้ทำจริง พิมพ์บอกว่า commit และ push |
| AI ในโปรแกรม push ขึ้น GitHub ไม่ได้ | ได้เมื่อสั่ง ใช้ git ในเครื่อง (รวมตัวที่มากับ GitHub Desktop) และการลงชื่อที่มีอยู่ ถามก่อนรันทุกคำสั่ง โหมดทำเอง push ไม่ได้ |
| `ai-log` ปลอดภัยพอให้อัปโหลดได้เลย | ปิดข้อมูลลับได้เฉพาะรูปแบบที่รู้จัก ต้องอ่านทวนก่อน |
| ใช้มือถือสั่งงานจากนอกบ้านได้ | ไม่ได้ รับเฉพาะเครือข่ายส่วนตัว |
| กดปิดหน้าต่างแล้วโปรแกรมปิด | ไม่ โปรแกรมทำงานต่อข้างนาฬิกา ออกจริงที่เมนูคลิกขวาของไอคอน หรือปิดระบบนี้ในหน้าตั้งค่า |
| โปรแกรมอัปเดตตัวเองได้ | ไม่ได้ แค่บอกว่ามีรุ่นใหม่แล้วเปิดหน้าดาวน์โหลด |
| System TTS กับการอ่านคำตอบเป็นเรื่องเดียวกัน | เป็นคนละสวิตช์ในแผงเดียวกัน System TTS คือเสียงแจ้งเตือนสั้น ๆ ส่วนการอ่านคำตอบใช้เสียงของ Windows หรือของมือถือ |

## 1. ภาพรวม

- ผู้ช่วยเขียนโค้ดบน Windows 64 บิต AI ทำงานในเครื่องผ่าน Ollama
- ผู้ใช้เลือกโฟลเดอร์โปรเจกต์ พิมพ์งาน AI อ่านโค้ด ขออนุญาต แก้ไฟล์ และรันคำสั่ง
- Python, PySide6 กับ Qt Quick (QML) บรรจุด้วย PyInstaller และ Inno Setup
- ต่อยอดจาก TDitbam Streamer Suite
- โค้ด: https://github.com/TDitbam/Codex-AI-offline

## 2. เริ่มใช้

1. ติดตั้ง Ollama แล้วโหลดโมเดลที่ใช้เครื่องมือได้ (ลองแล้ว: `gemma4:12b`, `qwen3.5:4b`)
2. เปิดโปรแกรม กดปุ่ม **โปรเจกต์** ทางซ้าย เลือกโฟลเดอร์
3. เลือกโมเดลที่แถบบน ส่วน Context อยู่ในหน้า **ตั้งค่า**
4. พิมพ์งานแล้วกด Enter (Shift+Enter ขึ้นบรรทัดใหม่)
5. เมื่อมีการ์ดขออนุญาต อ่านส่วนที่จะแก้หรือคำสั่ง แล้วเลือกอนุญาตหรือไม่

## 3. ความสามารถ

### 3.1 คำสั่ง `/` และการแนบ `@`

พิมพ์ `/` หรือ `@` แล้วกด Tab เพื่อเลือกตัวแรก คำสั่งทั้งหมดอยู่ในภาคผนวก ก แนบได้ครั้งละไม่เกิน 3 ไฟล์ ชื่อไฟล์ที่มีช่องว่างแนบด้วย `@` ไม่ได้

สร้างคำสั่งเองได้โดยเขียนไฟล์ `.codex/commands/ชื่อ.md` ในโปรเจกต์ `$ARGUMENTS` ในไฟล์คือข้อความที่พิมพ์ต่อจากชื่อคำสั่ง ชื่อที่ซ้ำกับคำสั่งในตัวจะไม่ถูกใช้

`/review` และ `/commit` ต้องมี Git ในเครื่อง (ใช้ตัวที่มากับ GitHub Desktop ได้) โปรแกรมอ่านการแก้เท่านั้น ไม่เปลี่ยน repository

### 3.2 วางแผนอย่างเดียว

สวิตช์ที่แถบบน หรือใช้ `/plan` เฉพาะครั้ง AI มีแค่เครื่องมืออ่าน `/review`, `/explain` และ `/commit` ทำงานแบบอ่านอย่างเดียวเช่นกัน

### 3.2.1 รันคำสั่งโดยไม่ต้องถาม

- สวิตช์ที่แถบบน ปิดไว้ตั้งแต่แรก เปิดแล้วต้องยืนยันหนึ่งครั้ง ปิดกลางงานได้ มีผลตั้งแต่คำสั่งถัดไป
- ยังถามเมื่อเห็น: ลบไฟล์, ทิ้งงานใน Git, `git push` และการส่งข้อมูลออก, ใช้อินเทอร์เน็ต, ติดตั้งโปรแกรม, เปลี่ยนค่า Windows, ปิดโปรแกรมหรือเครื่อง, ขอสิทธิ์ admin, คำสั่งที่ซ่อนเนื้อหา, ที่นอกโปรเจกต์ การ์ดขออนุญาตบอกเหตุผล รายการอยู่ใน `core/risk.py`
- เป็นตาข่ายกันพลาด ไม่ใช่กำแพง: ดูจากข้อความของคำสั่ง จึงไม่รู้ว่าสคริปต์ที่ถูกเรียกทำอะไร
- เครื่องมือ MCP ยังถามทุกครั้ง ใช้ร่วมกับสิทธิ์ admin ได้ และหน้าจอจะเตือน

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

- **สิทธิ์ admin** อยู่ในหน้า **ตั้งค่า** ปิดไว้ตั้งแต่แรก ถ้าเปิด คำสั่งของ AI จะได้สิทธิ์ admin ด้วย รวมถึงคำสั่งที่รันโดยไม่ถามและเทสต์ในโหมดทำเอง
- **System TTS** ไฟล์เสียงมากับโปรแกรม เปิดปิดแยก 4 ระบบ และส่งเข้าไมค์ผ่าน VB-CABLE ได้ ในแอปอื่นให้เลือกไมค์เป็น CABLE Output

### 3.9 แชททั่วไป

ปุ่ม **แชททั่วไป** ทางซ้าย AI คุยได้ทุกเรื่องแต่ไม่มีเครื่องมือไฟล์ ไม่มีบันทึกงาน และใช้คำสั่งได้แค่ `/help`, `/image`, `/compact` กดปุ่มชื่อโปรเจกต์เพื่อกลับ

### 3.10 สร้างรูป

- พิมพ์บอกในแชททั่วไป หรือ `/image สิ่งที่อยากได้` โมเดลแชทเขียนคำบรรยายเป็นภาษาอังกฤษแล้วเรียกเครื่องมือ `create_image` จึงต้องเป็นโมเดลที่ใช้เครื่องมือได้
- ปุ่ม **สร้างรูป** ดาวน์โหลดโมเดลครั้งเดียว (ราว 6.5 GB หยุดแล้วโหลดต่อได้ ตรวจ SHA-256) เก็บที่ `%USERPROFILE%\Codex-AI-models`
- ตัววาดคือ `third_party\image\sd-cli.exe` ถ้าปุ่มบอกว่ายังไม่ได้ลง ให้เปิดตัวติดตั้งแล้วเลือก "ตัวสร้างรูป"
- ขนาด 768x768, 1024x576, 576x1024 ไม่เกิน 4 รูปต่อคำถาม เก็บที่ `รูปภาพ\Codex AI Offline`
- วัดบน RTX 4060 Laptop 8 GB: รูปแรก 97 วินาที รูปถัดไป 38 วินาที ใช้แรมการ์ดจอสูงสุดราว 3.3 GB เครื่องอื่นต่างไปได้

### 3.11 อ่านคำตอบออกเสียง

สวิตช์ในแผง **System TTS** ใช้เสียงของ Windows ไม่ใช้เน็ต ถ้าไม่มีเสียงไทย แผงจะมีปุ่มเปิดหน้าตั้งค่าของ Windows ให้เพิ่ม

### 3.12 เติมโค้ด hooks MCP และค้นตามความหมาย

- **เติมโค้ด**: สวิตช์ในช่องแก้ไฟล์ หยุดพิมพ์ 0.7 วินาทีหรือกด Ctrl+Space แล้วกด Tab รับ Esc ทิ้ง ใช้โมเดลที่มีความสามารถ insert ถ้ามี ไม่อย่างนั้นใช้โมเดลแชท
- **hooks**: สองช่องในแผง **โปรเจกต์ ▾** `{file}` คือไฟล์ที่เพิ่งแก้ รันโดยไม่ถามเพราะผู้ใช้ใส่เอง และไม่อ่านจากไฟล์ในโปรเจกต์
- **MCP**: เฉพาะ stdio ตั้งใน `%APPDATA%\Codex-AI-offline\mcp.json` รูปแบบ `mcpServers` เหมือนโปรแกรมอื่น ตัวอย่างในไฟล์ปิดไว้ (`"disabled": true`) ให้ AI เห็นไม่เกิน 20 เครื่องมือ
- **ค้นตามความหมาย**: เครื่องมือ `find_code` มีเมื่อ Ollama มีโมเดล embedding ดัชนีอยู่ที่ `%APPDATA%\Codex-AI-offline\index`

### 3.13 ทำเอง (loop)

ปุ่ม **ทำเอง ▾** เปิดทิ้งข้ามคืนได้ แต่ละรอบ:

1. วางงานก่อน: อ่านโค้ดแล้วเขียนรายการไม่เกิน 4 งาน มุมมองหมุนไปทุกครั้ง: หาบั๊ก เพิ่มเทสต์ รับมือข้อผิดพลาด เพิ่มความสามารถ ทำให้เร็ว ทำให้ใช้ง่าย ลดความซับซ้อน งานที่คล้ายของเดิมถูกตัดทิ้ง จากนั้นหนึ่งรอบทำหนึ่งงาน
2. แก้ไฟล์ แล้วโปรแกรมรันคำสั่งเทสต์ ไม่ผ่านให้ AI แก้ได้ไม่เกิน 3 ครั้ง
3. ถาม AI อีกครั้งแบบเริ่มใหม่ให้ตรวจทาน diff ตอบได้ว่าเก็บ ให้แก้เพิ่ม (ไม่เกิน 2 ครั้ง) หรือย้อน คำตอบไม่ชัดถือว่าไม่ผ่าน
4. ผ่านทั้งสองด่านจึงเก็บ ไม่อย่างนั้นย้อนทั้งรอบ แล้วจดลง `ai-log/LOOP.md` ให้รอบถัดไปอ่าน

- **AI คู่คิด**: เลือกโมเดลที่สองได้ คู่คิดเสนองาน โมเดลหลักอ่านโค้ดแล้วแย้ง คู่คิดตัดสิน โมเดลหลักลงมือ คู่คิดตรวจ บทคุยอยู่ในแชท แนะนำให้ตัวใหญ่เป็นคู่คิด เช่น หลัก `qwen3.5:4b` คู่คิด `gemma4:12b` การ์ดจอ 8 GB ใส่พร้อมกันไม่พอ จึงสลับโหลด (ราว 4 และ 12-18 วินาทีบน RTX 4060 Laptop)
- ไม่พบงานครบทุกมุม จะพัก 5 นาทีก่อนดูใหม่
- ปิดสวิตช์: ทำรอบที่ค้างให้จบก่อนหยุด ปุ่มหยุดในแชท: หยุดทันทีและย้อนรอบนั้น
- ไม่มีจำนวนรอบสูงสุด Ollama ล่มจะรอแล้วลองใหม่ (10 วินาที ถึง 5 นาที)
- เริ่มไม่ได้ถ้า: ไม่มีคำสั่งเทสต์, เทสต์ไม่ผ่านตั้งแต่แรก, มีงาน Git ที่ยังไม่ commit หรือโมเดลใช้เครื่องมือไม่ได้
- ใช้ Git: สร้าง branch `ai-loop-วันที่` commit เฉพาะรอบที่เก็บ ไม่ push ไม่ใช้ Git: แก้ในไฟล์เลย ย้อนได้จนกว่าจะปิดโปรแกรม
- แก้ไฟล์ที่ Git ไม่เก็บ (`.gitignore`) ไม่ได้ เช่น โฟลเดอร์โปรแกรมฐาน
- AI รันคำสั่งเองและใช้ MCP ไม่ได้ เทสต์ที่มีอยู่ก่อนเพิ่มบรรทัดได้อย่างเดียว
- เครื่องไม่หลับเองระหว่างทำ แต่พับจอโน้ตบุ๊กอาจหลับ และ Windows Update อาจรีสตาร์ต
- โปรแกรมที่เปิดอยู่ไม่ได้เปลี่ยนตัวเอง ถ้าให้ปรับซอร์สของโปรแกรมนี้ ต้องอ่านทวน รวม branch และสร้าง EXE ใหม่เอง
- ตัวโมเดลไม่ได้เรียนรู้หรือฉลาดขึ้น สิ่งที่ดีขึ้นคือโค้ดและบันทึก

### 3.14 ค้นเว็บ

- ปุ่ม **ค้นเว็บ ▾** ปิดไว้ตั้งแต่แรก ใช้ได้ทั้งแชททั่วไปและโปรเจกต์ ต้องเป็นโมเดลที่ใช้เครื่องมือได้ โหมดทำเองไม่ใช้เว็บ
- `web_search` ถามพร้อมกัน: Mwmbl (ค้นเว็บโอเพนซอร์ส), Wikipedia ไทยหรืออังกฤษ, Hacker News และตอนทำโปรเจกต์เพิ่ม Stack Overflow กับ GitHub ถ้าขอข่าวจะอ่านฟีดทางการของ BBC ไทย, Thai PBS, มติชน, ข่าวสด, The Standard, ประชาไท, Blognone, BBC, The Guardian, NPR, Al Jazeera, Ars Technica แล้วจัดอันดับเอง
- ไม่ต้องสมัคร ถ้าใส่ API key ฟรีของ Ollama จะค้นทั้งเว็บผ่าน ollama.com เพิ่ม คีย์เข้ารหัสด้วย Windows (DPAPI)
- ไม่ใช้ Google เพราะ API ค้นทั้งเว็บของ Google ปิดรับคนใหม่และประกาศเลิกวันที่ 1 มกราคม 2027
- `open_page` อ่านหน้าเว็บสาธารณะเป็นข้อความ ยาวแบ่งเป็นตอน เปิดได้เฉพาะที่อยู่จากผลค้น จากหน้าที่เปิดแล้ว หรือที่ผู้ใช้พิมพ์ ไม่เข้าที่อยู่ในบ้านหรือเครื่องนี้
- อ่านไม่ได้: หน้าที่ต้องล็อกอิน, เว็บที่ปฏิเสธโปรแกรม (HTTP 403), PDF, หน้าที่ต้องใช้ JavaScript
- คำค้นถูกตัดรหัสและอีเมลที่รู้จักก่อนส่ง กดลิงก์ในคำตอบเพื่อเปิดในเบราว์เซอร์ปกติ

### 3.15 คลังออฟไลน์

- ปุ่ม **คลัง ▾** เก็บหน้าเว็บที่ AI เปิดด้วย `open_page` ไว้ใน `library.db` (SQLite FTS5 แบบ trigram จึงค้นไทยได้โดยไม่ต้องตัดคำ) เปิดไว้ตั้งแต่แรก เก็บหน้าที่ AI เปิดล่าสุด 3,000 หน้า
- ผู้ใช้ใส่ที่อยู่เว็บแล้วกด "เริ่มเก็บ" ได้ เก็บเฉพาะหน้าใต้ที่อยู่นั้น ไม่เกิน 50, 200 หรือ 500 หน้า ทีละหน้า ห่างกันอย่างน้อย 1 วินาที ทำตาม robots.txt, noindex และ nofollow และหยุดเมื่อเว็บปฏิเสธ
- AI ใช้ `library_search` และ `library_read` ได้แม้ปิดค้นเว็บหรือไม่มีเน็ต เครื่องมือนี้มีให้เมื่อคลังไม่ว่าง โหมดทำเองไม่ใช้คลัง AI สั่งเก็บเว็บเองไม่ได้
- ไม่เก็บ: หน้าที่ต้องล็อกอิน, หน้าที่ต้องใช้ JavaScript, PDF, ลิงก์ที่มี `?`
- คลังตอบได้เฉพาะเรื่องที่เคยเก็บ และข้อมูลอาจเก่า ทุกผลมีวันที่เก็บ

### 3.16 ตั้งค่า เวอร์ชัน และอัปเดต

- ปุ่ม **ตั้งค่า** ล่างซ้าย หรือ Ctrl+, เลขเวอร์ชันอยู่ข้างปุ่มนี้และในหน้าตั้งค่า
- **ตรวจอัปเดต** ถาม GitHub Releases เมื่อกด หรือวันละครั้งตอนเปิดโปรแกรมถ้าเปิดสวิตช์ (ปิดไว้ตั้งแต่แรก) ไม่ส่งแชทหรือไฟล์ ไม่ดาวน์โหลดและไม่ติดตั้งเอง
- ที่อยู่ Ollama แก้ได้ แต่รับเฉพาะเครื่องนี้

### 3.17 ไอคอนข้างนาฬิกาและคีย์ลัด

- ปิดหน้าต่างแล้วโปรแกรมทำงานต่อ (เปิดไว้ตั้งแต่แรก) คลิกไอคอนเพื่อเปิดกลับ คลิกขวาเพื่อสั่งงาน เปิดปิดระบบ หรือออก ถ้ามีไฟล์ที่ยังไม่บันทึกจะถามก่อนออก
- แจ้งเตือนของ Windows ขึ้นเมื่อ AI ขออนุญาตหรือทำงานเสร็จ เฉพาะตอนที่ไม่ได้อยู่หน้าโปรแกรม
- คีย์ลัด 8 คำสั่ง กดได้จากทุกโปรแกรม ตั้งแต่แรกยังไม่ได้ตั้ง ต้องมี Ctrl, Alt หรือ Win ยกเว้น F1-F24 ไม่มีคีย์สำหรับอนุญาตคำสั่งของ AI โดยตั้งใจ
- โฟลเดอร์ข้อมูลหนึ่งชุดเปิดได้หนึ่งโปรแกรม เปิดซ้ำจะเรียกหน้าต่างเดิม

### 3.18 opencode (ทดลอง)

- ปุ่ม **opencode ▾** ในโปรเจกต์ ดาวน์โหลดครั้งเดียว (รุ่น 2.7.0 ราว 126 MB จาก GitHub ตรวจ SHA-256) เก็บที่ `%USERPROFILE%\Codex-AI-models` แล้วเปิดสวิตช์ ข้อความที่ส่งในโปรเจกต์จะให้ opencode ทำทั้งงาน แทนตัวเขียนโค้ดเดิม
- ยังใช้ตัวเดิมเมื่อ: แชททั่วไป, วางแผนอย่างเดียว, แนบรูป, สั่งสร้างรูป โหมดทำเองใช้ opencode เมื่อสวิตช์นี้เปิด ดู 3.19
- แก้ไฟล์และรันคำสั่งโดยไม่ถาม ห้าม: ลบไฟล์, เปลี่ยน Git, ออกนอกโปรเจกต์ และต่อเน็ตไม่ได้ (ตั้ง proxy ที่ไม่มีอยู่จริง) จึงติดตั้งแพ็กเกจไม่ได้
- โปรแกรมเปิด Ollama อีกตัวชั่วคราวต่อหนึ่งงาน จำกัด Context ไม่เกิน 32K ปิดเมื่องานจบ
- ย้อนได้: เทียบไฟล์ก่อนและหลังงาน รวมถึงงานที่กดหยุดกลางทาง ไฟล์เกิน 20 MB และโฟลเดอร์ที่โปรแกรมข้าม (`node_modules`, `build`, `dist`) ย้อนไม่ได้
- ไม่มีสัญญาณเกิน 15 นาที โปรแกรมหยุดให้ log อยู่ที่ `%APPDATA%\Codex-AI-offline\opencode\last.log`

### 3.19 คิวงาน 24/7 (ทำเองด้วย opencode)

- เปิดสวิตช์ opencode แล้วแผง **ทำเอง ▾** จะมีช่องเพิ่มงาน เพิ่มและลบได้ระหว่างทำ คิวเก็บแยกตามโปรเจกต์ที่ `%APPDATA%\Codex-AI-offline\queue` ปิดโปรแกรมแล้วไม่หาย แต่ต้องเปิดสวิตช์ทำเองใหม่
- ลำดับ: ไม่มีเทสต์หรือเทสต์ไม่ผ่าน = ให้ opencode จัดการก่อน (ทำไม่สำเร็จก็ไปต่อ) → งานของผู้ใช้ทีละงาน → หมดแล้วหางานปรับปรุงเอง ไม่พบงานจะพักแล้วหาใหม่ ไม่ต้องใส่คำสั่งเทสต์ โปรแกรมหาให้
- ทุกงาน: ทำ → โปรแกรมตรวจโค้ดและรันเทสต์ → opencode ตรวจงานตัวเองทีละข้อ → ตรวจซ้ำ พังให้แก้ไม่เกิน 2 ครั้ง ไม่ผ่านย้อนทั้งงาน ลบหรือข้ามเทสต์เดิมถือว่าไม่ผ่าน งานที่ AI คิดเองต้องผ่านการตรวจทานอีกชั้น
- opencode พัง ค้าง (เงียบ 15 นาที) หรือนานเกิน 30 นาที: ย้อนแล้วเริ่มงานนั้นใหม่ พลาด 3 ครั้งข้ามไปก่อน Ollama ล่ม: รอ 10 วินาทีถึง 5 นาทีแล้วลองใหม่ ไม่นับเป็นความผิดของงาน
- ใช้ Git: branch `ai-loop-...` หนึ่ง commit ต่องาน ไม่ push ต้องไม่มีงานที่ยังไม่ commit ก่อนเริ่ม ถ้าไฟดับกลางงาน ส่วนที่ค้างจะอยู่ใน `git stash`
- ห้ามแก้ไฟล์ในโปรเจกต์ระหว่างที่มันทำ เพราะโปรแกรมแยกไม่ออกว่าใครแก้ และอาจย้อนไปด้วย
- สรุปตอนหยุดอยู่ในแชท รายละเอียดอยู่ที่ `ai-log/LOOP.md`

### 3.20 AI สองตัวคุยกันเอง

- ใช้เองเมื่อเปิด opencode และมีโมเดลที่ใช้เครื่องมือได้อย่างน้อยสองตัว ช่อง **AI คู่คิด** เลือก "เลือกให้เอง (สองตัวคุยกัน)", "ไม่ใช้ (ตัวเดียวทำทุกอย่าง)" หรือระบุโมเดล โมเดลที่ไฟล์ใหญ่กว่าเป็นตัวนำเสมอ
- ตัวนำอ่านโค้ด พูดกับอีกตัว และจบด้วย JOB (ขั้นถัดไป), DONE (งานของผู้ใช้ครบ) หรือ PAUSE อีกตัวอ่านโค้ดแล้วตอบ AGREE หรือ OBJECT แย้งได้ 2 ครั้งต่อขั้น แล้วลงมือทำด้วย opencode ตัวนำตรวจ diff แล้วตอบ KEEP, FIX หรือ UNDO ตรวจได้ 3 ครั้งต่อขั้น
- ไม่มีหัวข้อตายตัว โปรแกรมเข้าร่วมแค่บอกข้อเท็จจริง (ไฟล์ไหนเปลี่ยน มีเทสต์ใหม่ไหม เทสต์ผ่านไหม) รันเทสต์ ย้อน และ commit งานใหญ่ของผู้ใช้ถูกแบ่งเป็นหลายขั้น ไม่เกิน 10 ขั้น
- บทคุย 30 ข้อความล่าสุดเก็บในไฟล์คิว คืนถัดไปคุยต่อจากเดิม
- การ์ดจอ 8 GB ใส่สองโมเดลพร้อมกันไม่พอ จึงสลับโหลดทุกครั้งที่เปลี่ยนคนพูด ช้ากว่าตัวเดียวชัดเจน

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
| ติดต่อ Ollama ไม่ได้ | กด **เปิด Ollama** ที่แถบบน หรือกด **เช็กอีกครั้ง** ในหน้าตั้งค่า |
| ไม่มีโมเดลให้เลือก | ยังไม่ได้โหลดโมเดล หรือมีแต่โมเดล cloud ซึ่งถูกซ่อน |
| AI ตอบแต่ไม่แก้ไฟล์ | โมเดลไม่รองรับเครื่องมือ หรือเปิด "วางแผนอย่างเดียว" อยู่ |
| ส่งรูปไม่ได้ | โมเดลไม่มี vision |
| คำตอบถูกตัด | เพิ่ม Context หรือใช้ `/compact` |
| ช้ามาก | ใช้โมเดลเล็กลง หรือลด Context ให้พอดีการ์ดจอ |
| ย้อนไฟล์ไม่ได้ | ไฟล์ถูกแก้หลังจาก AI แก้ โปรแกรมจึงไม่ทับ |
| `/review` บอกว่าไม่พบ Git | ติดตั้ง Git หรือ GitHub Desktop |
| สั่งสร้างรูปแล้ว AI แค่ตอบเป็นข้อความ | โมเดลไม่รองรับเครื่องมือ หรือปุ่ม "สร้างรูป" ยังไม่เป็นสีเขียว |
| อ่านภาษาไทยไม่ออกเสียง | เพิ่มเสียงไทยใน Windows จากปุ่มในแผง System TTS |
| มือถือเปิดหน้าไม่ได้ | ต้องอยู่ Wi-Fi เดียวกัน และดู Windows Firewall |
| หาหน้าต่างไม่เจอ | คลิกไอคอนข้างนาฬิกา อาจอยู่ในลูกศร ^ หรือเปิดโปรแกรมซ้ำ |
| คีย์ลัดกดไม่ติด | โปรแกรมอื่นใช้คีย์ชุดนั้นอยู่ หน้าตั้งค่าจะบอก |
| หน้าจอผิดปกติ | เปิดด้วย `--graphics=software` |
| อื่น ๆ | ดู `app.log` |

## 6. สร้างและทดสอบ

- เทสต์: `run_tests.ps1` ใช้ Ollama ปลอม ไม่ต้องมีโมเดล
- สร้าง: `build_release.ps1` ได้ `dist\CodexAIOffline` และตัวติดตั้งใน `installer\`
- เลขรุ่นอยู่ที่เดียวใน `codex_offline/__init__.py`
- โฟลเดอร์ข้อมูลใหม่ต้องเพิ่มใน `datas` ของ `build_exe.spec` และไฟล์ QML ใหม่ต้องเพิ่มใน `qmldir`
- โปรแกรมเสริม: รัน `tools/fetch_third_party.py` ก่อนสร้าง ตัวติดตั้งจะมีตัวเลือก "ตัวสร้างรูป" (เลือกไว้แล้ว) ไม่มี VB-CABLE เพราะสัญญาอนุญาตห้ามรวมในตัวติดตั้งอื่นถ้าผู้เขียนไม่ได้ตกลง ผู้ใช้ติดตั้งเองจาก vb-cable.com
- ตัวติดตั้งใช้แบบเดียวกับโปรแกรมฐาน และปิด Codex AI Offline ที่เปิดอยู่ให้เองก่อนติดตั้งหรือถอน ไฟล์ที่แก้ค้างในโปรแกรมและยังไม่บันทึกจะหาย
- ตัวติดตั้งยังไม่มีลายเซ็นดิจิทัล Windows อาจเตือน

## 7. กติกาเมื่อแก้โค้ด

1. แก้ให้น้อยที่สุด และเพิ่มเทสต์ให้พฤติกรรมใหม่
2. ห้ามแตะหน้าจอจากเธรดทำงาน ให้ส่งเหตุการณ์ผ่าน `Backend._post`
3. ไม่เพิ่มการต่อเน็ต ยกเว้นการดาวน์โหลดโมเดลรูปที่ผู้ใช้กดเอง การค้นเว็บที่ผู้ใช้เปิดสวิตช์เอง การเก็บเว็บที่ผู้ใช้กดเอง และการตรวจอัปเดตที่ผู้ใช้กดหรือเปิดสวิตช์เอง
4. คำสั่งของ AI ต้องถามผู้ใช้ ยกเว้นเมื่อผู้ใช้เปิดสวิตช์ "รันคำสั่งโดยไม่ต้องถาม" เอง ซึ่งคำสั่งที่ `core/risk.py` จับได้ยังต้องถาม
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
| `/image` | สร้างรูป |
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
| `create_image` | prompt, shape | Make a picture and show it to the user. Not for sexual pictures or for fakes of real people. | ไม่ได้ |
| `web_search` | query, news | Search the internet. Returns titles, addresses and short extracts; read a good one with open_page. | ได้ |
| `open_page` | url, part | Read a web page from the search results, from another page or from the user. | ได้ |
| `library_search` | query | Search the web pages saved on this PC. Works without internet. Read a good result with library_read and name its address as the source. | ได้ |
| `library_read` | url, part | Read a saved web page found with library_search. | ได้ |

## ภาคผนวก ค. ค่าเริ่มต้นใน settings.json

| คีย์ | ค่า |
|---|---|
| `url` | `"http://127.0.0.1:11434"` |
| `model` | `""` |
| `num_ctx` | `16384` |
| `think` | `false` |
| `auto_edit` | `false` |
| `auto_run` | `false` |
| `opencode` | `false` |
| `plan_only` | `false` |
| `run_as_admin` | `false` |
| `tts_off` | `[]` |
| `tts_mic` | `[]` |
| `tests` | `{}` |
| `remote` | `false` |
| `remote_phones` | `[]` |
| `log_off` | `[]` |
| `workspace` | `""` |
| `talk` | `false` |
| `read_aloud` | `false` |
| `autocomplete` | `false` |
| `hooks` | `{}` |
| `mcp` | `false` |
| `loop_goals` | `{}` |
| `loop_partner` | `""` |
| `web` | `false` |
| `web_key` | `""` |
| `library` | `true` |
| `update_auto` | `false` |
| `update_last` | `""` |
| `to_tray` | `true` |
| `notify` | `true` |
| `keys` | `{}` |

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
| `codex_offline/core/agent.py` | The coding agent: model -> tools -> model ... until the model answers without a tool. | tool_of, system_prompt, size_of, fit, plan_text, remind, with_images, extra_arguments, arguments_of, Agent |
| `codex_offline/core/check.py` | Finds what a change broke, without running any code: syntax, unknown names, and names other files still use. | Module, new_problems |
| `codex_offline/core/commands.py` | What the user can type in the question: /commands and @files. | Request, custom, expand, help_text, suggest |
| `codex_offline/core/complete.py` | Code completion in the editor: what belongs at the cursor. | clean, complete |
| `codex_offline/core/elevation.py` | Running the app with administrator rights. Windows asks the user (UAC), not us. | is_admin, command, start_as_admin |
| `codex_offline/core/git.py` | Git for the project: reading uncommitted changes, and the branch of the loop. | find_git, environment, start_branch, set_aside, ignored, commit, changes |
| `codex_offline/core/hotkeys.py` | Keyboard keys that work in every program (RegisterHotKey). From Streamer Suite. | tidy, problem, codes, key_name, HotkeyListener |
| `codex_offline/core/images.py` | Making pictures on this PC with stable-diffusion.cpp and the Z-Image-Turbo model. | engine, model_folder, missing, fetch, download, draw, new_name |
| `codex_offline/core/library.py` | Web pages kept on this PC and found again without internet. | Library, collect |
| `codex_offline/core/loop.py` | The AI improves a project by itself, round after round, until the user turns it off. | Broken, guard, past, tasks_in, verdict, Loop, keep_awake |
| `codex_offline/core/mcp.py` | Tools of other programs over the Model Context Protocol (stdio servers only). | read_config, create_config, Server, Servers |
| `codex_offline/core/night.py` | opencode works day and night: first the jobs of the owner, then improvements it finds itself. | Stumbled, Queue, weakened, Night |
| `codex_offline/core/ollama.py` | Small Ollama client (standard library only), based on Streamer Suite's core/local_ai.py. | OllamaError, OllamaUnavailable, Cancelled, CancelToken, parse_url, is_cloud, OllamaClient |
| `codex_offline/core/opencode.py` | Lets opencode (https://opencode.ai, MIT) do a whole job by itself, with a model of Ollama on this PC. | Unready, folder, program, download, config, Server, row, run |
| `codex_offline/core/pair.py` | Two models work on a project day and night, and decide everything by talking to each other. | choice, Pair |
| `codex_offline/core/process.py` | Starting other programs from the packaged EXE. | clean_env, popen |
| `codex_offline/core/project.py` | What a project tells the AI: its rules file, and a guess of its test command. | rules_file, read_rules, create_rules, hook_command, suggest_test |
| `codex_offline/core/remote.py` | Remote control from a phone on the same home network, as a small web page. | home_address, own_addresses, digest, Pairing, RemoteServer |
| `codex_offline/core/risk.py` | Which commands are still asked about when the user lets the AI run commands without asking. | risk |
| `codex_offline/core/semantic.py` | Finding code by meaning, with an embedding model of Ollama. The index stays on this PC. | Index |
| `codex_offline/core/single.py` | One running copy for each data folder: a second start only brings the first window back. | Single |
| `codex_offline/core/speech.py` | Reads the AI's answers aloud with the voices of Windows. Nothing here uses the internet. | has_thai, pieces, Reader |
| `codex_offline/core/store.py` | Settings and saved chats: JSON files in %APPDATA%\Codex-AI-offline. | data_dir, Store, new_session |
| `codex_offline/core/update.py` | Asks GitHub whether a newer version was released. It never downloads or installs anything. | number, newest, is_newer |
| `codex_offline/core/voice.py` | System TTS: short spoken notices, so the user need not watch the window. | find_cable, play, Voice |
| `codex_offline/core/web.py` | Our own web search: asks several open sources at once and ranks the answers, without an account. | public_address, fetch, decode, readable, mwmbl, wikipedia, stackoverflow, github, hackernews, topic, news, ollama, words_of, pieces_of, likeness, part_of, rank, Web, lock_key, unlock_key |
| `codex_offline/core/worklog.py` | The project's work log and memory: Markdown files that people, Git and the AI can read. | clean, record, today, append, newest, recall, note, create_memory |
| `codex_offline/core/workspace.py` | The project folder the AI works in: reading, searching, changing files, running commands. | ToolError, TextFile, Change, decode, Workspace |
| `codex_offline/ui/app.py` | Starts Qt Quick and shows the window. | OfflineNetwork, setup_logging, create, self_test, hand_over, main |
| `codex_offline/ui/backend.py` | Everything QML talks to: chat, project files, editor, settings. | Backend |
| `codex_offline/ui/models.py` | List model for QML views, based on Streamer Suite's gui/qt/models.py. | RowsModel |
| `codex_offline/ui/text.py` | Chat text for QML: split into prose and code, and colour code. | safe_markdown, segments, Highlighter |
| `codex_offline/ui/tray.py` | The icon beside the clock, like the one of Streamer Suite: the app goes on working while its window is hidden. | Tray |
