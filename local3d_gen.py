"""ทำโมเดล 3D ในเครื่องฟรี: TripoSR (รูป→mesh) + Blender headless (ตรวจ/ซ่อม/export/พรีวิว).

ไม่แตะ Tk เทสแบบ mock ได้ — ลายเดียวกับ meshy_gen.py.
ต้องติดตั้งก่อนครั้งเดียว: `python setup_local3d.py` (torch CPU + โมเดล TripoSR).
"""
import json
import math
import os
import shutil
import subprocess

from PIL import Image

BASE = os.path.dirname(os.path.abspath(__file__))
LOCAL3D_EXPORT_SUBDIR = "local-3d"
GEN_TIMEOUT = 1800  # TripoSR บน CPU หลายนาที — กันรันค้างไม่จบ
BLENDER_TIMEOUT = 900  # Blender ตรวจ/export/เรนเดอร์ ควรจบในไม่กี่นาที
STEAM_BLENDER = r"E:\SteamLibrary\steamapps\common\Blender\blender.exe"
PROGRAMS_BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
SETUP_HINT = ("รัน `python setup_local3d.py` ในโฟลเดอร์ GenJab ครั้งเดียวก่อน "
              "(โหลด torch + โมเดลฟรี ~3GB)")
BLENDER_HINT = "ส่วน Blender ติดตั้งจาก Steam หรือโฟลเดอร์ C:\\Program Files\\Blender Foundation"


ENGINE3D_IDS = ("local", "meshy")
ENGINE3D_LABELS = {"local": "3D ในเครื่อง (ฟรี)", "meshy": "Meshy API (เสีย credits)"}


def engine3d_label(eid):
    """ป้ายเมนูของ engine ทำ 3D — id ผิดคืนของ meshy (ค่าเริ่ม)."""
    return ENGINE3D_LABELS.get(eid, ENGINE3D_LABELS["meshy"])


def engine3d_id(label):
    """id ของป้ายเมนู engine ทำ 3D — ป้ายผิดคืน meshy (ค่าเริ่ม)."""
    for k, v in ENGINE3D_LABELS.items():
        if v == label:
            return k
    return "meshy"


class Local3dError(Exception):
    """ทำ 3D ในเครื่องไม่สำเร็จ — ข้อความเป็นภาษาไทยพร้อมโชว์ผู้ใช้ได้เลย."""


def env_python():
    """python ของ env local3d — ไม่มีคืนสตริงว่าง."""
    p = os.path.join(BASE, "local3d-env", "Scripts", "python.exe")
    return p if os.path.isfile(p) else ""


def weights_dir():
    """โฟลเดอร์โมเดล TripoSR."""
    return os.path.join(BASE, "models", "3d", "triposr")


def weights_ok():
    """มีไฟล์โมเดลครบ (model.ckpt + config.yaml) ไหม."""
    d = weights_dir()
    return (os.path.isfile(os.path.join(d, "model.ckpt"))
            and os.path.isfile(os.path.join(d, "config.yaml")))


def triposr_run():
    """สคริปต์ run.py ของ TripoSR — ไม่มีคืนสตริงว่าง."""
    p = os.path.join(BASE, "local3d-src", "TripoSR", "run.py")
    return p if os.path.isfile(p) else ""


def blender_exe():
    """หา blender.exe: env GENJAB_BLENDER → Steam → Program Files → PATH."""
    env = os.environ.get("GENJAB_BLENDER", "").strip()
    if env and os.path.isfile(env):
        return env
    for c in (STEAM_BLENDER, PROGRAMS_BLENDER):
        if os.path.isfile(c):
            return c
    return shutil.which("blender") or ""


def available():
    """พร้อมเจน 3D ในเครื่องไหม (env + ซอร์ส + โมเดล + Blender ครบ)."""
    return bool(env_python() and weights_ok() and triposr_run() and blender_exe())


def missing_hint():
    """บอกว่าขาดอะไร + วิธีแก้ — พร้อมแล้วคืนสตริงว่าง."""
    miss = []
    if not env_python():
        miss.append("ไม่มี env local3d-env")
    if not triposr_run():
        miss.append("ไม่มีซอร์ส TripoSR")
    if not weights_ok():
        miss.append("ไม่มีโมเดล TripoSR")
    if not miss and not blender_exe():
        return "ไม่พบ Blender — " + BLENDER_HINT
    if not miss:
        return ""
    out = "ยังไม่พร้อมทำ 3D ในเครื่อง: " + ", ".join(miss) + " — " + SETUP_HINT
    if not blender_exe():
        out += " — " + BLENDER_HINT
    return out


def export_dir(out_dir, image):
    """โฟลเดอร์ปลายทางใต้ out_dir/local-3d ตามชื่อรูป — ชื่อชนเติม _2, _3... (ยังไม่สร้าง)."""
    base = os.path.join(out_dir, LOCAL3D_EXPORT_SUBDIR)
    stem = os.path.splitext(os.path.basename(image))[0] or "model"
    dest, i = os.path.join(base, stem), 2
    while os.path.exists(dest):
        dest = os.path.join(base, "%s_%d" % (stem, i))
        i += 1
    return dest


