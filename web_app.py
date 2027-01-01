"""หน้าเว็บ GenJab — สั่งเจนรูปที่เครื่องนี้จากมือถือ/โน้ตบุ๊กในบ้านผ่านเบราว์เซอร์.

รัน: `run_web.bat` (เปิดให้เครื่องอื่นใน LAN) หรือ `.venv\\Scripts\\python.exe web_app.py` (เครื่องนี้เท่านั้น)
รหัสผ่านสุ่มให้ตอนเปิดครั้งแรก เก็บใน web_settings.json — ดู/เปลี่ยน/ที่เก็บรูปที่ไฟล์นั้น.
ใช้ http ธรรมดา: ใช้ในบ้านหรือผ่าน VPN (Tailscale) เท่านั้น อย่าเปิดพอร์ตที่เราเตอร์.
"""
import argparse
import collections
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import socket
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import appcore
import generate
import gpu_lock
import local_llm
import sd_server
from cloud_translate import has_thai
from model_catalog import CATALOG, MODEL_DEFAULTS, MODEL_DEFAULTS_FALLBACK, MODEL_SIZES, VIDEO_MODELS

ROOT = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(ROOT, "web", "index.html")
CONFIG_FILE = os.path.join(ROOT, "web_settings.json")
FALLBACK_DIR = os.path.join(ROOT, "out", "web")  # NAS หลุดกลางทาง รูปต้องไม่หาย
DEFAULT_PORT = 8765
COOKIE = "genjab_web"
COOKIE_DAYS = 90
IMAGE_NAME = re.compile(r"web_[0-9]{8}_[0-9]{6}_[0-9a-f]{6}_[0-9]{1,2}\.png")
MAX_BODY = 64 * 1024
MAX_PROMPT = 4000
MAX_COUNT = 8
MAX_PENDING = 20
KEEP_JOBS = 30
GALLERY_LIMIT = 60
YIELD = 0.6  # เว้นระหว่างงาน (> gpu_lock.POLL) ให้แอปที่รออยู่ได้คิวบ้าง
NOTIFY_GAP = 5.0  # สั่งรัว ๆ ไม่เด้งซ้อน
LOGIN_DELAY = 1.0  # เดารหัสได้ไม่เกินวินาทีละครั้งทั้งเซิร์ฟเวอร์


def load_config(path=None):
    """อ่าน web_settings.json — ไม่มี/ไม่ครบสุ่มรหัสผ่านให้แล้วเซฟ. ไฟล์พังหยุด ไม่เขียนทับของผู้ใช้."""
    path = path or CONFIG_FILE
    cfg = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            raise ValueError("web_settings.json ต้องเป็น object")
    before = dict(cfg)
    if not str(cfg.get("password") or "").strip():
        cfg["password"] = secrets.token_hex(5)
    if not cfg.get("secret"):
        cfg["secret"] = secrets.token_hex(32)
    cfg.setdefault("out_dir", "")  # ว่าง = โฟลเดอร์รูปของแอป + \web
    if cfg != before:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg


def toast(title, body):
    """แจ้งเตือนมุมจอของเครื่องนี้ (เธรดแยก ไม่หน่วงคำสั่งจากมือถือ)."""
    from check_updates import notify
    threading.Thread(target=notify, args=(title, body), daemon=True).start()


def session_token(cfg):
    """ค่าคุกกี้ของคนที่ล็อกอินแล้ว — เปลี่ยนรหัสผ่านแล้วเปิดใหม่ = ทุกเครื่องต้องล็อกอินใหม่."""
    return hmac.new(str(cfg["secret"]).encode(), str(cfg["password"]).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def image_models():
    """โมเดลรูปที่ไฟล์ครบในเครื่องนี้."""
    return [m for m in CATALOG if m not in VIDEO_MODELS and not m.startswith("comfy-")
            and appcore.model_ready(m)]


def _number(v, name, lo, hi, kind=float):
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} ต้องเป็นตัวเลข") from None
    if not math.isfinite(n) or not lo <= n <= hi or (kind is int and n != int(n)):
        raise ValueError(f"{name} ต้องอยู่ระหว่าง {lo} ถึง {hi}")
    return kind(n)


