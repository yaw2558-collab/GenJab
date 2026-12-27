"""รายการโมเดลทั้งหมดที่เดียว — เพิ่มโมเดลใหม่ = เพิ่ม 1 รายการใน CATALOG (+ หาไฟล์ใน generate.model_files).

เมนูแอป, ขนาด, ค่าเริ่ม, ตัวเลือก CLI --model, ตระกูล LoRA และ argv เสริม สร้างจากตารางนี้ทั้งหมด
(ชื่อเดิม MODEL_IDS/MODEL_SIZES/... ยัง import จาก appcore/generate ได้เหมือนเดิม).

คีย์ของแต่ละรายการ:
  label     ชื่อในเมนู (เรียงตามลำดับในตาราง)
  sizes     ขนาดด้านยาวที่เลือกได้
  defaults  ค่าที่ตั้งให้ตอนเปลี่ยนโมเดล (ไม่มี = MODEL_DEFAULTS_FALLBACK และไม่แตะ CFG)
  family    ตระกูลสำหรับเช็ก LoRA (ใช้ข้ามตระกูลไม่ได้ — sd-cli ไม่กัน รูปเพี้ยนเงียบ ๆ; ไม่มี = ไม่เช็ก)
  extra     argv ต่อท้าย sd-cli เสมอ (มีแล้วจะไม่ใช้ sd-server โหลดค้าง)
  needs     คำที่ต้องมีใน --help ของ engine ถึงใช้โมเดลนี้ได้
  video     True = โมเดลวิดีโอของ sd-cli
  edit      True = แก้รูปตามคำสั่งได้ (เห็นรูปอ้างอิงผ่าน --ref-image) — ใส่เฉพาะตัวที่ลองจริงแล้ว
"""