def _run(cmd, timeout, cwd=None):
    """รันคำสั่งคืน CompletedProcess — เรียกไม่ได้/หมดเวลา raise Local3dError ภาษาไทย."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              errors="replace", timeout=timeout, cwd=cwd,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        raise Local3dError("เรียกโปรแกรมไม่ได้: %s" % cmd[0])
    except subprocess.TimeoutExpired:
        raise Local3dError("ทำ 3D หมดเวลา (นานเกิน %d วิ) — ลองใหม่" % timeout)


def _fail_msg(p):
    tail = (p.stderr or p.stdout or "").strip()[-300:]
    return tail or "ล้มเหลว (code %d)" % p.returncode


def _blender_json(stdout):
    """dict จากบรรทัด GENJAB_JSON สุดท้าย — ไม่มี/พัง raise Local3dError."""
    last = None
    for line in (stdout or "").splitlines():
        if line.startswith("GENJAB_JSON "):
            last = line[len("GENJAB_JSON "):]
    if not last:
        raise Local3dError("อ่านผล Blender ไม่ได้: %s" % (stdout or "")[-200:])
    try:
        d = json.loads(last)
    except ValueError:
        raise Local3dError("อ่านผล Blender ไม่ได้: %s" % last[-200:])
    if not isinstance(d, dict):
        raise Local3dError("อ่านผล Blender ไม่ได้: %s" % last[-200:])
    return d


def contact_sheet(views, out, pad=8, bg=(26, 26, 26), cols=2):
    """รวมรูปพรีวิวเป็นตาราง 2 คอลัมน์ คืน path — ไม่มีรูป raise ValueError."""
    if not views:
        raise ValueError("no views")
    ims = [Image.open(v).convert("RGB") for v in views]
    try:
        cw = max(i.width for i in ims)
        ch = max(i.height for i in ims)
        rows = int(math.ceil(len(ims) / cols))
        sheet = Image.new("RGB", (pad + cols * (cw + pad), pad + rows * (ch + pad)), bg)
        for i, im in enumerate(ims):
            x = pad + (i % cols) * (cw + pad) + (cw - im.width) // 2
            y = pad + (i // cols) * (ch + pad) + (ch - im.height) // 2
            sheet.paste(im, (x, y))
        sheet.save(out)
    finally:
        for im in ims:
            im.close()
    return out


def make_3d(image, out_dir, size_mm=100, preview_size=512, on_stage=None):
    """รูป→โมเดล 3D ในเครื่อง คืน {glb, stl, preview, views, report} — on_stage รับชื่อขั้น."""
    if not image or not os.path.isfile(image):
        raise FileNotFoundError("ไม่พบรูปต้นฉบับ: %s" % image)
    if not available():
        raise Local3dError(missing_hint())
    emit = on_stage or (lambda s: None)
    os.makedirs(out_dir, exist_ok=True)
    run_py = triposr_run()
    gen_dir = os.path.join(out_dir, "gen")
    p = _run([env_python(), run_py, image, "--device", "cpu",
              "--model-save-format", "glb",
              "--pretrained-model-name-or-path", weights_dir(),
              "--output-dir", gen_dir],
             GEN_TIMEOUT, cwd=os.path.dirname(run_py))
    if p.returncode != 0:
        raise Local3dError("TripoSR ล้มเหลว: %s" % _fail_msg(p))
    mesh = os.path.join(gen_dir, "0", "mesh.glb")
    if not os.path.isfile(mesh):
        raise Local3dError("TripoSR เสร็จแต่ไม่พบไฟล์ mesh.glb ในผลลัพธ์")
    emit("gen")
    check_py = os.path.join(BASE, "blender_3d", "check_fix_export.py")
    p = _run([blender_exe(), "--background", "--python", check_py, "--",
              "--glb", mesh, "--outdir", out_dir, "--size-mm", str(size_mm)],
             BLENDER_TIMEOUT)
    d = _blender_json(p.stdout)
    if p.returncode != 0 or not d.get("ok"):
        raise Local3dError("Blender ตรวจโมเดลล้มเหลว: %s"
                           % (d.get("error") or _fail_msg(p)))
    files = (d.get("result") or {}).get("files") or {}
    glb = os.path.join(out_dir, os.path.basename(files.get("glb", "")))
    stl = os.path.join(out_dir, os.path.basename(files.get("stl", "")))
    if not os.path.isfile(glb) or not os.path.isfile(stl):
        raise Local3dError("Blender เสร็จแต่ไม่พบไฟล์ .glb/.stl ในผลลัพธ์")
    report = d["result"]
    emit("check")
    render_py = os.path.join(BASE, "blender_3d", "render_preview.py")
    prefix = os.path.join(out_dir, "view")
    p = _run([blender_exe(), "--background", "--python", render_py, "--",
              "--glb", glb, "--out", prefix, "--size", str(preview_size)],
             BLENDER_TIMEOUT)
    d2 = _blender_json(p.stdout)
    views = (d2.get("result") or {}).get("files") or []
    if p.returncode != 0 or not d2.get("ok") or len(views) != 4 \
            or not all(os.path.isfile(v) for v in views):
        raise Local3dError("เรนเดอร์พรีวิวไม่ครบ 4 มุม: %s"
                           % (d2.get("error") or _fail_msg(p)))
    emit("render")
    preview = contact_sheet(views, os.path.join(out_dir, "preview.png"))
    emit("sheet")
    return {"glb": glb, "stl": stl, "preview": preview, "views": views,
            "report": report}
