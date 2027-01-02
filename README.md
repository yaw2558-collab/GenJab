# เจนจ๊าบ GenJab

โปรแกรม Windows สำหรับเจนรูปจากข้อความด้วย **SD-Turbo / SDXL-Turbo / Anima Turbo / Anima Base / Anima Aesthetic / MOSS Image SFT / Ideogram 4.6**
ผ่าน **sd-cli.exe**
(stable-diffusion.cpp + Vulkan — ตัวเดียวกับที่แอป Amuse ใช้)
รันบนการ์ดจอ AMD ได้เลย เบากว่า Amuse ใช้งานออฟไลน์ได้

UI โทนดาร์ก: แผงควบคุมซ้าย (prompt / negative / โมเดล / ขนาด / steps / CFG / seed / จำนวนรูป)
+ จอแสดงรูป + แถบแกลเลอรีรูปที่เคยเจนด้านล่าง (กดดูย้อนหลังได้)
+ โหมด "แปลงรูป" (ปุ่มเจนรูป/แปลงรูปบนแผงซ้าย): เลือกรูปต้นฉบับ + สไตล์เทศกาล (สงกรานต์/ลอยกระทง/งานวัด/Diwali/Holi/คาร์นิวัล) + ความแรงแปลงรูป แล้วกดแปลงรูป (ใช้กับโมเดลรูปเท่านั้น) + ติ๊ก "คงหน้าเดิม" ได้ถ้าใช้โมเดล SDXL-Turbo/Base (ใช้ IP-Adapter คงใบหน้าจากรูปต้นฉบับ)
+ ปุ่ม "ทำภาพขยับได้" ท้ายแผงแปลงรูป: ใช้โมเดล Wan2.2 5B ทำรูปต้นฉบับเป็นคลิป (เลือกความยาว 1–120 วินาที โปรแกรมเจนทีละท่อนสั้น ๆ แล้วต่อให้เอง ยิ่งยาวยิ่งใช้เวลานาน — พิมพ์ prompt บอกด้วยว่าอยากให้อะไรขยับ)
+ ปุ่ม "ลบรูปนี้" เหนือจอแสดงรูป (ถามยืนยันก่อน ส่งลงถังขยะ กู้คืนได้)
+ ปุ่ม "ส่งไป Flow" ข้างปุ่มลบ: ก๊อปรูปที่โชว์อยู่ไปโฟลเดอร์ `flow/` แล้วเปิด flow.google.com ให้ลากรูปเข้าไปทำวิดีโอต่อ
+ ปุ่ม "ส่งไป KinoLocal" ข้างปุ่ม Flow: ก๊อปรูปที่โชว์อยู่ไปโฟลเดอร์ `kinolocal/` แล้วเปิดเว็บ KinoLocal Studio ให้ลากรูปเข้าไปใส่ Motion Brush / 3D Parallax ต่อ
+ ปุ่ม "ส่งไปทำ 3D" ข้างปุ่ม KinoLocal: ส่งรูปที่โชว์อยู่ไปขึ้นโมเดล 3D — เลือก engine ที่เมนูข้างปุ่มได้: **3D ในเครื่อง (ฟรี)** ทำด้วย TripoSR + Blender ในเครื่อง (ติดตั้งก่อนครั้งเดียว ดูหัวข้อ "ทำ 3D ในเครื่องฟรี" — เสร็จโชว์พรีวิว 4 มุมบนจอ GenJab เลย ได้ไฟล์ `.glb` + `.stl` สเกลพร้อมพิมพ์ 100 มม) หรือ **Meshy API** แบบเดิมผ่าน meshy-cli (เช็คราคาแบบ dry-run ก่อนถามยืนยัน แล้วทำในพื้นหลัง เสร็จเปิดไฟล์ .glb ในแอป Meshy ให้เอง — ต้องมี meshy-cli (`npm install -g meshy-cli`) + ล็อกอิน (`meshy auth login`) มีค่าเครดิต (~30 ต่องาน))
+ ทุกรูปที่เจนฝังค่าที่ใช้ไว้ในไฟล์ PNG (prompt / negative / โมเดล / ขนาด / steps / CFG / seed / LoRA / ค่าแปลงรูป) — กดรูปในแกลเลอรีแล้วกด **"ใช้ค่ารูปนี้"** ค่าทั้งหมดกลับมาที่แผงซ้าย กดเจนซ้ำได้เลย (ไม่ฝังที่เก็บรูปของเครื่อง; มีบรรทัด `parameters` แบบ A1111 ให้โปรแกรมอื่นอ่านด้วย — รูปที่เจนก่อนมีฟีเจอร์นี้ไม่มีค่าให้ดึง)
+ **ค้นหาและติดดาวรูปเก่า** (แถวเหนือแกลเลอรี): พิมพ์คำจาก prompt / ชื่อไฟล์ / โมเดล / LoRA / seed (หลายคำ = ต้องเจอทุกคำ, Esc = ล้าง), กรองตามโมเดล, ติ๊ก "★ เท่านั้น", ปุ่ม ◀ ▶ เปิดดูรูปเก่าทีละ 40 รูป — กด ☆ หน้าชื่อรูปเพื่อติด/ถอดดาว (เก็บใน `genjab_stars.json` ในโฟลเดอร์รูป ไม่แก้ไฟล์รูป); ค้นเฉพาะโฟลเดอร์เก็บรูปปัจจุบัน ไม่รวมโฟลเดอร์ย่อย; ค้นด้วยคำไทยได้กับรูปที่แปลจากไทยหลังมีฟีเจอร์นี้
+ ปุ่ม **"ขยายรูป"**: ขยายรูปที่โชว์อยู่ด้วย ESRGAN (ผ่าน `sd-cli -M upscale`) เซฟเป็น `ชื่อเดิม_up.png` ไม่ทับของเดิม — ต้องมีโมเดลใน `models/upscale/` (ดูด้านล่าง) — ถ้าโหลดโมเดล upscale แบบ .safetensors/.gguf ไว้ใน Amuse (เช่น Kandinsky ImageSR) โปรแกรมเห็นเองไม่ต้องก๊อปมา
+ **แก้เฉพาะจุด (inpaint)** ในโหมดแปลงรูป: กด "ระบาย..." แล้วระบายส่วนที่อยากเจนใหม่ (คลิกซ้าย = ระบาย, คลิกขวา = ลบ, ปรับขนาดแปรง / ล้าง / กลับด้านได้) กด "ใช้มาสก์นี้" แล้วกดแปลงรูป — ส่วนที่ไม่ได้ระบายคงเดิม (ความแรง ~0.8 จะเห็นการเปลี่ยนชัด) เปลี่ยนรูปต้นฉบับแล้วมาสก์ล้างให้เอง
+ **โหมด "แก้รูป"** (ปุ่มที่ 3 บนแผงซ้าย): เลือกรูปแล้วพิมพ์คำสั่ง เช่น "ใส่ผ้าพันคอสีแดงให้แมว" — โมเดลเห็นรูปเดิม ส่วนที่ไม่ได้สั่งจึงคงเดิม, ใส่รูปอ้างอิงเพิ่มได้ 3 รูป (ในคำสั่งเรียก "second image", "third image"), ระบายมาสก์เพื่อล็อกพิกเซลนอกจุดที่แก้ได้ — ใช้ Fibo 2.0 Turbo (สลับโมเดลให้เอง ออกจากโหมดแล้วคืนตัวเดิม); CLI: `python generate.py "make the cat wear a red scarf" --init-img in.png --edit [--ref b.png] [--mask m.png]`
+ **เลือกการ์ดจอ** (แท็บ "ตั้งค่า" เมนู "การ์ดจอ" ใต้ Engine): Auto / ชื่อการ์ดแต่ละใบ (อ่านชื่อไม่ได้ขึ้น "ใบที่ 1/2") / 2 ใบ (ตัวอ่าน prompt ไปใบที่สอง) — มีผลกับรูปถัดไป จำค่าไว้และชนะค่า `GENJAB_BACKEND` ใน run.bat; ยังไม่เคยเลือก = ใช้ตาม run.bat
+ **โหลดโมเดลค้างไว้** (ติ๊กใต้เมนู Engine, เปิดไว้เป็นค่าเริ่ม): ใช้ `sd-server.exe` ที่มากับ sd.cpp/Amuse 4.0 เก็บโมเดลไว้ในการ์ดจอ รูปถัดไปไม่ต้องโหลดใหม่ (sd-turbo ~1 วิ/รูป จาก ~5–7 วิ) ได้รูปเหมือนเดิมทุกพิกเซล — ไม่ได้ใช้ 10 นาทีปิดเองคืน VRAM; ปิดติ๊กแล้วจะเห็น **ภาพระหว่างเจน** ทีละ step บนจอใหญ่แทน
+ **แปลไทยเป็นอังกฤษในเครื่อง** (ติ๊กใต้ช่องคำบรรยาย): พิมพ์ไทยได้เลย กดเจนแล้วโปรแกรมแปลด้วย Qwen3-4B ผ่าน llama.cpp ของ Amuse 4.0 (ไม่ใช้เน็ต) ใส่คำแปลแทนในช่องแล้วเจนต่อให้ — ต้องมี `models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf` (หรือ LFM3/Granite/Qwen4 .gguf)
+ **คุมโครงด้วยรูป (ControlNet · SDXL)** ในโหมดเจนรูป: เลือกรูปอ้างอิง + ชนิด (canny = เส้นขอบจากรูปถ่าย, scribble = ภาพวาดเส้น, depth/openpose = แผนที่ที่ทำมาแล้ว) + ความแรง — ต้องมีไฟล์ ControlNet SDXL ใน `models/controlnet/`
+ ปุ่ม **"ใส่เพลง"** บนแถบบน: เจนเพลงประกอบให้คลิปล่าสุด (หรือเลือกไฟล์ .webm/.mp4) จากคำบรรยาย (ไทยได้) ด้วย Stable Audio 3 ผ่าน audio.cpp ของ Amuse 4.0 แล้วรวมเข้าคลิปให้ (เฟดเข้า/ออก ยาวเท่าคลิป สูงสุด 120 วิ) เซฟเป็น `ชื่อเดิม_music.webm` ไม่ทับของเดิม — ต้องมี `models/audio/stable-audio-3-small-music-q8_0.gguf` (หรือ f16) และใช้ ffmpeg ที่มากับ Amuse ได้
+ ปุ่ม **"สไลด์โชว์"** บนแถบบน: เลือกรูปหลายใบทำเป็นคลิป .mp4 (รูปละ 3 วิ ปรับขนาดใส่กรอบดำให้ไม่ยืด) แล้วกด "ใส่เพลง" เพิ่มเสียงต่อได้เลย
+ **คงหน้าเดิม** สลับไป engine ที่ยังมี IP-Adapter ให้เอง (sd-cli ของ Amuse 4.0 ถอดออกแล้ว — ต้องมี `sdcli-1106/`)