CATALOG = {
    "sd-turbo": {
        "label": "SD-Turbo (เร็ว ~4 วิ)",
        "sizes": ["256", "512", "768", "1024"],
        "family": "sd2",
    },
    # เทรนที่ 512 — 1024 ได้คนซ้ำ/ตัวเพี้ยน
    "sdxl-turbo": {
        "label": "SDXL-Turbo (512px เร็ว)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 4, "size": "512", "cfg": 1.0},
        "family": "sdxl",
    },
    "sdxl-base": {
        "label": "SDXL Base (1024px ละเอียด)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 25, "size": "1024", "cfg": 6.0},
        "family": "sdxl",
    },
    "anima-turbo": {
        "label": "Anima Turbo (สวย ~45 วิ)",
        "sizes": ["256", "512", "768", "1024", "1344"],
        "defaults": {"steps": 8, "size": "1024", "cfg": 1.0},
        "family": "anima",
    },
    "anima-base": {
        "label": "Anima Base (คมชัด)",
        "sizes": ["256", "512", "768", "1024"],
        "defaults": {"steps": 20, "size": "1024", "cfg": 6.0},
        "family": "anima",
    },
    "anima-aesthetic": {
        "label": "Anima Aesthetic (เน้นสวย)",
        "sizes": ["256", "512", "768", "1024"],
        "defaults": {"steps": 20, "size": "1024", "cfg": 6.0},
        "family": "anima",
    },
    "anima-fwaun-v6": {
        "label": "Anima Fwaun v6.0 (flat color)",
        "sizes": ["256", "512", "768", "1024", "1344"],
        "defaults": {"steps": 12, "size": "1024", "cfg": 1.0},
        "family": "anima",
    },
    "anima-schnitza-v2": {
        "label": "Anima Schnitza v2 (style)",
        "sizes": ["256", "512", "768", "1024", "1344"],
        "defaults": {"steps": 12, "size": "1024", "cfg": 1.0},
        "family": "anima",
    },
    "anima-lumia-turbo": {
        "label": "Anima Lumia Turbo (anatomy แสงสวย)",
        "sizes": ["256", "512", "768", "1024", "1344"],
        "defaults": {"steps": 12, "size": "1024", "cfg": 1.0},
        "family": "anima",
    },
    "anima-icebergmix-turbo": {
        "label": "Anima IcebergMix Turbo",
        "sizes": ["256", "512", "768", "1024", "1344"],
        "defaults": {"steps": 12, "size": "1024", "cfg": 1.0},
        "family": "anima",
    },
    # ค่าเริ่มของ Amuse
    "anima-lavender": {
        "label": "Anima Light Lavender (base 25 steps)",
        "sizes": ["256", "512", "768", "1024"],
        "defaults": {"steps": 25, "size": "1024", "cfg": 4.0},
        "family": "anima",
    },
    "qwen21": {
        "label": "Qwen 2.1 (1024px ช้า ~9 นาที)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 30, "size": "1024", "cfg": 4.0},
    },
    "qwen21-turbo": {
        "label": "Qwen 2.1 Turbo (1024px เร็ว)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 8, "size": "1024", "cfg": 4.0},
    },
    # pixel-space — 512 ภาพแตกเป็นโมเสก
    "iris-3b": {
        "label": "Iris 3B (ภาพใหญ่ ช้า)",
        "sizes": ["768", "1024", "1344"],
        "defaults": {"steps": 30, "size": "1024", "cfg": 4.0},
    },
    # pixel-space — 512 ภาพแตกเป็นโมเสก
    "iris-turbo": {
        "label": "Iris 3B Turbo (4 steps เร็ว)",
        "sizes": ["768", "1024", "1344"],
        "defaults": {"steps": 4, "size": "1024", "cfg": 1.0},
    },
    # 32B ใส่ VRAM 16GB ไม่หมด — offload เสมอ
    "flux2-dev": {
        "label": "FLUX.2 Dev 32B (1024px ช้าหนัก)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 20, "size": "1024", "cfg": 1.0},
        "extra": ["--offload-to-cpu"],
    },
    "fibo2-turbo": {
        "label": "Fibo 2.0 Turbo (1024px เร็ว)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 4, "size": "1024", "cfg": 1.0},
        "edit": True,
    },
    # ค่าตามเอกสาร sd.cpp (รุ่น distilled); ต้องใช้บิลด์ที่รู้จัก flux3_flow
    "flux3-klein": {
        "label": "FLUX.3 Klein (1024px 16 steps)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 16, "size": "1024", "cfg": 1.0},
        "needs": "flux3_flow",
        "edit": True,
    },
    "moss-sft": {
        "label": "MOSS Image SFT (1024px ~25 steps)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 25, "size": "1024", "cfg": 3.0},
        "family": "moss",
    },
    "wan22-5b": {
        "label": "Wan2.2 5B (วิดีโอ)",
        "sizes": ["256", "480", "704", "1280"],
        "defaults": {"steps": 30, "size": "704", "cfg": 5.0, "ratio": "16:9", "frames": "17", "fps": "24"},
        "video": True,
    },
    "wan22-14b-comfy": {
        "label": "Wan2.2 14B (ComfyUI ภาพขยับคุณภาพ)",
        "sizes": ["480", "704", "832"],
        "defaults": {"steps": 20, "size": "832", "cfg": 6.0, "ratio": "16:9", "frames": "49", "fps": "16"},
    },
    "minimax-h3": {
        "label": "MiniMax-H3 (วิดีโอ ช้ามาก)",
        "sizes": ["256", "480", "864"],
        "defaults": {"steps": 20, "size": "480", "cfg": 1.0, "ratio": "16:9", "frames": "17", "fps": "24"},
        "video": True,
    },
    # engine ต้องมี sigmas preset นี้ (บิลด์ 9/11/2026 ไม่มี)
    "minimax-h3-image": {
        "label": "MiniMax-H3 Image (1024px)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 6, "size": "1024", "cfg": 1.0},
        "extra": ["--offload-to-cpu", "--backend", "cpu", "--sampling-method", "euler", "--sigmas",
                  "minimax-h3-image", "--rng", "cpu", "--flash-attn", "off,diffusion=on", "--vae-tiling"],
        "needs": "minimax-h3-image",
    },
    "zimage-turbo": {
        "label": "Z-Image Turbo (1024px เร็ว)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 8, "size": "1024", "cfg": 1.0},
        "family": "zimage",
    },
    "ernie-turbo": {
        "label": "Ernie Image Turbo (1024px เร็ว)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 8, "size": "1024", "cfg": 1.0},
        "extra": ["--sampling-method", "euler"],
    },
    "boogu-turbo": {
        "label": "Boogu Image Turbo (1024px ~3 นาที)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 4, "size": "1024", "cfg": 1.0},
        "extra": ["--sampling-method", "euler"],
    },
    # TE 17.7GB เกิน VRAM 16GB
    "llada-turbo": {
        "label": "LLaDA Image Turbo (1024px ~8 นาที RAM 17GB)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 4, "size": "1024", "cfg": 1.0},
        "family": "llada",
        "extra": ["--offload-to-cpu"],
    },
    # ต้องใช้บิลด์ 1218+
    "ideogram46": {
        "label": "Ideogram 4.6 (ตัวหนังสือสวย 12 steps)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 12, "size": "1024", "cfg": 1.0},
        "needs": "Ideogram",
    },
    "comfy-juggernaut-xl": {
        "label": "Juggernaut XL (ComfyUI)",
        "sizes": ["256", "512", "768", "1024"],
        "defaults": {"steps": 8, "size": "512", "cfg": 2.0},
    },
    "comfy-illustrious-xl-v1": {
        "label": "Illustrious XL v1 (ComfyUI)",
        "sizes": ["256", "512", "768", "1024"],
        "defaults": {"steps": 8, "size": "512", "cfg": 2.0},
    },
    "comfy-noobai-xl": {
        "label": "NoobAI XL (ComfyUI)",
        "sizes": ["256", "512", "768", "1024"],
        "defaults": {"steps": 24, "size": "512", "cfg": 4.5},
    },
    "comfy-sd35-large": {
        "label": "SD3.5 Large (ComfyUI)",
        "sizes": ["512", "768", "1024"],
        "defaults": {"steps": 20, "size": "1024", "cfg": 4.5},
    },
    "comfy-sd15": {
        "label": "SD 1.5 (ComfyUI)",
        "sizes": ["256", "512", "768", "1024"],
        "defaults": {"steps": 20, "size": "512", "cfg": 7.0},
    },
}


def _column(key):
    return {mid: m[key] for mid, m in CATALOG.items() if key in m}


MODEL_IDS = {m["label"]: mid for mid, m in CATALOG.items()}
MODEL_SIZES = _column("sizes")
MODEL_DEFAULTS = _column("defaults")
MODEL_DEFAULTS_FALLBACK = {"steps": 4, "size": "512"}
MODEL_FAMILY = _column("family")
MODEL_EXTRA_ARGS = _column("extra")
MODEL_NEEDS_HELP = _column("needs")
VIDEO_MODELS = tuple(_column("video"))
EDIT_MODELS = tuple(_column("edit"))  # ตัวแรก = ค่าเริ่มของโหมดแก้รูป
# โมเดลที่รันผ่าน sd-cli ในเครื่อง (ไม่รวมฝั่ง ComfyUI) — ใช้กับ CLI --model
LOCAL_MODEL_IDS = [mid for mid in CATALOG if "comfy" not in mid]
