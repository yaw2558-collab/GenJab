"""แปล prompt ไทย→อังกฤษในเครื่อง ด้วย llama-server (llama.cpp ที่มากับ Amuse) — ไม่ต้องใช้เน็ต/คีย์.

โมเดล: env GENJAB_LLM_MODEL ก่อน, ตามด้วย Qwen3-4B-Instruct*.gguf (หรือ LFM3*/Granite*/Qwen4*.gguf) ใน models/ ข้างโปรแกรม,
สุดท้ายไฟล์ .gguf ในโฟลเดอร์ llm ของ Amuse. ตัวรัน: env GENJAB_LLAMA_SERVER ก่อน แล้ว runtime/llama-vulkan/ ข้างโปรแกรม แล้วของ Amuse.

server เปิดตอนแปลครั้งแรก (~7 วิ) แปลรอบต่อไป < 1 วิ — ปิดเองเมื่อไม่ได้ใช้ IDLE_SECS
และ generate ปิดให้ก่อนเจนรูปทุกครั้ง (คืน VRAM ให้โมเดลรูป). ผลแปลจำไว้รายข้อความ.
"""
import argparse
import atexit
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

from cloud_translate import SYSTEM_PROMPT, has_thai

IDLE_SECS = 300
START_TIMEOUT = 180
AMUSE_LLAMA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Amuse", "RuntimeLlamaCpp")
AMUSE_LLAMA = os.path.join(AMUSE_LLAMA_DIR, "vulkan", "llama-server.exe")


def _app_dir():
    import generate
    return generate.app_dir()


def llama_server_exe():
    """llama-server.exe — env GENJAB_LLAMA_SERVER ก่อน แล้วที่ห่อมากับแอป
    (runtime/llama-vulkan/) แล้วของ Amuse (ทุกโฟลเดอร์ใน RuntimeLlamaCpp)
    สุดท้ายใน PATH; ไม่มีคืนสตริงว่าง."""
    env = os.environ.get("GENJAB_LLAMA_SERVER", "")
    if env:
        return env if os.path.isfile(env) else ""
    base = _app_dir()
    for cand in (os.path.join(base, "runtime", "llama-vulkan", "llama-server.exe"),
                 os.path.join(base, "runtime", "llama-server.exe")):
        if os.path.isfile(cand):
            return cand
    if os.path.isfile(AMUSE_LLAMA):
        return AMUSE_LLAMA
    pats = sorted(glob.glob(os.path.join(AMUSE_LLAMA_DIR, "*", "llama-server.exe")))
    if pats:
        return pats[0]
    found = shutil.which("llama-server.exe")
    return found if found else ""


def llm_model():
    """ไฟล์ .gguf ที่ใช้แปล — ไม่มีคืนสตริงว่าง."""
    env = os.environ.get("GENJAB_LLM_MODEL", "")
    if env:
        return env if os.path.isfile(env) else ""
    for pat in ("Qwen3-4B-Instruct*.gguf", "LFM3*.gguf", "Granite*.gguf", "Qwen4*.gguf"):
        hits = sorted(glob.glob(os.path.join(_app_dir(), "models", pat)))
        if hits:
            return hits[0]
    import generate
    for d in [os.path.join(generate.AMUSE_MODELS, "llm")]:
        hits = sorted(glob.glob(os.path.join(d, "**", "*.gguf"), recursive=True))
        hits = [h for h in hits if "mmproj" not in os.path.basename(h).lower()]
        if hits:
            return hits[0]
    return ""


LLM_BACKEND_ENV = "GENJAB_LLM_BACKEND"


def use_npu():
    """ใช้ NPU แปลไหม — env GENJAB_LLM_BACKEND: npu = บังคับ, auto = มีก็ใช้, อื่น = llama."""
    be = os.environ.get(LLM_BACKEND_ENV, "llama").strip().lower()
    if be == "npu":
        return True
    if be == "auto":
        import npu_llm
        return npu_llm.available()
    return False


def available():
    """แปลในเครื่องได้ไหม (มีทั้งตัวรันและโมเดล)."""
    if use_npu():
        import npu_llm
        return npu_llm.available()
    return bool(llama_server_exe() and llm_model())


MISSING_HINT = ("แปลในเครื่องต้องมี llama-server ของ Amuse (4.0+) + โมเดล "
                "Qwen3-4B-Instruct-2507-Q4_K_M.gguf (หรือ LFM3/Granite/Qwen4 .gguf) "
                "ใน models/ ข้างโปรแกรม")

EXE_HINT = ("ขาดตัวรัน llama-server.exe — ปกติอยู่ใน runtime/llama-vulkan/ ข้างโปรแกรม "
"(หรือตั้ง path เองผ่าน env GENJAB_LLAMA_SERVER)")
MODEL_HINT = ("ขาดโมเดล Qwen3-4B-Instruct-2507-Q4_K_M.gguf (หรือ LFM3/Granite/Qwen4 .gguf) "
"ใน models/ ข้างโปรแกรม")