## วิธีรัน

ดับเบิลคลิก `dist\GenJab.exe` (บิลด์ไว้ให้แล้ว — ยังต้องมีแอป Amuse + ไฟล์โมเดลในเครื่องนี้อยู่ดี)
หรือดับเบิลคลิก `run.bat` (มันจะเรียก venv ให้เอง แบบไม่มีหน้าต่างดำ — ถ้าเปิดไม่ขึ้นดู `error.log`)

## Backend คู่ (Local + Cloud ในจุดเข้าเดียว)

ดับเบิลคลิก `run_genjab.bat` (หรือ `python genjab.py`) — หน้าแรกให้เลือก backend
**เครื่องนี้ (Local)** หรือ **คลาวด์ (Cloud)** แล้วสลับฝั่งได้ตลอดด้วยปุ่มในแอป
("สลับไปคลาวด์" / "สลับไปเครื่องนี้") ไม่ต้องปิดเปิดใหม่เอง
(`--local` / `--cloud` ข้ามหน้าเลือก, จำฝั่งล่าสุดไว้ใน `dual_settings.json`)

## อัพเดตอัตโนมัติตอนเปิดเครื่อง

Scheduled Task `GenJabUpdate` สั่งรัน `check_updates.py` ทุกครั้งที่ล็อกอิน
(หน่วง 2 นาทีให้เน็ตพร้อม) — อัปโค้ด (`git pull`, ข้ามถ้ามีงานค้าง) +
โหลดบิลด์ sd-cli `master-N` ใหม่ (เช็คพื้นที่ดิสก์ + ตรวจ sha256 + เทียบแฟล็ก + เจนทดสอบก่อนสลับ
env ของเก่าเก็บไว้ถอยกลับได้) ดูผลที่ `update.log` (มีอะไรเปลี่ยนจะมีแจ้งเตือน
Windows) — รันมือ: `python check_updates.py --check` (ดูอย่างเดียว),
`--git-only`, `--sdcli-only`, `--skip-smoke`, `--no-switch`
(รันซ้อนกันไม่ได้ — มี `update.lock` กันไว้ รอบที่สองข้ามเอง ล็อกค้างจากโปรเซสที่ตายแล้วยึดคืนให้เอง)