def parse_job(d):
    """ตรวจคำสั่งเจนจากเบราว์เซอร์ คืนค่าที่ใช้ได้จริง — ผิดข้อไหน raise ValueError ภาษาไทย."""
    if not isinstance(d, dict):
        raise ValueError("คำสั่งไม่ถูกต้อง")
    prompt = str(d.get("prompt") or "").strip()
    negative = str(d.get("negative") or "").strip()
    if not prompt:
        raise ValueError("ยังไม่ได้ใส่ prompt")
    if max(len(prompt), len(negative)) > MAX_PROMPT:
        raise ValueError(f"prompt ยาวเกิน {MAX_PROMPT} ตัวอักษร")
    if has_thai(prompt + negative) and not local_llm.available():
        raise ValueError("เครื่องนี้ยังแปลไทยไม่ได้ ใช้ภาษาอังกฤษแทน — "
                         + (local_llm.missing_hint() or "ตัวแปลบน NPU ไม่พร้อม"))
    model = d.get("model")
    if not isinstance(model, str) or model not in image_models():
        raise ValueError("ไม่พบโมเดลนี้ในเครื่อง")
    dfl = MODEL_DEFAULTS.get(model, MODEL_DEFAULTS_FALLBACK)
    size = str(d.get("size") or dfl.get("size", 512))
    if size not in [str(s) for s in MODEL_SIZES.get(model, [])]:
        raise ValueError("โมเดลนี้ใช้ขนาดที่เลือกไม่ได้")
    ratio = d.get("ratio") or "1:1"
    if not isinstance(ratio, str) or ratio not in generate.RATIOS:
        raise ValueError("ไม่รู้จักสัดส่วนรูป")
    lora = str(d.get("lora") or "")
    if lora and lora not in generate.list_loras():
        raise ValueError("ไม่พบ LoRA นี้ในเครื่อง")
    if lora and not generate.lora_compatible(lora, model):
        raise ValueError("LoRA นี้ใช้กับโมเดลที่เลือกไม่ได้")

    def num(key, name, default, lo, hi, kind=float):
        v = d.get(key)
        return _number(default if v is None or v == "" else v, name, lo, hi, kind)
    seed = d.get("seed")
    return {"prompt": prompt, "negative": negative, "model": model, "size": size, "ratio": ratio,
            "lora": lora, "lora_strength": num("lora_strength", "แรง LoRA", 1.0, 0.1, 2.0),
            "steps": num("steps", "steps", dfl.get("steps", 4), 1, appcore.STEPS_MAX, int),
            "cfg": num("cfg", "cfg", dfl.get("cfg", 1.0), 1.0, 20.0),
            "count": num("count", "จำนวนรูป", 1, 1, MAX_COUNT, int),
            "seed": None if seed is None or str(seed).strip() == ""
            else _number(seed, "seed", 0, 2**31 - 1 - MAX_COUNT, int)}


