"""MCP server ให้ AI ภายนอกเรียกเจนรูป GenJab ได้ — stdio (Claude Desktop / Muse ฯลฯ).

รัน: `.venv\\Scripts\\python.exe mcp_server.py`
รูปทุกใบเซฟใน `out/mcp/` พร้อมฝังค่าที่ใช้เจน (เปิดในแอปแล้วกด "ใช้ค่ารูปนี้" ได้)
งานเจนรันทีละงาน (การ์ดจอใบเดียว) — เรียกซ้อนกันจะรอคิว.
"""
import os
import re
import time

from mcp.server.mcpserver import MCPServer

import generate
import gpu_lock
import local_llm
import sd_server
from appcore import gen_params, model_ready, save_png
from model_catalog import CATALOG, EDIT_MODELS, MODEL_DEFAULTS, MODEL_DEFAULTS_FALLBACK, MODEL_SIZES, VIDEO_MODELS

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(ROOT, "out", "mcp")

mcp = MCPServer("genjab")


def _out_path(output, prefix):
    """path ปลายทางใน out/mcp/ เสมอ — รับแค่ชื่อไฟล์ (กัน AI เขียนทับไฟล์นอกโฟลเดอร์)."""
    os.makedirs(OUT_DIR, exist_ok=True)
    name = os.path.basename(str(output or "").replace("\\", "/"))
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    if not name:
        name = f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{time.time_ns() % 1000:03d}.png"
    if not name.lower().endswith(".png"):
        name += ".png"
    return os.path.join(OUT_DIR, name)


def _image_model(model):
    if model not in CATALOG:
        raise ValueError(f"ไม่รู้จักโมเดล: {model} — เรียก list_models ดูรายชื่อ")
    if model in VIDEO_MODELS:
        raise ValueError(f"{model} เป็นโมเดลวิดีโอ ใช้เจนรูปไม่ได้")
    return model


def _is_comfy(model):
    return model.startswith("comfy-")


def _lora(lora, model):
    if not lora:
        return None
    if not _is_comfy(model) and lora not in generate.list_loras():  # ComfyUI: ไฟล์อยู่บน server
        raise ValueError(f"ไม่พบ LoRA: {lora} — เรียก list_loras ดูรายชื่อ")
    if not generate.lora_compatible(lora, model):
        raise ValueError(f"LoRA {lora} คนละตระกูลกับโมเดล {model} (รูปจะเพี้ยน)")
    return lora


def _src(path):
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"ไม่พบรูป: {path}")
    return os.path.abspath(path)


def _defaults(model, steps, cfg, size):
    d = MODEL_DEFAULTS.get(model, MODEL_DEFAULTS_FALLBACK)
    return (steps if steps is not None else int(d.get("steps", 4)),
            cfg if cfg is not None else float(d.get("cfg", 1.0)),
            size if size is not None else int(d.get("size", 512)))


@mcp.tool()
def list_models(include_missing: bool = False) -> list:
    """โมเดลรูปที่ใช้ได้ (id, ชื่อ, ขนาดที่เลือกได้, ค่าเริ่ม steps/cfg/size).

    include_missing=True รวมโมเดลที่ไฟล์ยังไม่ครบในเครื่องด้วย (ready=False)."""
    out = []
    for mid, m in CATALOG.items():
        if mid in VIDEO_MODELS:
            continue
        ready = model_ready(mid)
        if not ready and not include_missing:
            continue
        out.append({"id": mid, "label": m["label"], "ready": ready,
                    "sizes": [int(s) for s in MODEL_SIZES.get(mid, [])],
                    "edit": mid in EDIT_MODELS,
                    "defaults": MODEL_DEFAULTS.get(mid, MODEL_DEFAULTS_FALLBACK)})
    return out


@mcp.tool()
def list_loras(model: str = "") -> list:
    """ชื่อ LoRA ที่มีในเครื่อง — ใส่ model เพื่อกรองเฉพาะตัวที่ใช้กับโมเดลนั้นได้."""
    names = sorted(generate.list_loras())
    if model:
        names = [n for n in names if generate.lora_compatible(n, model)]
    return names


@mcp.tool()
def list_upscalers() -> list:
    """ชื่อโมเดลขยายรูป (ESRGAN) ที่ใช้กับ upscale_image ได้."""
    return list(generate.list_upscalers())


@mcp.tool()
def generate_image(
    prompt: str,
    negative: str = "",
    model: str = "sd-turbo",
    steps: int | None = None,
    cfg: float | None = None,
    seed: int | None = None,
    size: int | None = None,
    ratio: str = "1:1",
    lora: str = "",
    lora_strength: float = 1.0,
    hires: float | None = None,
    output: str = "",
) -> dict:
    """เจนรูปจากข้อความ (prompt ภาษาอังกฤษ) คืน path + seed ที่ใช้จริง.

    steps/cfg/size ว่าง = ค่าเริ่มของโมเดล; ratio เช่น 1:1, 16:9, 9:16;
    hires = ตัวคูณเจนรอบสองให้คมขึ้น (เช่น 1.5); output = ชื่อไฟล์ (เซฟใน out/mcp/)."""
    model = _image_model(model)
    lora = _lora(lora, model)
    steps, cfg, size = _defaults(model, steps, cfg, size)
    path = _out_path(output, "gen")
    with gpu_lock.LOCK.hold("AI (MCP)"):
        if _is_comfy(model):
            if hires:
                raise ValueError("โมเดล ComfyUI ใช้ hires ไม่ได้")
            img, used_seed = generate.comfy_txt2img(
                prompt, steps=steps, guidance=cfg, size=size, seed=seed, negative=negative,
                ckpt=model, ratio=ratio, lora=lora, lora_strength=lora_strength)
        else:
            img, used_seed = generate.txt2img(
                prompt, steps=steps, guidance=cfg, size=size, seed=seed, negative=negative,
                model=model, ratio=ratio, lora=lora, lora_strength=lora_strength,
                server=not hires, hires=hires)
    meta = {"prompt": prompt, "negative": negative, "model": model, "size": str(size),
            "ratio": ratio, "steps": steps, "cfg": cfg, "lora": lora or "",
            "lora_strength": lora_strength, "mode": "เจนรูป", "source": "mcp"}
    save_png(img, path, gen_params(meta, used_seed))
    return {"path": path, "seed": used_seed, "width": img.width, "height": img.height}