def missing_hint():
    """ข้อความบอกของที่ขาดจริง — ตัวรัน โมเดล หรือทั้งคู่ (ว่าง = พร้อมแปล)."""
    exe, model = llama_server_exe(), llm_model()
    if not exe and not model:
        return MISSING_HINT
    if not exe:
        return EXE_HINT
    if not model:
        return MODEL_HINT
    return ""


def clean(text):
    """ตัดเครื่องหมายคำพูด/หัวข้อที่โมเดลชอบแถมมา."""
    text = (text or "").strip()
    if "</think>" in text:
        text = text.split("</think>", 1)[1].strip()
    text = text.strip().strip('"').strip("“”").strip()
    if text.lower().startswith("english prompt:"):
        text = text[len("english prompt:"):].strip()
    return text


class LlamaServer:
    def __init__(self):
        self.lock = threading.RLock()
        self.proc = None
        self.port = None
        self.key = None
        self._idle = None
        self.cache = {}

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        with self.lock:
            if self._idle is not None:
                self._idle.cancel()
                self._idle = None
            proc, self.proc, self.port, self.key = self.proc, None, None, None
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass

    def _ensure(self, exe, model):
        key = (exe, model)
        with self.lock:
            if self.alive() and self.key == key:
                return f"http://127.0.0.1:{self.port}"
        self.stop()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        log = os.path.join(tempfile.gettempdir(), "genjab-llama-server.log")
        kw = {}
        flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if flag:
            kw["creationflags"] = flag
        with open(log, "w", encoding="utf-8", errors="replace") as fh:
            proc = subprocess.Popen([exe, "-m", model, "--port", str(port), "-ngl", "99",
                                     "-c", "2048", "--jinja"],
                                    stdout=fh, stderr=subprocess.STDOUT, **kw)
        with self.lock:
            self.proc, self.port, self.key = proc, port, key
        url = f"http://127.0.0.1:{port}"
        t0 = time.time()
        while True:
            if proc.poll() is not None:
                self.stop()
                raise RuntimeError(f"llama-server เปิดไม่ขึ้น (ดู {log})")
            try:
                r = json.loads(urllib.request.urlopen(url + "/health", timeout=2).read())
                if r.get("status") == "ok":
                    return url
            except (urllib.error.URLError, OSError, ValueError):
                pass
            if time.time() - t0 > START_TIMEOUT:
                self.stop()
                raise RuntimeError(f"llama-server ไม่ตอบภายใน {START_TIMEOUT} วิ (ดู {log})")
            time.sleep(0.3)

    def translate(self, text):
        """ไทย→อังกฤษ — ไม่มีอักษรไทยคืนเดิม (ไม่เปิด server)."""
        text = (text or "").strip()
        if not has_thai(text):
            return text
        if text in self.cache:
            return self.cache[text]
        exe, model = llama_server_exe(), llm_model()
        if not exe or not model:
            raise FileNotFoundError(missing_hint())
        url = self._ensure(exe, model)
        body = {"messages": [{"role": "system", "content": SYSTEM_PROMPT},
                             {"role": "user", "content": text}],
                "temperature": 0, "max_tokens": 300}
        req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=300).read())
        finally:
            with self.lock:
                if self.alive():
                    if self._idle is not None:
                        self._idle.cancel()
                    self._idle = threading.Timer(IDLE_SECS, self.stop)
                    self._idle.daemon = True
                    self._idle.start()
        out = clean(((d.get("choices") or [{}])[0].get("message") or {}).get("content", ""))
        if not out:
            raise RuntimeError("โมเดลแปลไม่ได้ส่งคำแปลกลับมา")
        self.cache[text] = out
        return out


LLM = LlamaServer()
atexit.register(LLM.stop)


def translate(text):
    if use_npu():
        import npu_llm
        return npu_llm.translate(text)
    return LLM.translate(text)


def main(argv=None):
    """CLI บางๆ ห่อ library — GUI เดิมเรียก translate(text) เหมือนเดิม."""
    ap = argparse.ArgumentParser(description="แปล prompt ไทย→อังกฤษในเครื่อง (llama-server)")
    ap.add_argument("text", nargs="?", default=None,
                    help="ข้อความไทย (ว่าง = อ่านจาก stdin)")
    args = ap.parse_args(argv)
    text = args.text
    if text is None:
        if sys.stdin.isatty():
            ap.error("ต้องระบุข้อความ หรือไพพ์ผ่าน stdin")
        text = sys.stdin.read()
    try:
        print(translate(text))
        return 0
    except (FileNotFoundError, RuntimeError, ValueError) as e:
        print("ผิดพลาด: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