## ให้ AI อื่นสั่งเจนรูป (MCP server)

`mcp_server.py` เปิด GenJab เป็น MCP server แบบ stdio ให้ Claude Desktop / Muse ฯลฯ เรียกได้ —
ใส่ในไฟล์ตั้งค่าของ client เช่น `claude_desktop_config.json`:

```json
"genjab": {"command": "C:\\Users\\yaw25\\GenJab\\.venv\\Scripts\\python.exe",
           "args": ["C:\\Users\\yaw25\\GenJab\\mcp_server.py"]}
```

tool: `generate_image` (รวม LoRA / hires / โมเดล ComfyUI), `transform_image` (แปลงรูป + มาสก์), `edit_image` (แก้ตามคำสั่ง + รูปอ้างอิง),
`upscale_image`, `remove_background`, `list_models` (ดึงจาก `model_catalog.py` ซ่อนตัวที่ไฟล์ไม่ครบ),
`list_loras`, `list_upscalers` — รูปเซฟใน `out/mcp/` ฝังค่าที่ใช้เจนไว้ (กด "ใช้ค่ารูปนี้" ในแอปได้),
รับแค่ชื่อไฟล์ (เขียนนอกโฟลเดอร์ไม่ได้), งานรันทีละงานไม่แย่งการ์ดจอ — เทส: `test_mcp_server.py`

## หน้าเว็บในบ้าน (สั่งเจนจากมือถือ/โน้ตบุ๊ก)

`web_app.py` ให้เครื่องที่มีการ์ดจอเป็นเซิร์ฟเวอร์ — อุปกรณ์อื่นเปิดผ่านเบราว์เซอร์ ไม่ต้องลงแอป
เจนรูปจากข้อความได้ทุกโมเดล/LoRA ที่มีไฟล์ในเครื่องนั้น มีคิว ยกเลิกได้ ดู/ดาวน์โหลดรูป และดึงค่าของรูปเดิมกลับมาใช้
พิมพ์ prompt ไทยได้ — แปลเป็นอังกฤษในเครื่อง (`local_llm.py` ตัวเดียวกับแอป ไม่ส่งออกเน็ต) ต้นฉบับไทยเก็บไว้กับรูป

**ตั้งครั้งแรกที่เครื่องเซิร์ฟเวอร์**

1. `git pull` แล้วดับเบิลคลิก `run_web.bat` — หน้าต่างจะบอกที่อยู่ (เช่น `http://192.168.1.50:8765`) กับรหัสผ่านที่สุ่มให้
2. Windows Firewall ถาม → ติ๊กเฉพาะ **Private networks** แล้ว Allow (Wi-Fi/LAN บ้านต้องตั้งเป็น Private ใน Settings > Network)
3. Settings > System > Power → ตั้ง Sleep เป็น Never (ปิดจอได้)
4. มือถือ/โน้ตบุ๊กที่ต่อเครือข่ายเดียวกัน เปิดที่อยู่ในข้อ 1 แล้วใส่รหัสผ่าน (จำไว้ 90 วัน) — มือถือกด "เพิ่มไปยังหน้าจอหลัก" ได้
5. แนะนำให้จอง IP เครื่องนี้ในเราเตอร์ ที่อยู่จะได้ไม่เปลี่ยน

**`web_settings.json`** (สร้างเองตอนเปิดครั้งแรก ไม่ขึ้น git; แก้แล้วปิดเปิดใหม่)