class Jobs:
    """คิวเจนรูป — ทำทีละงาน (การ์ดจอชุดเดียว), ยกเลิกได้ทั้งที่รออยู่และกำลังเจน."""

    def __init__(self, out_dir, engine=None, notify=None):
        self.out_dir, self.engine, self.notify = out_dir, engine, notify
        self._notified = None
        self.cond = threading.Condition()
        self.jobs = collections.OrderedDict()

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def add(self, params, client=""):
        with self.cond:
            ahead = sum(j["status"] in ("queued", "running") for j in self.jobs.values())
            if ahead >= MAX_PENDING:
                raise ValueError("คิวเต็มแล้ว รอสักครู่")
            jid = secrets.token_hex(6)
            self.jobs[jid] = {"id": jid, "status": "queued", "params": params, "images": [],
                              "error": "", "started": None, "translating": False, "waiting": "",
                              "cancel": threading.Event()}
            done = [k for k, j in self.jobs.items() if j["status"] not in ("queued", "running")]
            for k in done[:max(0, len(self.jobs) - KEEP_JOBS)]:
                del self.jobs[k]
            self.cond.notify()
            now = time.monotonic()
            tell = self.notify and (self._notified is None or now - self._notified >= NOTIFY_GAP)
            if tell:
                self._notified = now
        if tell:
            busy = gpu_lock.LOCK.other()
            when = f"รอ{busy['who']}เจนเสร็จก่อน" if busy else f"รออีก {ahead} งาน" if ahead else "เริ่มเจนเลย"
            self.notify("มีคนสั่งเจนรูปจากเว็บ",
                        f"{appcore.model_label(params['model'])} {params['count']} รูป จาก {client or '?'} — {when}")
        return jid

    def cancel(self, jid):
        with self.cond:
            j = self.jobs.get(jid)
            if j is None or j["status"] not in ("queued", "running"):
                return False
            j["cancel"].set()
            if j["status"] == "queued":
                j["status"] = "cancelled"
            translating = j["translating"]
        if translating:
            local_llm.LLM.stop()  # ตัวแปลไม่รับ cancel_event — ปิดเพื่อเลิกรอทันที
        return True

    def snapshot(self):
        with self.cond:
            return [{"id": j["id"], "status": j["status"], "prompt": j["params"]["prompt"],
                     "translating": j["translating"], "waiting": j["waiting"],
                     "model": appcore.model_label(j["params"]["model"]), "count": j["params"]["count"],
                     "images": list(j["images"]), "error": j["error"],
                     "elapsed": int(time.time() - j["started"]) if j["status"] == "running" else None}
                    for j in reversed(self.jobs.values())]

    def _loop(self):
        while True:
            with self.cond:
                job = None
                while job is None:
                    job = next((j for j in self.jobs.values() if j["status"] == "queued"), None)
                    if job is None:
                        self.cond.wait()
                job.update(status="running", started=time.time())
            self.run(job)
            time.sleep(YIELD)

    def _translate(self, job):
        """แปล prompt/negative ไทย→อังกฤษในเครื่อง คืนค่าชุดใหม่ (ต้นฉบับไทยอยู่ใน prompt_th)."""
        p = job["params"]
        if not has_thai(p["prompt"] + p["negative"]):
            return p
        with self.cond:
            job["translating"] = True
        try:
            out = dict(p, prompt=local_llm.translate(p["prompt"]), negative=local_llm.translate(p["negative"]))
        except Exception as e:  # noqa: BLE001
            if job["cancel"].is_set():
                raise generate.GenerationCancelled() from e
            raise RuntimeError(f"แปลไทยไม่สำเร็จ: {e}") from e
        finally:
            with self.cond:
                job["translating"] = False
        for k in ("prompt", "negative"):
            if out[k] != p[k]:
                out[k + "_th"] = p[k]
        return out

    def _set(self, job, **kw):
        with self.cond:
            job.update(kw)

    def run(self, job):
        """รอคิวการ์ดจอ (ร่วมกับแอป/MCP) แล้วเจน — จบแบบไหนคิวก็เดินต่อ."""
        status, error = "done", ""
        p = job["params"]
        try:
            with gpu_lock.LOCK.hold("หน้าเว็บ", f"{appcore.model_label(p['model'])} {p['count']} รูป",
                                    cancel_event=job["cancel"],
                                    on_wait=lambda info: self._set(job, waiting=info["who"])):
                self._set(job, waiting="", started=time.time())
                self._generate(job)
        except (generate.GenerationCancelled, gpu_lock.WaitCancelled):
            status = "cancelled"
        except Exception as e:  # noqa: BLE001 — งานเดียวพังต้องไม่ล้มคิว
            print(f"[งาน {job['id']}] {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            status, error = "error", (str(e).strip() or type(e).__name__)[:400]
        self._set(job, status=status, error=error, waiting="")

    def _generate(self, job):
        """เจนทีละรูป (โมเดลค้างใน sd-server) รูปที่เสร็จแล้วโผล่ในแกลเลอรีทันที."""
        p = self._translate(job)
        stamp = time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(3)
        for i in range(p["count"]):
            if job["cancel"].is_set():
                raise generate.GenerationCancelled()
            img, seed = generate.txt2img(
                p["prompt"], steps=p["steps"], guidance=p["cfg"], size=int(p["size"]),
                seed=None if p["seed"] is None else p["seed"] + i, negative=p["negative"],
                model=p["model"], ratio=p["ratio"], lora=p["lora"] or None,
                lora_strength=p["lora_strength"], cancel_event=job["cancel"],
                engine=self.engine, server=True)
            name = f"web_{stamp}_{i + 1}.png"
            self._save(img, name, appcore.gen_params(dict(p, mode=appcore.MODE_TXT, source="web"), seed))
            with self.cond:
                job["images"].append(name)

    def _save(self, img, name, params):
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            appcore.save_png(img, os.path.join(self.out_dir, name), params)
        except OSError as e:
            print(f"เซฟที่ {self.out_dir} ไม่ได้ ({e}) — เก็บที่ {FALLBACK_DIR} แทน", file=sys.stderr, flush=True)
            os.makedirs(FALLBACK_DIR, exist_ok=True)
            appcore.save_png(img, os.path.join(FALLBACK_DIR, name), params)

    def image_path(self, name):
        """path ของรูปที่เว็บเจน — ชื่อไม่ตรงแบบ (เช่น ../) หรือไม่มีไฟล์คืน None."""
        if not IMAGE_NAME.fullmatch(name):
            return None
        for d in (self.out_dir, FALLBACK_DIR):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
        return None

    def gallery(self):
        names = set()
        for d in (self.out_dir, FALLBACK_DIR):
            try:
                names.update(n for n in os.listdir(d) if IMAGE_NAME.fullmatch(n))
            except OSError:
                pass
        return sorted(names, reverse=True)[:GALLERY_LIMIT]


def options():
    """ตัวเลือกในฟอร์ม + ค่าเริ่มตามที่แอปจำไว้ (ไม่ส่ง prompt ล่าสุดของแอปออกไป)."""
    s = appcore.normalize_settings(appcore.load_settings())
    models = [{"id": m, "label": CATALOG[m]["label"], "sizes": [str(x) for x in MODEL_SIZES.get(m, [])],
               "defaults": MODEL_DEFAULTS.get(m, MODEL_DEFAULTS_FALLBACK)} for m in image_models()]
    return {"models": models, "ratios": list(generate.RATIOS), "max_count": MAX_COUNT,
            "max_steps": appcore.STEPS_MAX, "translate": local_llm.available(),
            "defaults": {k: s[k] for k in ("model", "size", "ratio", "lora", "lora_strength", "steps", "cfg")}}


class Handler(BaseHTTPRequestHandler):
    server_version = "GenJab"
    sys_version = ""
    timeout = 30
    login_lock = threading.Lock()

    def log_message(self, fmt, *args):  # มือถือถามสถานะทุก 2 วิ — ไม่ต้องพิมพ์ทุกครั้ง
        pass

    def _send(self, code, body=b"", ctype="application/json; charset=utf-8", headers=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        names = {k for k, _ in headers}
        if "Cache-Control" not in names:
            self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200, headers=()):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), headers=headers)

    def _authed(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            return False
        return c is not None and hmac.compare_digest(c.value.encode(), self.server.token.encode())

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == "/":
            with open(PAGE, "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if not self._authed():
            return self._json({"error": "ต้องใส่รหัสผ่านก่อน"}, 401)
        jobs = self.server.jobs
        if u.path == "/api/options":
            return self._json(options())
        if u.path == "/api/loras":
            model = parse_qs(u.query).get("model", [""])[0]
            return self._json([n for n in sorted(generate.list_loras()) if generate.lora_compatible(n, model)])
        if u.path == "/api/state":
            return self._json({"jobs": jobs.snapshot(), "gallery": jobs.gallery()})
        m = re.fullmatch(r"/(img|thumb|meta)/([^/]+)", u.path)
        path = jobs.image_path(m[2]) if m else None
        if path is None:
            return self._json({"error": "ไม่พบ"}, 404)
        if m[1] == "meta":
            return self._json(appcore.read_params(path) or {})
        cache = [("Cache-Control", "private, max-age=86400")]
        if m[1] == "img":
            with open(path, "rb") as f:
                return self._send(200, f.read(), "image/png", cache)
        thumbs = appcore.load_gallery_thumbs([path], 480)
        if not thumbs:
            return self._json({"error": "เปิดรูปไม่ได้"}, 404)
        buf = io.BytesIO()
        thumbs[0][1].save(buf, "JPEG", quality=85)
        return self._send(200, buf.getvalue(), "image/jpeg", cache)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            self.close_connection = True
            return self._json({"error": "คำสั่งใหญ่เกินไป"}, 413)
        raw = self.rfile.read(n)
        if self.headers.get_content_type() != "application/json":  # กันฟอร์มจากเว็บอื่น
            return self._json({"error": "ต้องเป็น JSON"}, 415)
        try:
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._json({"error": "JSON ไม่ถูกต้อง"}, 400)
        if self.path == "/api/login":
            return self._login(body)
        if not self._authed():
            return self._json({"error": "ต้องใส่รหัสผ่านก่อน"}, 401)
        if self.path == "/api/generate":
            try:
                return self._json({"id": self.server.jobs.add(parse_job(body), self.client_address[0])})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if self.path == "/api/cancel":
            return self._json({"ok": self.server.jobs.cancel(str(body.get("id")))})
        return self._json({"error": "ไม่พบ"}, 404)

    def _login(self, body):
        given = str(body.get("password") or "").strip().encode("utf-8", "replace")
        with self.login_lock:
            ok = hmac.compare_digest(given, self.server.password.encode("utf-8"))
            if not ok:
                time.sleep(LOGIN_DELAY)
        if not ok:
            return self._json({"error": "รหัสผ่านไม่ถูกต้อง"}, 403)
        return self._json({"ok": True}, headers=[("Set-Cookie", (
            f"{COOKIE}={self.server.token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={COOKIE_DAYS * 86400}"))])


class WebServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # Windows: True = สองโปรแกรมจองพอร์ตเดียวกันได้เงียบ ๆ

    def __init__(self, addr, cfg, jobs):
        self.password = str(cfg["password"]).strip()
        self.token = session_token(cfg)
        self.jobs = jobs
        super().__init__(addr, Handler)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):  # มือถือปิดจอกลางทาง
            super().handle_error(request, client_address)


def lan_ip():
    """IP ของเครื่องนี้ในบ้าน (ไม่ส่งข้อมูลออกไปจริง) — หาไม่ได้คืนสตริงว่าง."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.168.1.1", 9))
            return s.getsockname()[0]
        except OSError:
            return ""


def _stop_engine_on_close():
    """ปิดหน้าต่าง console ด้วยปุ่ม X ไม่ผ่าน atexit — ปิด sd-server/llama-server เองไม่ให้ค้างกิน VRAM."""
    if os.name != "nt":
        return None
    import ctypes
    kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint32)

    def on_event(ev):
        if ev in (2, 5, 6):  # close / logoff / shutdown
            sd_server.SERVER.stop()
            local_llm.LLM.stop()
        return 0
    cb = kind(on_event)
    ctypes.windll.kernel32.SetConsoleCtrlHandler(cb, 1)
    return cb  # ผู้เรียกต้องถือไว้ ไม่งั้นโดน GC


def main(argv=None):
    ap = argparse.ArgumentParser(description="หน้าเว็บ GenJab")
    ap.add_argument("--lan", action="store_true", help="ให้เครื่องอื่นในเครือข่ายเปิดได้")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    a = ap.parse_args(argv)
    os.chdir(ROOT)  # generate/appcore หา models/ + settings.json แบบ relative
    cfg = load_config()
    s = appcore.normalize_settings(appcore.load_settings())
    if s["gpu"]:
        generate.apply_gpu_mode(s["gpu"])
    if s["npu_translate"]:  # ตามที่ติ๊กไว้ในแอป — ไม่มี NPU ถอยไป llama-server เอง
        os.environ.setdefault(local_llm.LLM_BACKEND_ENV, "auto")
    out_dir = str(cfg.get("out_dir") or "").strip() or os.path.join(appcore.load_out_dir(), "web")
    jobs = Jobs(os.path.abspath(out_dir), s["engine"], toast if cfg.get("notify", True) else None)
    try:
        srv = WebServer(("0.0.0.0" if a.lan else "127.0.0.1", a.port), cfg, jobs)
    except OSError as e:
        sys.exit(f"เปิดพอร์ต {a.port} ไม่ได้ (เปิดซ้อนอยู่หรือเปล่า?): {e}")
    jobs.start()
    gpu_lock.LOCK.watch(sd_server.SERVER.stop, local_llm.LLM.stop)
    keep = _stop_engine_on_close()  # noqa: F841
    print("GenJab Web พร้อมใช้ — ปิดหน้าต่างนี้ = ปิดเซิร์ฟเวอร์")
    print(f"  เครื่องนี้:   http://localhost:{a.port}")
    if a.lan:
        print(f"  มือถือ/โน้ตบุ๊ก: http://{lan_ip() or '<IP เครื่องนี้>'}:{a.port}")
    print(f"  รหัสผ่าน:    {srv.password}")
    print(f"  เก็บรูปที่:    {jobs.out_dir}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        sd_server.SERVER.stop()
        local_llm.LLM.stop()


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        if _s is not None:
            _s.reconfigure(encoding="utf-8", errors="replace")
    main()