@mcp.tool()
def transform_image(
    image: str,
    prompt: str,
    strength: float = 0.6,
    negative: str = "",
    model: str = "sdxl-turbo",
    steps: int | None = None,
    cfg: float | None = None,
    seed: int | None = None,
    size: int | None = None,
    mask: str = "",
    lora: str = "",
    lora_strength: float = 1.0,
    output: str = "",
) -> dict:
    """แปลงรูปเดิมตาม prompt (img2img) — strength 0..1 (น้อย = คงรูปเดิมมาก).

    mask = path รูปมาสก์ ขาว = เจนใหม่ ดำ = คงเดิม (แก้เฉพาะจุด/inpaint)."""
    src = _src(image)
    mask_path = _src(mask) if mask else None
    model = _image_model(model)
    lora = _lora(lora, model)
    steps, cfg, size = _defaults(model, steps, cfg, size)
    path = _out_path(output, "img2img")
    with gpu_lock.LOCK.hold("AI (MCP)"):
        fn = generate.comfy_img2img if _is_comfy(model) else generate.img2img
        kw = {"ckpt": model} if _is_comfy(model) else {"model": model, "server": not mask_path}
        img, used_seed = fn(
            src, prompt, strength=strength, steps=steps, guidance=cfg, size=size, seed=seed,
            negative=negative, lora=lora, lora_strength=lora_strength, mask=mask_path, **kw)
    meta = {"prompt": prompt, "negative": negative, "model": model, "size": str(size),
            "steps": steps, "cfg": cfg, "lora": lora or "", "lora_strength": lora_strength,
            "mode": "แปลงรูป", "init_img": src, "strength": strength, "source": "mcp"}
    save_png(img, path, gen_params(meta, used_seed))
    return {"path": path, "seed": used_seed, "width": img.width, "height": img.height}


@mcp.tool()
def edit_image(
    image: str,
    instruction: str,
    references: list[str] | None = None,
    mask: str = "",
    model: str = EDIT_MODELS[0],
    steps: int | None = None,
    cfg: float | None = None,
    seed: int | None = None,
    size: int | None = None,
    output: str = "",
) -> dict:
    """แก้รูปเดิมตามคำสั่งภาษาอังกฤษ (เช่น "make the cat wear a red scarf") ส่วนที่ไม่ได้สั่งคงเดิม.

    references = path รูปอ้างอิงเพิ่ม (ไม่เกิน 3); mask = ขาว = แก้ ดำ = คงพิกเซลเดิม;
    model ต้องเป็นตัวที่ list_models บอก edit=true; ผลลัพธ์คงสัดส่วนรูปเดิม ด้านยาว = size."""
    src = _src(image)
    refs = [_src(r) for r in references or []]
    mask_path = _src(mask) if mask else None
    model = _image_model(model)
    if model not in EDIT_MODELS:
        raise ValueError(f"{model} แก้รูปตามคำสั่งไม่ได้ (ใช้ได้: {', '.join(EDIT_MODELS)})")
    steps, cfg, size = _defaults(model, steps, cfg, size)
    path = _out_path(output, "edit")
    with gpu_lock.LOCK.hold("AI (MCP)"):
        img, used_seed = generate.edit_image(
            src, instruction, refs=refs, mask=mask_path, steps=steps, guidance=cfg,
            size=size, seed=seed, model=model)
    meta = {"prompt": instruction, "model": model, "size": str(size), "steps": steps, "cfg": cfg,
            "mode": "แก้รูป", "init_img": src, "source": "mcp"}
    if refs:
        meta["edit_refs"] = refs
    if mask_path:
        meta["inpaint"] = True
    save_png(img, path, gen_params(meta, used_seed))
    return {"path": path, "seed": used_seed, "width": img.width, "height": img.height}


@mcp.tool()
def upscale_image(image: str, upscaler: str = "", repeats: int = 1, output: str = "") -> dict:
    """ขยายรูปด้วย ESRGAN (x4 ต่อรอบ, repeats 1..4) — upscaler ว่าง = ตัวแรกที่เจอ."""
    src = _src(image)
    path = _out_path(output or os.path.splitext(os.path.basename(src))[0] + "_up.png", "up")
    with gpu_lock.LOCK.hold("AI (MCP)"):
        img = generate.upscale(src, upscaler=upscaler or None, repeats=repeats)
    img.save(path)
    return {"path": path, "width": img.width, "height": img.height}


@mcp.tool()
def remove_background(image: str, output: str = "") -> dict:
    """ตัดพื้นหลังด้วย BiRefNet คืนรูป PNG โปร่งใส."""
    import bg_remove
    src = _src(image)
    path = _out_path(output or os.path.splitext(os.path.basename(src))[0] + "_nobg.png", "nobg")
    with gpu_lock.LOCK.hold("AI (MCP)"):
        img = bg_remove.remove_bg(src)
    img.save(path)
    return {"path": path, "width": img.width, "height": img.height}


if __name__ == "__main__":
    os.chdir(ROOT)  # generate.py หา models/ แบบ relative
    gpu_lock.LOCK.watch(sd_server.SERVER.stop, local_llm.LLM.stop)
    mcp.run()
