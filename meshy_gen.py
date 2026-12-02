"""ส่งรูปไปขึ้นโมเดล 3D ด้วย meshy-cli (Meshy API) — ไม่แตะ Tk เทสแบบ mock ได้.

ใช้คำสั่ง `meshy make` (มี --dry-run ดูราคา/เครดิตก่อนจ่ายจริง) ผล JSON ท้าย output
บอกไฟล์ .glb ที่โหลดมาแล้ว — GUI เรียก estimate ก่อนถามยืนยัน แล้วค่อยเรียก make_3d
ในเธรดแยก (งานหนึ่งใช้เวลาหลายนาที).
"""
import json
import os
import shutil
import subprocess

MESHY_EXPORT_SUBDIR = "meshy-3d"
MAKE_TIMEOUT = 1800  # เจน 3D งานเดียวหลายนาที — กันรันค้างไม่จบ
ESTIMATE_TIMEOUT = 120  # dry-run ไม่จ่ายจริง ควรจบในไม่กี่วิ
DEFAULT_MAX_CREDITS = 50  # กันบิลพุ่ง — เกินนี้ meshy ปฏิเสธเองก่อนเริ่มงาน
INSTALL_HINT = ("ยังไม่มีคำสั่ง meshy — ติดตั้งด้วย `npm install -g meshy-cli` "
                "แล้วรัน `meshy auth login`")
LOGIN_HINT = "ยังไม่ได้ล็อกอิน Meshy — รัน `meshy auth login` ใน terminal ก่อน"


class MeshyError(Exception):
    """ทำ 3D ไม่สำเร็จ — ข้อความเป็นภาษาไทยพร้อมโชว์ผู้ใช้ได้เลย."""


def meshy_exe():
    """path ของคำสั่ง meshy — ไม่มีคืนสตริงว่าง."""
    return shutil.which("meshy") or ""


def available():
    """เรียก meshy ได้ไหม (มีคำสั่งบน PATH)."""
    return bool(meshy_exe())


def export_dir(out_dir, image):
    """โฟลเดอร์ปลายทางใต้ out_dir/meshy-3d ตามชื่อรูป — ชื่อชนเติม _2, _3... (ยังไม่สร้าง)."""
    base = os.path.join(out_dir, MESHY_EXPORT_SUBDIR)
    stem = os.path.splitext(os.path.basename(image))[0] or "model"
    dest, i = os.path.join(base, stem), 2
    while os.path.exists(dest):
        dest = os.path.join(base, "%s_%d" % (stem, i))
        i += 1
    return dest


def _popen_flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(cmd, timeout):
    """รัน meshy คืน CompletedProcess — เรียกไม่ได้/หมดเวลา raise MeshyError ภาษาไทย."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              errors="replace", timeout=timeout,
                              creationflags=_popen_flags())
    except FileNotFoundError:
        raise MeshyError(INSTALL_HINT)
    except subprocess.TimeoutExpired:
        raise MeshyError("meshy หมดเวลา (นานเกิน %d วิ) — ลองใหม่" % timeout)


def _last_json(stdout):
    """JSON ก้อนท้ายใน output (meshy พิมพ์ progress มาก่อน) — อ่านไม่ได้ raise MeshyError."""
    text = stdout or ""
    i = text.find("{")
    while i >= 0:
        try:
            d = json.loads(text[i:])
        except ValueError:
            d = None
        if isinstance(d, dict):
            return d
        i = text.find("{", i + 1)
    raise MeshyError("อ่านผลลัพธ์ meshy ไม่ได้: %s" % text[-200:])


def _fail_msg(d, p):
    """ข้อความล้มเหลวจาก error ใน JSON (ไม่มีใช้ stderr) + เติมคำใบ้ล็อกอินถ้าเกี่ยว."""
    err = (d or {}).get("error") if isinstance(d, dict) else None
    if isinstance(err, dict):
        err = err.get("message", "")
    msg = (str(err or "").strip()
           or (p.stderr or p.stdout or "").strip()[-300:]
           or "meshy ล้มเหลว (code %d)" % p.returncode)
    low = msg.lower()
    if any(k in low for k in ("401", "unauthor", "auth", "login", "token")):
        msg += " — " + LOGIN_HINT
    return msg


def _need_src(image):
    if not image or not os.path.isfile(image):
        raise FileNotFoundError("ไม่พบรูปต้นฉบับ: %s" % image)


def estimate_credits(image):
    """เครดิตที่ต้องใช้กับรูปนี้ (dry-run ไม่เสียเงิน) — ไม่มี meshy/ล็อกอิน raise MeshyError."""
    _need_src(image)
    exe = meshy_exe()
    if not exe:
        raise MeshyError(INSTALL_HINT)
    p = _run([exe, "make", image, "--dry-run"], ESTIMATE_TIMEOUT)
    try:
        d = _last_json(p.stdout)
    except MeshyError:
        d = None
    if p.returncode != 0 or not (d and d.get("ok") is True):
        raise MeshyError(_fail_msg(d, p))
    try:
        return int(d["result"]["estimated_credits"])
    except (KeyError, TypeError, ValueError):
        raise MeshyError("อ่านราคา meshy ไม่ได้: %s" % (p.stdout or "")[-200:])


def make_3d(image, out_dir, max_credits=DEFAULT_MAX_CREDITS):
    """ส่งรูปไปทำ 3D คืน path ไฟล์ .glb — สร้างโฟลเดอร์ปลายทางให้, เกิน max_credits งานไม่เริ่ม."""
    _need_src(image)
    exe = meshy_exe()
    if not exe:
        raise MeshyError(INSTALL_HINT)
    os.makedirs(out_dir, exist_ok=True)
    p = _run([exe, "make", image, "-o", out_dir,
              "--max-credits", str(max_credits)], MAKE_TIMEOUT)
    try:
        d = _last_json(p.stdout)
    except MeshyError:
        d = None
    if p.returncode != 0 or not (d and d.get("ok") is True):
        raise MeshyError(_fail_msg(d, p))
    files = (((d.get("result") or {}).get("downloads") or {}).get("files") or [])
    for f in files:
        if f.get("key") == "model.glb" and f.get("status") == "written":
            return f.get("path", "")
    raise MeshyError("meshy เสร็จแต่ไม่พบไฟล์ .glb ในผลลัพธ์")
