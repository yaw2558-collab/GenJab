"""ขยายรูปออกนอกขอบ (outpaint) — วางรูปบนแคนวาสใหญ่กว่า แล้วสร้างมาสก์ให้ sd-cli เติมรอบนอก.

ใช้คู่ img2img ของ generate.py (init = แคนวาส, mask = ขาวรอบนอก/ดำตรงรูปเดิม):
เหมือน Outpaint ของ Amuse 4.3 — เลือกสัดส่วนแคนวาส (1:1/16:9/9:16), ขยาย (+25%/+50%),
วางรูปได้ 9 ตำแหน่ง, Mask Grow/Feather คุมแถบผสมขอบ.
"""
from PIL import Image, ImageDraw, ImageFilter

ASPECTS = {"1:1": (1, 1), "16:9": (16, 9), "9:16": (9, 16)}
POSITIONS = ("top-left", "top", "top-right", "left", "center", "right",
             "bottom-left", "bottom", "bottom-right")
FILL = (128, 128, 128)  # สีพื้นส่วนที่ต้องเติม (เทากลาง — โดนเจนทับหมดอยู่แล้ว)


def snap64(v):
    """ปัดเป็นพหุคูณของ 64 (ขั้นต่ำ 64) — ขนาดที่โมเดล diffusion ต้องการ."""
    return max(64, round(float(v) / 64) * 64)