- `password` — เปลี่ยนแล้วทุกเครื่องต้องล็อกอินใหม่
- `out_dir` — ที่เก็บรูป ว่าง = โฟลเดอร์ `web` ในที่เก็บรูปของแอป; NAS ใส่แบบ `"\\\\192.168.1.51\\personal_folder\\genjab\\web"`
  (ใน JSON ต้องพิมพ์ `\` ซ้ำสองตัว) — NAS หลุดจะเก็บที่ `out/web/` แทน รูปไม่หาย

**ควรรู้**

- เป็น http ธรรมดา: **อย่าเปิดพอร์ตที่เราเตอร์** — ใช้นอกบ้านให้ลง Tailscale ทั้งสองฝั่ง แล้วเปิด `http://<IP ของ Tailscale>:8765`
- ทุกคนที่มีรหัสเห็นรูปที่สั่งจากเว็บทั้งหมด (ไม่เห็นรูปอื่นในเครื่อง)
- ใช้การ์ดจอตามที่เลือกไว้ในแอป; แอป/เว็บ/MCP ใช้คิวการ์ดจอเดียวกัน (`gpu_lock.py`) — สั่งพร้อมกันได้ ใครมาทีหลังรอแล้วเริ่มเอง
- มีคนสั่งจากเว็บ: เครื่องนี้ขึ้นแจ้งเตือนมุมจอ (โมเดล จำนวนรูป IP ผู้สั่ง) และแอปขึ้นป้าย "หน้าเว็บกำลังเจน" ใต้สถานะ; ไม่อยากให้เด้งใส่ `"notify": false` ใน `web_settings.json`
- คิวกันชนได้เฉพาะ GenJab — ComfyUI/Amuse/เกม/เทรน LoRA ที่เปิดเองไม่อยู่ในคิว
- เทส: `test_web.py`

## Backend ComfyUI (เอนจินที่สอง — เฟส 1: txt2img ตระกูล checkpoint)

เจนผ่าน ComfyUI Server ที่รันบน ROCm แทน sd-cli — ได้ ecosystem ฝั่ง ComfyUI
(เครื่องนี้รันใน WSL: `cd ~/ComfyUI && ./start-comfy.sh` เปิด `http://127.0.0.1:8188`)

```
python generate.py "a cat astronaut" --backend comfy --comfy-ckpt juggernaut-xl --steps 8 --cfg 2 -o out/comfy.png
```

- GUI: เลือกโมเดลท้าย `(ComfyUI)` ในเมนูได้เลย (Juggernaut XL / Illustrious XL v1 / NoobAI XL / SD3.5 Large / SD 1.5) + เลือก LoRA `ganjad-style-sdxl` ทั้ง 3 ตัวได้ (ไฟล์ต้องมีคู่บน server) + โหมดแปลงรูป (ไม่รวมคงหน้าเดิม) ใช้ได้ — วิดีโอ/คงหน้าเดิมยังใช้ sd-cli อย่างเดิม
- ที่อยู่ server เปลี่ยนผ่าน env `GENJAB_COMFY_URL` (ค่าเริ่ม `http://127.0.0.1:8188`)
- **สตาร์ทอัตโนมัติ**: server หลักไม่ติด GenJab สั่งรัน `cd ~/ComfyUI && ./start-comfy.sh`
  ใน WSL ให้เอง (detached รันค้างต่อแม้ปิด GenJab) — URL อื่นต้องเปิด server เอง
- ไฟล์: `comfy_client.py` (คุย API ด้วย urllib ล้วน), `comfy_workflows/sdxl_t2i.json` (template), `test_comfy.py` (mock ไม่ต้องมี server)

## ทำ 3D ในเครื่องฟรี (Local 3D) — รูป→โมเดล + พรีวิวในแอป

ปุ่ม "ส่งไปทำ 3D" โหมด **3D ในเครื่อง (ฟรี)**: ส่งรูปที่โชว์อยู่ไปเจน mesh ด้วย
**TripoSR** (MIT ฟรี ไม่ต้องมีบัญชี) แล้ว **Blender ทำงานเบื้องหลัง**
(ไม่เปิดหน้าต่าง): ตรวจขนาด/รูรั่ว/ขอบไม่ตัน → ซ่อมเบื้องต้น (merge จุดซ้ำ +
ลบเศษ + ตั้ง normal) → export `.glb` (สเกลเดิม) + `_print.stl` (สเกลพร้อมพิมพ์
ด้านยาว 100 มม) → เรนเดอร์พรีวิว 4 มุมโชว์บนจอ GenJab — ไฟล์อยู่ใต้
`out/local-3d/ชื่อรูป/` (จะเปิด `.glb` ต่อในแอปอื่นเองก็ได้)

ติดตั้งครั้งเดียวต่อเครื่อง (ต้องใช้เน็ต ~3GB — เสร็จแล้วเจนออฟไลน์ได้):

```
python setup_local3d.py
```

ได้ `local3d-env/` (torch CPU + ไลบรารี) + `local3d-src/TripoSR/` +
`models/3d/triposr/` (โมเดล 1.7GB) — ทั้งหมด local only ไม่ลง git;
`torchmcubes` ใช้ wheel ที่บิลด์ไว้ให้ (`local3d_wheels/`) ไม่ต้องมี Visual Studio
(ถ้า wheel ใช้ไม่ได้สคริปต์จะ build จากซอร์สเอง — ต้องมี VS C++)

- Blender ใช้ตัว Steam (`E:\SteamLibrary\steamapps\common\Blender`) ก่อน,
  ถ้าไม่มีใช้ `C:\Program Files\Blender Foundation\Blender 5.2`, เปลี่ยน path
  ผ่าน env `GENJAB_BLENDER` — เครื่องบ้านที่ Blender อยู่คนละที่ตั้งตัวนี้
- คุณภาพหยาบกว่า Meshy API (TripoSR โมเดลเล็ก) — รูปที่ได้งานดีสุดคือวัตถุเดี่ยว
  เต็มตัวบนพื้นหลังเรียบ (รูปซูมหน้าแน่น ๆ ได้งานแบน); วัดจริงเครื่อง 8060S
  เจน ~46 วิ + Blender ~12 วิ รวมไม่ถึงนาทีต่อรูป
- ไฟล์: `local3d_gen.py` (ท่อเรียก TripoSR/Blender 4 ขั้น — ไม่แตะ Tk),
  `blender_3d/check_fix_export.py` + `blender_3d/render_preview.py` (สคริปต์ bpy
  คืน `GENJAB_JSON`), `setup_local3d.py`, `test_local3d.py` (mock 13 เคส)

## เจนจ๊าบคลาวด์ (GenJab Cloud) — เจนผ่าน API ออนไลน์

แอปแยกอีกตัว ไม่ต้องมีการ์ดจอ / Amuse / ไฟล์โมเดล — ส่ง prompt ไปเจนบนคลาวด์แล้วเซฟรูปลง `cloud_out/`

```
.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\python.exe cloud_app.py
```
(หรือดับเบิลคลิก `run_cloud.bat` — บิลด์ exe: `pyinstaller --noconfirm --onefile --windowed --name GenJabCloud cloud_app.py`)

| ผู้ให้บริการ | คีย์ | ขอคีย์ที่ | หมายเหตุ |
|---|---|---|---|
| Pollinations | ไม่ต้อง (ใส่ token ได้) | auth.pollinations.ai | ฟรี โมเดล flux / turbo, รองรับ negative |
| OpenAI | `OPENAI_API_KEY` | platform.openai.com/api-keys | gpt-image-1 — ขนาด 1024² / 1024x1536 / 1536x1024 |
| Google Gemini | `GEMINI_API_KEY` | aistudio.google.com/apikey | gemini-2.5-flash-image |
| Stability AI | `STABILITY_API_KEY` | platform.stability.ai | core / ultra / sd3.5-large, รองรับ negative + seed |

- ใส่คีย์ในช่อง "คีย์ API" (แยกจำรายเจ้า) หรือตั้งตัวแปรระบบตามตาราง — ช่องโมเดลพิมพ์ชื่อรุ่นใหม่เองได้
- **คีย์ที่พิมพ์ในแอปเก็บเป็นข้อความธรรมดาใน `cloud_settings.json`** (ถูก ignore จาก git แล้ว) — ถ้าไม่อยากให้เก็บ ใช้ตัวแปรระบบแทน
- **พิมพ์ prompt ภาษาไทยได้**: ติ๊ก "แปลไทย→อังกฤษด้วย Meta Llama" แล้วใส่คีย์ Meta Llama API (ขอที่ llama.developer.meta.com หรือตั้งตัวแปร `LLAMA_API_KEY`) — แปลเฉพาะตอนมีอักษรไทย (prompt อังกฤษไม่ยิง Llama), เจนซ้ำด้วยข้อความเดิมใช้คำแปลเดิมไม่เสียค่าแปลซ้ำ, รูปเก็บทั้งข้อความไทย (`prompt`) และคำแปล (`prompt_en`) — เปลี่ยนรุ่น Llama ได้ด้วยตัวแปร `LLAMA_MODEL` (ค่าเริ่ม `Llama-4-Maverick-17B-128E-Instruct-FP8`)
- สัดส่วน 1:1 / 3:4 / 4:3 / 9:16 / 16:9, จำนวน 1–4 รูป, seed (-1 = สุ่ม)
- ทุกรูปฝังค่าที่ใช้ใน PNG (คีย์ `genjab_cloud` + `parameters`) — กดรูปในแกลเลอรีแล้วกด "ใช้ค่ารูปนี้" เจนซ้ำได้
- เจ้าที่เสียเงิน (OpenAI / Gemini / Stability) คิดเงินต่อรูปตามราคาของแต่ละเจ้า
- ไฟล์: `cloud_app.py` (หน้าต่าง), `cloud_providers.py` (ยิง API — ใช้แค่ urllib), `cloud_core.py` (จำค่า/เซฟรูป), `cloud_translate.py` (แปลไทยด้วย Llama), `test_cloud.py` (เทสแบบจำลองเน็ต)

## วิธีบิลด์ exe เอง

```
.venv\Scripts\pip.exe install pyinstaller
.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name GenJab app.py
```
ไฟล์ออกที่ `dist\GenJab.exe` (`dist/ build/ *.spec` ถูก ignore จาก git แล้ว)

## วิธีทำไฟล์ติดตั้ง (setup.exe)

```
powershell -ExecutionPolicy Bypass -File installer\build.ps1
```

ได้ไฟล์ใน `installer\Output\` (`setup.exe` + ไฟล์ `.bin` รวม ~5GB — ห่อ sd.cpp
runtime + โมเดล SD-Turbo มาด้วย) ก๊อปทั้งโฟลเดอร์ไปติดตั้งเครื่องอื่นได้เลย
ไม่ต้องมี Amuse/Python พร้อมไฟล์ zip ไฟล์เดียว (`installer\GenJab-Setup-*.zip`) สำหรับก๊อปไปเครื่องอื่น
ติดตั้งแบบ per-user ที่ `%LocalAppData%\GenJab` ไม่ต้องสิทธิ์แอดมิน

เงื่อนไขเครื่องที่บิลด์: มี venv, มีแอป Amuse (ยืม `sd-cli.exe` + DLL),
มี `sd_turbo.safetensors` ใน HF cache, และมี
Inno Setup (`winget install JRSoftware.InnoSetup`)

หรือผ่าน command line:

```
cd GenJab
.venv\Scripts\activate
python app.py
```

แล้วพิมพ์คำบรรยายภาษาอังกฤษ กด "เจนรูป" รูปจะอยู่ในโฟลเดอร์ `out/`
(เปลี่ยนที่เก็บได้ด้วยปุ่ม "เลือก..." หรือวาง path ในช่องแล้วกด "ใช้" — ไม่ต้องรอหน้าต่างเลือกโฟลเดอร์)
ชื่อไฟล์รันเลขไม่วนกลับ (`pic001.png`, `pic002.png`, ... / วิดีโอ `vidNNN.webm`) —
ย้ายรูปออกแล้วลบต้นฉบับไป เจนรอบหลังก็ได้เลขใหม่ไม่ซ้ำเดิม
(โปรแกรมจำเลขล่าสุดไว้ใน `genjab_seq.json` ข้างโปรแกรม — อยากเริ่มเลขใหม่ลบไฟล์นี้ทิ้งได้)

## ไฟล์

- `app.py` — หน้าต่างโปรแกรม (CustomTkinter โทนดาร์ก + แกลเลอรี)
- `appcore.py` — ส่วนที่ไม่ใช่หน้าต่าง: เมนู/ค่าเริ่มของแต่ละโมเดล (`MODEL_DEFAULTS`), จำค่า, ชื่อไฟล์, ฝัง/อ่านค่าใน PNG
- `web_app.py` + `web/index.html` — หน้าเว็บสั่งเจนจากมือถือ/โน้ตบุ๊กในบ้าน (`run_web.bat`) + `test_web.py`
- `gpu_lock.py` — คิวการ์ดจอร่วมของแอป/เว็บ/MCP ข้ามโปรเซส + `test_gpu_lock.py`
- `mask_editor.py` — หน้าต่างระบายมาสก์สำหรับ inpaint (วาด/ลบ/จิ้มวัตถุ + undo/redo + ขยาย/เบลอขอบ)
- `mobilesam.py` — จิ้ม/ตีกรอบหาวัตถุด้วย MobileSAM ONNX
- `outpaint.py` — ขยายรูปออกนอกขอบ (แคนวาส+มาสก์ให้ inpaint) + `test_outpaint.py`
- `npu_llm.py` — LLM บน NPU ผ่าน FastFlowLM (แปลไทยโดยไม่แตะ GPU) + `test_npu.py`
- `sd_server.py` — โหลดโมเดลค้างไว้ด้วย sd-server (API แบบ A1111) ใช้ซ้ำ/ปิดเอง/ถอยไป sd-cli
- `audio_gen.py` — เพลง/SFX/พากย์เสียง/ถอดเสียงด้วย audio.cpp (ctypes) + รวมเพลงเข้าคลิปด้วย ffmpeg + `test_audio.py`
- `local_llm.py` — แปลไทยเป็นอังกฤษในเครื่องด้วย llama-server ของ Amuse 4.0 + Qwen3-4B
- `generate.py` — ตัวเจนรูปทีละหลายรูปได้ (`--count`, โหลดโมเดลครั้งเดียว, seed ต่อกัน) + สัดส่วนแนวตั้ง/แนวนอน (`--ratio 3:4` / `9:16` / `16:9`, หรือ `--width`/`--height`) + แปลงรูปจากไฟล์ (`--init-img in.png --style สงกรานต์ --strength 0.6`, แก้เฉพาะจุดเพิ่ม `--mask mask.png) + คลิปยาว (`--init-img in.png --model wan22-5b --target-secs 10` หรือ `--segments 3`)
- `test_generate.py` — smoke test (`python test_generate.py`)
- `test_app.py` — เทส logic ฝั่งแอป (`python test_app.py`)
- `convert_anima_base.py` — แปลงชื่อ tensor ของ Anima จาก Amuse (`net.*`) ให้ sd-cli อ่านได้ (รันครั้งเดียวต่อโมเดล: ไม่ใส่อะไร = anima-base, `anima-lavender` = Light Lavender)
- `requirements.txt` — ไลบรารีที่ใช้ (pillow + customtkinter + send2trash)
- `model_catalog.py` — ตารางโมเดลทั้งหมดที่เดียว (ชื่อเมนู/ขนาด/ค่าเริ่ม/argv เสริม) เพิ่มโมเดลใหม่ที่นี่ แล้วเพิ่มที่หาไฟล์ใน `generate.model_files`
- `check_updates.py` — เช็กอัพเดตตอนเปิดเครื่อง (git pull + บิลด์ sd-cli ใหม่ + สลับ env) + `test_check_updates.py`
- `local3d_gen.py` — ท่อทำ 3D ในเครื่องฟรี (TripoSR→Blender ตรวจ/export→เรนเดอร์พรีวิว) + `setup_local3d.py` (ติดตั้ง env ครั้งเดียว) + `blender_3d/` (สคริปต์ bpy 2 ตัว) + `test_local3d.py` (13 เคส mock)

