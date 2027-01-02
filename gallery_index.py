"""ค้นหา/กรอง/ติดดาวรูปในแกลเลอรี — อ่านค่าที่ฝังใน PNG ไม่แตะ Tk (เรียกจาก worker thread ได้).

ดาวเก็บใน genjab_stars.json ข้างรูป ไม่เขียนทับไฟล์รูป — ย้ายทั้งโฟลเดอร์หรือเปิดจากเครื่องอื่นผ่าน NAS ดาวยังอยู่."""
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw

from appcore import META_KEY

STARS_FILE = "genjab_stars.json"
STAR_COLOR = (255, 200, 60)

_META_CACHE = {}  # path -> ((mtime_ns, bytes), dict ค่าที่ฝัง)
_META_LOCK = threading.Lock()
_STAR_LOCK = threading.Lock()


def load_stars(folder):
    """ชื่อไฟล์ที่ติดดาวใน folder — ยังไม่เคยติดคืนชุดว่าง, ไฟล์เสีย/อ่านไม่ได้ raise (ห้ามเขียนทับของเดิม)."""
    try:
        with open(os.path.join(folder, STARS_FILE), encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return set()
    if not isinstance(d, list):
        raise ValueError(f"{STARS_FILE} ไม่ใช่รายการชื่อไฟล์")
    return {n for n in d if isinstance(n, str)}


def set_star(path, on):
    """ติด/ถอดดาวของรูป — เขียนไฟล์ชั่วคราวแล้วสลับ กันไฟล์ดาวขาดครึ่งถ้าโปรแกรมปิดกลางคัน."""
    folder, name = os.path.split(path)
    with _STAR_LOCK:
        stars = load_stars(folder)
        (stars.add if on else stars.discard)(name)
        target = os.path.join(folder, STARS_FILE)
        tmp = f"{target}.{os.getpid()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(sorted(stars), f, ensure_ascii=False, indent=0)
            os.replace(tmp, target)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)


def _stamp(path):
    st = os.stat(path)
    return st.st_mtime_ns, st.st_size


def _meta(path, stamp):
    """ค่าที่ฝังในรูป (ไม่มี = {}) — อ่านแค่หัวไฟล์ ไม่ถอดรหัสภาพ และจำไว้จนกว่าไฟล์จะเปลี่ยน."""
    with _META_LOCK:
        hit = _META_CACHE.get(path)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        with Image.open(path) as im:
            d = json.loads(im.info.get(META_KEY) or "{}")
    except OSError:
        return {}  # อาจกำลังเขียนอยู่/NAS สะดุด — ไม่จำ ให้รอบหน้าอ่านใหม่
    except Exception:  # noqa: BLE001
        d = {}
    d = d if isinstance(d, dict) else {}
    with _META_LOCK:
        _META_CACHE[path] = (stamp, d)
    return d


def matches(query, name, meta):
    """ทุกคำใน query ต้องเจอในชื่อไฟล์/prompt/โมเดล/LoRA/สไตล์/seed — ไม่ดู negative เพราะเป็นสิ่งที่ไม่มีในรูป."""
    parts = [name] + [str(meta.get(k) or "") for k in ("prompt", "prompt_th", "model", "lora", "style", "seed")]
    text = "\n".join(p for p in parts if not p.startswith("(")).casefold()  # "(ไม่ใช้)" = ไม่ได้เลือก
    return all(w in text for w in query.casefold().split())


def search(folder, query="", model="", starred=False, cancelled=lambda: False):
    """คืน dict: files (ใหม่→เก่า ตรงเงื่อนไขทุกข้อ), total, models (ที่มีในโฟลเดอร์), stars, star_error."""
    try:
        names = [n for n in os.listdir(folder) if n.lower().endswith(".png")]
    except OSError:
        names = []
    star_error = ""
    try:
        stars = load_stars(folder)
    except (OSError, ValueError) as e:
        stars, star_error = set(), str(e)

    def read(name):
        path = os.path.join(folder, name)
        if cancelled():
            return None
        try:
            stamp = _stamp(path)
        except OSError:
            return None
        return stamp[0], name, path, _meta(path, stamp)

    with ThreadPoolExecutor(max_workers=8) as ex:
        rows = [r for r in ex.map(read, names) if r]
    rows.sort(key=lambda r: r[:2], reverse=True)
    models = sorted({str(r[3]["model"]) for r in rows if r[3].get("model")})
    if model not in models:
        model = ""  # เปลี่ยนโฟลเดอร์แล้วไม่มีโมเดลที่กรองค้างไว้ = โชว์ทุกโมเดล
    files = [path for _, name, path, meta in rows
             if (not starred or name in stars)
             and (not model or meta.get("model") == model)
             and matches(query, name, meta)]
    return {"files": files, "total": len(rows), "models": models, "model": model,
            "stars": stars, "star_error": star_error}


def page_bounds(count, page, per_page):
    """คืน (หน้าที่อยู่ในช่วงจริง, ตัวเริ่ม, ตัวจบ) — ลบรูปจนหน้าสุดท้ายหายจะถอยมาหน้าที่มีรูป."""
    page = max(0, min(page, (count - 1) // per_page if count else 0))
    start = page * per_page
    return page, start, min(start + per_page, count)


def star_badge(thumb):
    """สำเนาภาพย่อที่มีดาวมุมขวาบน — ไม่แก้ตัวที่อยู่ใน cache."""
    from math import cos, pi, sin
    out = thumb.copy()
    cx, cy = out.width - 11, 11
    pts = [(cx + r * sin(i * pi / 5), cy - r * cos(i * pi / 5))
           for i in range(10) for r in (9 if i % 2 == 0 else 4,)]
    ImageDraw.Draw(out).polygon(pts, fill=STAR_COLOR, outline=(40, 30, 0))
    return out