def _pos_xy(position, cw, ch, pw, ph):
    """มุมซ้ายบนของรูปที่วางตามตำแหน่ง 9 ช่อง."""
    if "-" in position:
        vert, horiz = position.split("-")
    elif position == "center":
        vert = horiz = "center"
    elif position in ("top", "bottom"):
        vert, horiz = position, "center"
    else:
        vert, horiz = "center", position
    x = {"left": 0, "center": (cw - pw) // 2, "right": cw - pw}[horiz]
    y = {"top": 0, "center": (ch - ph) // 2, "bottom": ch - ph}[vert]
    return max(0, x), max(0, y)


def plan_canvas(img_w, img_h, aspect=None, expand=0.25, position="center", size=1024):
    """คำนวณขนาดแคนวาส + กรอบวางรูป — คืน (cw, ch, (x0, y0, x1, y1)).

    aspect None = คงสัดส่วนรูปเดิมแล้วขยายออกทุกด้านตาม expand (0 = เท่าเดิม).
    รูปเต็มแคนวาสพอดี (ไม่มีอะไรให้เติม) raise ValueError."""
    if img_w <= 0 or img_h <= 0:
        raise ValueError(f"ขนาดรูปต้นฉบับต้อง > 0 (ได้ {img_w}x{img_h})")
    if aspect is not None and aspect not in ASPECTS:
        raise ValueError(f"สัดส่วนไม่รู้จัก: {aspect} (มี: {', '.join(ASPECTS)})")
    if position not in POSITIONS:
        raise ValueError(f"ตำแหน่งไม่รู้จัก: {position} (มี: {', '.join(POSITIONS)})")
    try:
        e = float(expand)
    except (TypeError, ValueError):
        raise ValueError(f"expand ต้องเป็นตัวเลข 0..1 (ได้ {expand})")
    if not 0 <= e <= 1:
        raise ValueError(f"expand ต้องอยู่ระหว่าง 0..1 (ได้ {expand})")
    try:
        size = int(size)
    except (TypeError, ValueError):
        raise ValueError(f"size ต้องเป็นตัวเลข (ได้ {size})")
    if size <= 0:
        raise ValueError(f"size ต้อง > 0 (ได้ {size})")
    if aspect is None:
        cw, ch = snap64(img_w * (1 + 2 * e)), snap64(img_h * (1 + 2 * e))
    else:
        aw, ah = ASPECTS[aspect]
        long_side = snap64(max(size, max(img_w, img_h) * (1 + 2 * e)))
        if aw >= ah:
            cw, ch = long_side, snap64(long_side * ah / aw)
        else:
            cw, ch = snap64(long_side * aw / ah), long_side
    scale = min(1.0, cw / img_w, ch / img_h)  # ย่อให้พอดีได้ แต่ห้ามขยายรูปวาง
    pw, ph = max(1, round(img_w * scale)), max(1, round(img_h * scale))
    if pw >= cw and ph >= ch:
        raise ValueError("รูปเต็มแคนวาสแล้ว ไม่มีพื้นที่ให้เติม "
                         "(เลือกสัดส่วนอื่น หรือขยาย +25%/+50%)")
    x0, y0 = _pos_xy(position, cw, ch, pw, ph)
    return cw, ch, (x0, y0, min(cw, x0 + pw), min(ch, y0 + ph))


def mask_grow(mask, px):
    """ขยายส่วนขาวของมาสก์ออก px พิกเซล (กินเข้าขอบรูปเดิม) — คืนรูปใหม่."""
    if px is None or float(px) <= 0:
        return mask.copy()
    return mask.filter(ImageFilter.MaxFilter(2 * int(round(float(px))) + 1))


def mask_feather(mask, px):
    """เบลอขอบมาสก์ px พิกเซล (แถบผสม) — คืนรูปใหม่."""
    if px is None or float(px) <= 0:
        return mask.copy()
    return mask.filter(ImageFilter.GaussianBlur(float(px)))


def build_canvas(src, out_dir, aspect=None, expand=0.25, position="center", size=1024,
                 grow=8, feather=0, fill=FILL):
    """วางรูปลงแคนวาส + สร้างมาสก์ — คืน {"canvas", "mask", "size", "box"} (path + ค่า).

    มาสก์: ขาวรอบนอก (เจนใหม่) ดำตรงรูปเดิม ขยายขาวเข้าขอบ grow px แล้วเบลอ feather px."""
    import os
    if not src or not os.path.isfile(src):
        raise FileNotFoundError(f"ไม่พบรูปต้นฉบับ: {src}")
    os.makedirs(out_dir, exist_ok=True)
    with Image.open(src) as im:
        rgb = im.convert("RGB")
    cw, ch, (x0, y0, x1, y1) = plan_canvas(rgb.size[0], rgb.size[1], aspect=aspect,
                                           expand=expand, position=position, size=size)
    canvas = Image.new("RGB", (cw, ch), fill)
    canvas.paste(rgb.resize((x1 - x0, y1 - y0), Image.LANCZOS), (x0, y0))
    mask = Image.new("L", (cw, ch), 255)
    ImageDraw.Draw(mask).rectangle([x0, y0, x1 - 1, y1 - 1], fill=0)
    mask = mask_feather(mask_grow(mask, grow), feather)
    cpath = os.path.join(out_dir, "canvas.png")
    mpath = os.path.join(out_dir, "mask.png")
    canvas.save(cpath)
    mask.save(mpath)
    return {"canvas": cpath, "mask": mpath, "size": (cw, ch), "box": (x0, y0, x1, y1)}


def outpaint(init_path, prompt="", strength=0.9, steps=4, guidance=1.0, size=512,
             seed=None, negative="", model="sd-turbo", aspect=None, expand=0.25,
             position="center", grow=8, feather=0, lora=None, lora_strength=1.0,
             engine=None, cancel_event=None):
    """ขยายรูปออกนอกขอบตาม prompt — คืน (PIL Image, seed ที่ใช้จริง)."""
    import tempfile
    import generate
    with tempfile.TemporaryDirectory() as td:
        b = build_canvas(init_path, td, aspect=aspect, expand=expand, position=position,
                         size=size, grow=grow, feather=feather)
        cw, ch = b["size"]
        return generate.img2img(b["canvas"], prompt, strength=strength, steps=steps,
                                guidance=guidance, size=size, seed=seed,
                                negative=negative, model=model, width=cw, height=ch,
                                lora=lora, lora_strength=lora_strength,
                                mask=b["mask"], engine=engine,
                                cancel_event=cancel_event)
