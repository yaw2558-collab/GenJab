"""เทส mcp_server.py แบบไม่ใช้โมเดล/การ์ดจอ (`python test_mcp_server.py`)."""
import asyncio
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image

import appcore
import generate
import mcp_server as ms

N = 0


def check(name, cond):
    global N
    assert cond, f"FAIL: {name}"
    N += 1


def raises(fn, exc=Exception):
    try:
        fn()
    except exc:
        return True
    return False


tmp = tempfile.mkdtemp(prefix="genjab-mcp-test-")
saved = {"OUT_DIR": ms.OUT_DIR, "model_ready": ms.model_ready}
gsaved = {k: getattr(generate, k) for k in
          ("txt2img", "img2img", "edit_image", "comfy_txt2img", "list_loras", "lora_compatible", "upscale",
           "list_upscalers")}
calls = []
try:
    ms.OUT_DIR = os.path.join(tmp, "out")
    src = os.path.join(tmp, "src.png")
    Image.new("RGB", (64, 48), "red").save(src)

    def fake_gen(name):
        def go(*a, **kw):
            calls.append((name, a, kw))
            return Image.new("RGB", (32, 32), "blue"), kw.get("seed") or 1234
        return go

    generate.txt2img = fake_gen("txt2img")
    generate.img2img = fake_gen("img2img")
    generate.edit_image = fake_gen("edit_image")
    generate.comfy_txt2img = fake_gen("comfy_txt2img")
    generate.list_loras = lambda: {"style-sdxl": "x.safetensors", "style-sd2": "y.safetensors"}
    generate.lora_compatible = lambda lora, model: not (lora == "style-sd2" and model != "sd-turbo")
    generate.upscale = lambda src, upscaler=None, repeats=1: Image.new("RGB", (128, 96))
    generate.list_upscalers = lambda: {"RealESRGAN_x4plus": "r.pth"}
    ms.model_ready = lambda mid: mid != "sdxl-base"

    # ทุก tool ลงทะเบียนครบ
    tools = {t.name for t in asyncio.run(ms.mcp.list_tools())}
    check("tools registered", {"generate_image", "transform_image", "edit_image", "upscale_image",
                               "remove_background", "list_models", "list_loras",
                               "list_upscalers"} <= tools)

    # list_models: มาจาก CATALOG ไม่ใช่ลิสต์ตายตัว, ข้ามวิดีโอ, ซ่อนตัวที่ไฟล์ไม่ครบ
    ids = [m["id"] for m in ms.list_models()]
    check("models from catalog", "sd-turbo" in ids and "comfy-juggernaut-xl" in ids)
    check("no video models", not any(i in ms.VIDEO_MODELS for i in ids))
    check("hide missing", "sdxl-base" not in ids)
    allm = {m["id"]: m for m in ms.list_models(include_missing=True)}
    check("include missing", "sdxl-base" in allm and allm["sdxl-base"]["ready"] is False)
    check("sizes are ints", all(isinstance(s, int) for s in allm["sd-turbo"]["sizes"]))

    # list_loras กรองตามตระกูล
    check("loras all", ms.list_loras() == ["style-sd2", "style-sdxl"])
    check("loras filtered", ms.list_loras("sdxl-turbo") == ["style-sdxl"])

    # generate_image: เซฟใน out/mcp + ฝังค่า + ใช้ค่าเริ่มของโมเดล
    r = ms.generate_image("a cat", model="sdxl-turbo", seed=42)
    check("gen path in out", os.path.dirname(r["path"]) == ms.OUT_DIR and os.path.isfile(r["path"]))
    check("gen seed", r["seed"] == 42)
    _, a, kw = calls[-1]
    check("gen model defaults", kw["steps"] == 4 and kw["size"] == 512 and kw["guidance"] == 1.0)
    check("gen keeps model loaded", kw["server"] is True and kw["hires"] is None)
    meta = appcore.read_params(r["path"])
    check("gen metadata", meta and meta["prompt"] == "a cat" and meta["model"] == "sdxl-turbo"
          and meta["seed"] == "42")

    # output: รับแค่ชื่อไฟล์ — path นอกโฟลเดอร์ถูกตัดเหลือ basename
    r = ms.generate_image("x", output="..\\..\\Windows\\evil")
    check("output sandboxed", r["path"] == os.path.join(ms.OUT_DIR, "evil.png"))
    r = ms.generate_image("x", output="C:/tmp/a:b?.png")
    check("output sanitized", r["path"] == os.path.join(ms.OUT_DIR, "a_b_.png"))

    # hires ปิด sd-server (ต้องใช้ sd-cli)
    ms.generate_image("x", model="sdxl-turbo", hires=1.5)
    check("hires uses cli", calls[-1][2]["server"] is False and calls[-1][2]["hires"] == 1.5)

    # ตรวจค่าผิด
    check("unknown model", raises(lambda: ms.generate_image("x", model="nope"), ValueError))
    video = next(iter(ms.VIDEO_MODELS))
    check("video model rejected", raises(lambda: ms.generate_image("x", model=video), ValueError))
    check("unknown lora", raises(lambda: ms.generate_image("x", lora="zzz"), ValueError))
    check("lora family", raises(
        lambda: ms.generate_image("x", model="sdxl-turbo", lora="style-sd2"), ValueError))

    # ComfyUI ไป comfy_txt2img, LoRA ไม่ต้องมีในเครื่อง
    ms.generate_image("x", model="comfy-juggernaut-xl", lora="server-only")
    check("comfy routed", calls[-1][0] == "comfy_txt2img"
          and calls[-1][2]["ckpt"] == "comfy-juggernaut-xl")
    check("comfy no hires", raises(
        lambda: ms.generate_image("x", model="comfy-juggernaut-xl", hires=1.5), ValueError))

    # transform_image
    r = ms.transform_image(src, "make it blue", strength=0.5, seed=7)
    name, a, kw = calls[-1]
    check("img2img called", name == "img2img" and a[0] == os.path.abspath(src)
          and kw["strength"] == 0.5 and kw["model"] == "sdxl-turbo")
    meta = appcore.read_params(r["path"])
    check("img2img metadata", meta["mode"] == "แปลงรูป" and meta["strength"] == 0.5)
    check("img2img missing src", raises(
        lambda: ms.transform_image(os.path.join(tmp, "none.png"), "x"), FileNotFoundError))
    ms.transform_image(src, "x", mask=src)
    check("mask uses cli", calls[-1][2]["mask"] == os.path.abspath(src)
          and calls[-1][2]["server"] is False)

    # edit_image
    r = ms.edit_image(src, "add a hat", references=[src], mask=src, seed=3)
    name, a, kw = calls[-1]
    check("edit called", name == "edit_image" and a == (os.path.abspath(src), "add a hat")
          and kw["refs"] == [os.path.abspath(src)] and kw["mask"] == os.path.abspath(src)
          and kw["model"] == "fibo2-turbo" and kw["size"] == 1024)
    meta = appcore.read_params(r["path"])
    check("edit metadata", meta["mode"] == appcore.MODE_EDIT and meta["edit_refs"] == [os.path.abspath(src)])
    check("edit wrong model", raises(lambda: ms.edit_image(src, "x", model="sd-turbo"), ValueError))
    check("edit missing ref", raises(
        lambda: ms.edit_image(src, "x", references=[os.path.join(tmp, "none.png")]), FileNotFoundError))

    # upscale / remove_background
    r = ms.upscale_image(src)
    check("upscale default name", os.path.basename(r["path"]) == "src_up.png" and r["width"] == 128)
    check("upscalers", ms.list_upscalers() == ["RealESRGAN_x4plus"])
    import bg_remove
    _rb = bg_remove.remove_bg
    bg_remove.remove_bg = lambda p: Image.new("RGBA", (10, 10))
    try:
        r = ms.remove_background(src)
        check("nobg name", os.path.basename(r["path"]) == "src_nobg.png")
        with Image.open(r["path"]) as im:
            check("nobg rgba", im.mode == "RGBA")
    finally:
        bg_remove.remove_bg = _rb
finally:
    for k, v in saved.items():
        setattr(ms, k, v)
    for k, v in gsaved.items():
        setattr(generate, k, v)
    shutil.rmtree(tmp, ignore_errors=True)

print(f"{N} tests OK")