## สิ่งที่ต้องมีในเครื่อง

- แอป **Amuse** (ยืม `sd-cli.exe` จาก `%LOCALAPPDATA%\Amuse\RuntimeStableDiffusionCpp\vulkan\`)
  — เปลี่ยน path ได้ผ่าน env `TEXT2IMAGE_SDCLI`
  — โฟลเดอร์โมเดลรองรับทั้งชื่อเก่า (3.x) และชื่อใหม่ (4.0); ถ้า 4.0 ย้ายที่ sd-cli ให้ตั้ง path ผ่าน env ข้างบน
- **Engine สำรอง (ไม่บังคับ)**: แตกบิลด์ sd.cpp ใหม่ไว้ที่ `sdcli-1106/bin/` หรือ `sdcli-new/bin/`
  ข้างโปรแกรม (เลือกอันใหม่สุดก่อน เปลี่ยน path ได้ผ่าน env `TEXT2IMAGE_SDCLI_ALT`)
  แล้วเลือกในเมนู "Engine (sd-cli)" ในแอป หรือ CLI `--engine alt`
  (โปรแกรมจำค่าที่เลือกไว้ + ฝังลงรูปด้วย — โมเดล MiniMax-H3 Image ต้องการบิลด์ที่มี
  sigmas preset `minimax-h3-image` ถ้า engine ที่เลือกไม่มีจะขึ้นเตือนให้สลับตัว)
- **Engine ROCm (local only)**: ต้องมีโฟลเดอร์ `sdcli-rocm/` (อยู่ใน .gitignore)
  และลง HIP SDK — เมนู `ROCm (...)` กับ CLI `--engine rocm` จะโผล่มาเองเมื่อพร้อม
  (เบนช์ 24 พ.ย.: เร็วพอ ๆ กับ Vulkan ทุกรอบ เลยไม่ตั้งเป็นตัวหลัก)
- โมเดล **SD-Turbo** ไฟล์เดียว `sd_turbo.safetensors` ใน HF cache
  (`models--stabilityai--sd-turbo`) — เปลี่ยน path ได้ผ่าน env `TEXT2IMAGE_MODEL`
- โมเดล **SDXL-Turbo** ไฟล์ `sd_xl_turbo_1.0_fp16.safetensors`
  (โหลดจาก `stabilityai/sdxl-turbo` วางในโฟลเดอร์ `models/` — เปลี่ยน path ได้ผ่าน env `TEXT2IMAGE_SDXL_TURBO`)
  — **ใช้ที่ 512px** (เทรนมาที่ 512 — 1024 ได้คนซ้ำ/ตัวเพี้ยน)
- **SDXL ที่วางเอง** (เหมาะกับรูปคนเหมือนจริง): วางไฟล์ SDXL ไฟล์เดี่ยว `.safetensors` ในโฟลเดอร์ `models/sdxl/`
  แล้วเปิดโปรแกรมใหม่ จะขึ้นในเมนูโมเดลเป็น `ชื่อไฟล์ (SDXL)` — ใช้ "คงหน้าเดิม" + LoRA ของ SDXL ได้
  ค่าเริ่มเดาจากชื่อไฟล์: มีคำว่า Lightning/Hyper = 5 steps CFG 1.5, Turbo = 6 steps CFG 2, อื่น ๆ = 25 steps CFG 5
  เช่น `RealVisXL_V5.0_Lightning_fp16.safetensors` (~7GB จาก `SG161222/RealVisXL_V5.0_Lightning`)
  หรือ Juggernaut XL (โหลดเวอร์ชันไฟล์เดี่ยว ไม่ใช่โฟลเดอร์ diffusers)
- โมเดล **Anima Turbo / Base / Aesthetic** (ถ้าเลือกใน GUI): ใช้ไฟล์ในโฟลเดอร์ Amuse
  (`Models\Diffusion\anima-turbo-v1.0.safetensors` + `TextEncoder\Qwen3-0.6B-Q8_0.gguf`
  + `AutoEncoder\QwenImage\...`) — ต้องเคยโหลดโมเดลนี้ในแอป Amuse มาก่อน
- โมเดล **Anima Base** ต้องรัน `python convert_anima_base.py` ครั้งเดียวก่อน
  (แปลงไฟล์ 4 GB ไว้ในโฟลเดอร์ `models/` ซึ่งถูก ignore จาก git แล้ว)
- โมเดล **MOSS Image SFT** (1024px ~25 steps CFG 3): ใช้ไฟล์ของ Amuse
  (`Models\Diffusion\MOSS-Image-SFT-Q8_0.gguf` + `TextEncoder\Qwen3.5-9B-Q8_0.gguf`
  + `AutoEncoder\Flux2\...`) — ต้องเคยโหลดโมเดลนี้ในแอป Amuse มาก่อน
- โมเดล **Fibo 2.0 Turbo** (1024px เร็ว 4 steps): ใช้ไฟล์ของ Amuse
  (`Models\Diffusion\fibo2_edit_turbo-Q8_0.gguf` + `TextEncoder\Qwen3VL-4B-Instruct-Q8_0.gguf`
  + `mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf` + `AutoEncoder\Flux2\...`) — ต้องเคยโหลดโมเดลนี้ในแอป Amuse มาก่อน
- โมเดล **FLUX.3 Klein** (1024px 16 steps CFG 1, ใช้ในโหมด "แก้รูป" ได้ด้วย): โหลด
  `flux3-image-klein-Q8_0.gguf` (6.2GB จาก `leejet/flux-3-image-klein-GGUF`) ไว้ใน `models/`
  + `Qwen3VL-4B-Instruct-Q8_0.gguf` กับ Flux2 VAE ของ Amuse (ไม่มี Amuse วางใน `models/` ได้ — VAE ชื่อ `flux2-vae.safetensors`)
  — engine ต้องมี `flux3_flow` ใน `--help`; สัญญาอนุญาตของโมเดลคือ flux-kommunity-license (อ่านก่อนใช้เชิงพาณิชย์)
- โมเดล **MiniMax-H3 Image** (รูปนิ่ง 1024px เร็ว 6 steps): ใช้ไฟล์ของ Amuse
  (`Models\Diffusion\minimax_h3_image_pruned_int8_convrot.safetensors` ~21GB +
  `TextEncoder\qwen3vl_32b_minimax_h3-Q4_K_M.gguf` (ไฟล์เดียวกับสายวิดีโอ) +
  `AutoEncoder\minimax_h3_image_vae_fp16.safetensors`) — ต้องเคยโหลดโมเดลนี้ในแอป Amuse มาก่อน
  และ Amuse ต้องเป็น 3.8.7 ขึ้นไป (sd-cli ตัวเก่าอ่านสถาปัตยกรรมนี้ไม่ออก)
  — โมเดลใหญ่เกิน VRAM 8GB เลยรัน compute บน CPU อัตโนมัติ (256px 2 steps วัดจริง ~3.5 นาที)
  — หมายเหตุเครื่องนี้ (8060S + RAM 24GB): 256px ได้ภาพโมเสก, 512px VAE decode ล้ม (แรมไม่พอ) — ต้องใช้การ์ดจอแยก VRAM ใหญ่ถึงเจนดี
- โมเดล **Ideogram 4.6** (1024px 12 steps CFG 1 ตัวหนังสือสวย): ใช้ไฟล์ของ Amuse 4.2+
  (`Models\diffusion_models\Sakura-Ideogram-4.6-dev-Q8_0.gguf` หรือ GGUF/safetensors ชื่อ ideogram-4.6 ตัวอื่น
  + `text_encoders\Qwen3VL-8B-Instruct-Q8_0.gguf` + `vae\Flux2\...`) — วางไฟล์ HF เองใน `models/` ก็ได้
  (ดูชื่อไฟล์ใน error ตอนเจน) — engine ต้องเป็นบิลด์ 1218+ (Amuse 4.2 ขึ้นไป)
- ตัวเลือก "คงหน้าเดิม" (เฉพาะโมเดล SDXL): ต้องมีไฟล์ในโฟลเดอร์ `models/` 2 ตัว
  (`ip-adapter-plus_sdxl_vit-h.safetensors` 847MB + `clip_vision_h.safetensors` 2.4GB
  โหลดจาก `h94/IP-Adapter`: `sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors`
  กับ `models/image_encoder/model.safetensors` แล้วเปลี่ยนชื่อเป็น `clip_vision_h.safetensors`
  — ระวังอย่าโหลด encoder ในโฟลเดอร์ `sdxl_models` เพราะเป็น ViT-bigG ใช้ไม่ได้)
- ปุ่ม "ทำภาพขยับได้": ต้องมีไฟล์ Wan2.2 ในโฟลเดอร์ `models/` 3 ตัว (~12GB):
  `Wan2.2-TI2V-5B-Q8_0.gguf` (จาก `QuantStack/Wan2.2-TI2V-5B-GGUF`) +
  `umt5-xxl-encoder-Q8_0.gguf` (จาก `city96/umt5-xxl-encoder-gguf`) +
  `wan2.2_vae.safetensors` (จาก `QuantStack/Wan2.2-TI2V-5B-GGUF` โฟลเดอร์ `VAE/`)
- คลิปยาวเกิน 1 ท่อน (เลือกความยาว > 1 วินาที): ต้องมี `ffmpeg.exe`
  (วางไว้ข้างโปรแกรม หรือตั้ง path ผ่าน env `GENJAB_FFMPEG` — ใช้ดึงเฟรมท้ายท่อน + ต่อคลิป)

- ปุ่ม "ขยายรูป": ต้องมีโมเดล ESRGAN (`.pth` / `.safetensors`) ในโฟลเดอร์ `models/upscale/`
  (เลือกตัวที่ใช้จากเมนูข้างปุ่ม — โปรแกรมจำตัวที่เลือกไว้) จาก https://github.com/xinntao/Real-ESRGAN/releases:
  `RealESRGAN_x4plus.pth` (~64MB, v0.1.0) สำหรับรูปเหมือนจริง ~3 วิ/รูป
  และ `RealESRGAN_x4plus_anime_6B.pth` (~17MB, v0.2.2.4) สำหรับรูปการ์ตูน/อนิเมะ ~1.3 วิ/รูป (ขยาย 4 เท่า)
  — เปลี่ยน path ได้ผ่าน env `TEXT2IMAGE_UPSCALER` (ไฟล์ `.onnx` ในโฟลเดอร์ Upscale ของ Amuse ใช้กับ sd-cli ไม่ได้)

- โมเดล **Ernie Image Turbo** (1024px เร็ว 8 steps CFG 1.0): ใช้ไฟล์ของ Amuse
  (`diffusion_models\ernie-image-turbo-Q8_0.gguf` + `text_encoders\Ministral-3-3B-Instruct-2512-Q8_0.gguf`
  + `vae\Flux2\...`) — ต้องเคยโหลดโมเดลนี้ในแอป Amuse มาก่อน
- โมเดล **Boogu Image Turbo** (1024px ช้า ~3 นาที 4 steps CFG 1.0): ใช้ไฟล์ของ Amuse
  (`diffusion_models\boogu_image_turbo_hotfix_bf16.safetensors` 19GB + `text_encoders\Qwen3VL-8B-Instruct-Q8_0.gguf`
  + `vae\Flux1\...`) — ต้องเคยโหลดโมเดลนี้ในแอป Amuse มาก่อน
- **hires-fix** (ติ๊กใต้เมนู Engine): เจนสองรอบ ได้รูปใหญ่ 1.5 เท่าและคมขึ้น แต่ช้าลงและกิน VRAM มากขึ้น — ใช้ได้เฉพาะเจนจากข้อความผ่าน sd-cli (ไม่ใช้กับ Iris/วิดีโอ/ComfyUI, ไม่ใช้โมเดลที่โหลดค้างไว้); CLI: `--hires` หรือ `--hires 2`
- **ตัดพื้นหลัง** (ปุ่มแถบบน): เซฟเป็น `ชื่อเดิม_nobg.png` พื้นโปร่งใส ในแอปโชว์บนพื้นเทา — ต้องวางไฟล์ `BiRefNet*.onnx` ใน `models/` ก่อน (หรือตั้ง env `GENJAB_BIREFNET`) รันบน CPU
- **แปลด้วย NPU** (ติ๊ก "แปลด้วย NPU ถ้ามี" — ไม่แย่ง VRAM การ์ดจอ): ต้องมี Amuse 4.3+
  (ยืม `flmapi.dll` จาก `%LOCALAPPDATA%\Amuse\RuntimeFastFlowLM\npu\`) + โมเดล NPU
  (เช่น `Qwen3-4B-Instruct-2507-NPU2` จาก `FastFlowLM/Qwen3-4B-Instruct-2507-NPU2`
  วางใน `models\npu\` — ใช้ได้เฉพาะรุ่นที่ runtime มี xclbins ให้)
  + NPU driver 32.0.203.311 ขึ้นไป — CLI: `python npu_llm.py "แมวอ้วน"`
- ปุ่ม **"ถอดเสียง"**: ต้องมีโมเดล ASR ใน `models\audio\` เช่น
  `cohere-transcribe-2.0-nano-q8_0.gguf` (โฟลเดอร์ Cohere-Transcribe-2-GGUF)
  หรือ `gigaam-multilingual-v2-rnnt-q8_0.gguf` (โฟลเดอร์ GigaAM-ASR-GGUF)
  จาก `audio-cpp/audio.cpp-gguf` — CLI: `python audio_gen.py asr clip.mp3`
- พากย์เสียงเพิ่มโมเดล **Libra TTS** (`libra-tts-q8_0.gguf` โฟลเดอร์ Libra-TTS-GGUF)
  และ **Reverb TTS** โคลนเสียงได้ (`reverb-tts-q8_0.gguf` จาก `JRufer/Reverb-TTS-GGUF`)
  — CLI: `python audio_gen.py tts "hello" -o out.wav --voice-audio ref.wav --voice-text "..."`
- โหมด **จิ้มวัตถุ** ในหน้าระบายมาสก์: ต้องมี `mobile_sam_image_encoder.onnx` (28MB) +
  `sam_mask_decoder_single.onnx` (16MB) จาก `t9749/mobilesam-onnx` ใน `models\extractors\`
- ปุ่ม **"ขยายขอบ..."** (outpaint): ไม่ต้องมีอะไรเพิ่ม — ใช้โมเดลรูปเดิม + inpaint ผ่าน sd-cli
  (`--init-img in.png --outpaint --outpaint-aspect 16:9 --outpaint-expand 0.25`)

## หมายเหตุ

- SD-Turbo ใช้ steps แค่ 1–8 (default 4) กับ CFG 1.0 — เพิ่ม steps ไม่ได้รูปดีขึ้นแบบ SD ปกติ
- GUI เลือกขนาดรูปได้ (ตัวเลข = ด้านยาว, SD-Turbo สูงสุด 1024 / Anima Turbo สูงสุด 1344) + สัดส่วน 1:1 จัตุรัส / 3:4 แนวตั้ง / 9:16 แนวตั้งมือถือ / 16:9 แนวนอน (เช่น 512 + 3:4 = 384x512) + ช่อง negative prompt (ต้องดัน CFG > 1 ถึงมีผล เพราะ CFG 1.0 ปิด guidance)
- ไฟล์ `lens_turbo` ในโฟลเดอร์ Amuse เป็นฟอร์แมตเฉพาะของ Amuse — `sd-cli.exe` อ่านไม่ออก (ลองแล้ว) ต้องเจนในแอป Amuse โดยตรง (ส่วน `ernie-image-turbo` อ่านออกแล้วตั้งแต่ sd-cli 1195 — ต่อเข้าเมนู GenJab แล้ว)
- LoRA: เลือกใน GUI ได้ (รายชื่อจากโฟลเดอร์ Amuse `LoraAdapter` + `loras/`) หรือ CLI `--lora anima-turbo-lora-v0.2 --lora-strength 0.8` — **LoRA ต้องตรงสถาปัตยกรรมโมเดล** (เช่น `anima-*` ใช้กับ Anima เท่านั้น) — โปรแกรมดูตระกูลจากข้างในไฟล์ LoRA: เปลี่ยนโมเดลแล้ว LoRA ไม่ตรงรุ่นถูกเอาออกให้ และกดเจนด้วย LoRA ผิดรุ่นจะขึ้นเตือน
- แถบ "การใช้งานเครื่อง" ใต้ปุ่มเจนรูปแสดง CPU / GPU / RAM อัปเดตทุก 2 วินาที (GPU รวม VRAM ที่ใช้อยู่ — อ่านผ่าน Windows Performance Counter ไม่ต้องลงอะไรเพิ่ม ถ้าอ่านไม่ได้ขึ้น — แผงซ้ายเลื่อนดูได้ถ้าจอเล็ก)
- พิมพ์ prompt ภาษาอังกฤษจะได้รูปตรงกว่า
- โหมดแปลงรูป: strength น้อย = คงรูปเดิมมาก (แนะนำ 0.4–0.7) + ขนาดผลลัพธ์ย่อจากรูปต้นฉบับให้ด้านยาวเท่าที่เลือก (ปุ่มจำนวนรูปใช้ได้เหมือนโหมดเจนรูป)
- โปรแกรมจำพรอมล่าสุด + การตั้งค่าทั้งหมด (เก็บใน `settings.json`) — เปิดใหม่ได้ค่าเดิมทุกช่อง
- ประวัติ: เดิมใช้ diffusers + torch-directml แต่พังบนเครื่องนี้
  (fp32 512px OOM / fp16 ค้าง) เลยย้ายมา sd.cpp ตามที่ user เสนอให้ดูโมเดล Amuse
