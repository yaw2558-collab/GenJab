"""รัน LLM บน NPU (AMD XDNA2) ผ่าน FastFlowLM — เหมือน backend NPU ของ Amuse 4.3.

ใช้แปล prompt ไทย→อังกฤษโดยไม่แตะ GPU/VRAM เลย (คืนให้งานเจนรูปทั้งหมด).
ตัวรัน: flmapi.dll ของ Amuse (`RuntimeFastFlowLM/npu`, หรือ env GENJAB_FLM_DIR).
โมเดล: โฟลเดอร์ชื่อตาม model_list.json (เช่น Qwen3-0.6B-NPU2) ใน models/npu/
ข้างโปรแกรม (หรือตั้ง path เองผ่าน env GENJAB_NPU_MODEL).
ที่มาโมเดล: huggingface.co/FastFlowLM (ไฟล์ model.q4nx + config/tokenizer).
ต้องการ NPU driver 32.0.203.311 ขึ้นไป.

เรียก C API ตรงผ่าน ctypes (flm_api_version 3): set_runtime_directory →
model_load → chat_prefill → decode ทีละโทเค็น (สุ่มเองด้วย numpy).
"""
import ctypes
import glob
import json
import os
import threading
import urllib.request

FLM_ENV = "GENJAB_FLM_DIR"
NPU_MODEL_ENV = "GENJAB_NPU_MODEL"
AMUSE_FLM = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Amuse",
                         "RuntimeFastFlowLM", "npu")
FLM_API_VERSION = 3
MIN_CONTEXT = 8192
ERR_CONTEXT_FULL = -4
ERR_BUFFER = -6
RUNTIME_HINT = ("ต้องมี FastFlowLM ของ Amuse 4.3 "
                "(%LOCALAPPDATA%\\Amuse\\RuntimeFastFlowLM\\npu — เปิด Amuse 4.3 "
                "แล้วติดตั้ง backend NPU ก่อน)")
MODEL_HINT = ("ต้องมีโมเดล NPU (เช่น Qwen3-4B-Instruct-2507-NPU2: model.q4nx + "
              "config.json + tokenizer.json + tokenizer_config.json จาก "
              "huggingface.co/FastFlowLM/Qwen3-4B-Instruct-2507-NPU2) ใน models/npu/ "
              "ข้างโปรแกรม หรือตั้ง path เองผ่าน env GENJAB_NPU_MODEL "
              "(ใช้ได้เฉพาะรุ่นที่ runtime มี xclbins ให้ — ดูรายชื่อใน "
              "RuntimeFastFlowLM/npu/xclbins/ ของ Amuse)")


class NpuError(RuntimeError):
    pass


def flm_dir():
    """โฟลเดอร์ runtime NPU — ไม่มี flmapi.dll คืนสตริงว่าง."""
    d = os.environ.get(FLM_ENV, "") or AMUSE_FLM
    return d if os.path.isfile(os.path.join(d, "flmapi.dll")) else ""


def _model_dirs():
    """โฟลเดอร์โมเดล NPU ที่พบ (มี model.q4nx) — env ก่อน แล้ว models/npu/ + ของ Amuse."""
    env = os.environ.get(NPU_MODEL_ENV, "")
    if env:
        return [env] if os.path.isfile(os.path.join(env, "model.q4nx")) else []
    import generate
    roots = [os.path.join(generate.app_dir(), "models", "npu")]
    for base in (generate.AMUSE_MODELS, os.path.join(generate.AMUSE_MODELS, "Models")):
        roots += [os.path.join(base, "llm"), base]
    found = []
    for r in roots:
        for q in sorted(glob.glob(os.path.join(r, "*", "model.q4nx"))):
            if q not in found:
                found.append(os.path.dirname(q))
    return found


def _has_xclbins(model_dir):
    """runtime มี xclbins ของโมเดลนี้ไหม (ไม่มี = โหลดไม่ขึ้น)."""
    d = flm_dir()
    if not d:
        return False
    return os.path.isdir(os.path.join(d, "xclbins",
                                      os.path.basename(os.path.normpath(model_dir))))


def npu_model_dir():
    """โฟลเดอร์โมเดล NPU ตัวแรกที่ใช้ได้ (มี xclbins) — ไม่มีคืนสตริงว่าง."""
    ds = _model_dirs()
    for d in ds:
        if _has_xclbins(d):
            return d
    return ""


def model_list_path():
    """path model_list.json ใน runtime — ไม่มีคืนสตริงว่าง."""
    d = flm_dir()
    p = os.path.join(d, "model_list.json") if d else ""
    return p if p and os.path.isfile(p) else ""


def model_info_for(model_dir):
    """entry ของโมเดลใน model_list.json (dict) — หาไม่เจอคืน None."""
    lp = model_list_path()
    if not lp:
        return None
    try:
        with open(lp, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    want = os.path.basename(os.path.normpath(model_dir))
    fams = data.get("models", {})
    if isinstance(fams, dict):
        for variants in fams.values():
            if isinstance(variants, dict):
                for v in variants.values():
                    if isinstance(v, dict) and v.get("name") == want:
                        return v
    return None


def available():
    """รัน LLM บน NPU ได้ไหม (มีทั้งตัวรัน โมเดล และ entry ใน model_list)."""
    d = npu_model_dir()
    return bool(flm_dir() and d and model_info_for(d))


def chat_request_json(messages, thinking=False, temperature=0.0, top_k=0,
                      top_p=1.0, min_p=0.0, seed=0):
    """JSON request ให้ flm_chat_prefill — messages = [(role, content)]."""
    return json.dumps({
        "messages": [{"role": r, "content": c or ""} for r, c in messages],
        "thinking": bool(thinking),
        "sampler": {"temperature": float(temperature), "top_k": int(top_k),
                    "top_p": float(top_p) if top_p and top_p > 0 else 1.0,
                    "min_p": float(min_p), "seed": int(seed)},
    })


# ---------------------------------------------------------------- ctypes
_LIB = None
_LIB_LOCK = threading.Lock()
_DLL_HANDLES = []


class _ChatResult(ctypes.Structure):
    _fields_ = [("prompt_tokens", ctypes.c_int),
                ("cached_tokens", ctypes.c_int),
                ("context_tokens", ctypes.c_int),
                ("first_token", ctypes.c_int),
                ("preamble_count", ctypes.c_int),
                ("logit_count", ctypes.c_int),
                ("thinking_open", ctypes.c_int),
                ("preamble", ctypes.POINTER(ctypes.c_int)),
                ("logits", ctypes.POINTER(ctypes.c_ushort))]


_CANCEL_CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)


def _lib():
    """โหลด flmapi.dll ครั้งเดียว + ประกาศชนิดฟังก์ชันที่ใช้."""
    global _LIB
    with _LIB_LOCK:
        if _LIB is not None:
            return _LIB
        d = flm_dir()
        if not d:
            raise NpuError(RUNTIME_HINT)
        if hasattr(os, "add_dll_directory"):
            _DLL_HANDLES.append(os.add_dll_directory(d))
        L = ctypes.CDLL(os.path.join(d, "flmapi.dll"))
        vp, cp, i = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
        P = ctypes.POINTER
        sig = {
            "flm_last_error": (cp, []),
            "flm_api_version": (i, []),
            "flm_upstream_version": (cp, []),
            "flm_set_runtime_directory": (i, [cp]),
            "flm_model_load": (i, [cp, cp, i, P(vp)]),
            "flm_model_free": (None, [vp]),
            "flm_tokenize": (i, [vp, cp, P(i), P(i)]),
            "flm_token_text": (i, [vp, i, P(ctypes.c_byte), P(i)]),
            "flm_vocab_size": (i, [vp]),
            "flm_bos_id": (i, [vp]),
            "flm_eos_ids": (i, [vp, P(i), P(i)]),
            "flm_decode": (i, [vp, i, P(P(ctypes.c_ushort)), P(i)]),
            "flm_chat_prefill": (i, [vp, cp, _CANCEL_CB, vp, P(_ChatResult)]),
            "flm_context_length": (i, [vp]),
            "flm_context_capacity": (i, [vp]),
            "flm_context_clear": (i, [vp]),
            "flm_context_resize_supported": (i, [vp]),
            "flm_context_resize": (i, [vp, i]),
            "flm_engine_recreate": (i, [vp, i]),
        }
        for name, (res, args) in sig.items():
            f = getattr(L, name)
            f.restype = res
            f.argtypes = args
        if L.flm_api_version() != FLM_API_VERSION:
            raise NpuError(f"flmapi.dll เป็น API {L.flm_api_version()} "
                           f"ต้อง {FLM_API_VERSION} — อัพ Amuse เป็น 4.3+")
        _check(L, L.flm_set_runtime_directory(os.fsencode(os.path.abspath(d))),
               "ตั้ง runtime directory")
        _LIB = L
        return L


def _check(L, status, what):
    if status < 0:
        msg = (L.flm_last_error() or b"").decode("utf-8", "replace")
        raise NpuError(f"FastFlowLM {what} ล้มเหลว ({status}): {msg}")
    return status


def _token_text(L, model, tok):
    """โทเค็น → str (ขยายบัฟเฟอร์เองถ้าไม่พอ)."""
    n = 64
    while True:
        buf = (ctypes.c_byte * n)()
        cnt = ctypes.c_int(n)
        st = L.flm_token_text(model, tok, buf, ctypes.byref(cnt))
        if st == ERR_BUFFER:
            n *= 4
            continue
        _check(L, st, "ถอดโทเค็น")
        return bytes(buf[:cnt.value]).decode("utf-8", "replace")


def _eos_ids(L, model):
    n = 16
    while True:
        buf = (ctypes.c_int * n)()
        cnt = ctypes.c_int(n)
        st = L.flm_eos_ids(model, buf, ctypes.byref(cnt))
        if st == ERR_BUFFER:
            n *= 4
            continue
        _check(L, st, "อ่าน EOS")
        return set(buf[:cnt.value])


def sample_token(logits, temperature=0.0, top_k=0, top_p=1.0, min_p=0.0, rng=None):
    """เลือกโทเค็นถัดไปจาก logits (numpy float32) — temperature<=0 เอาสูงสุด."""
    import numpy
    w = numpy.asarray(logits, dtype=numpy.float64)
    if temperature is None or temperature <= 0:
        return int(numpy.argmax(w))
    if top_k and top_k > 0 and top_k < w.size:
        idx = numpy.argpartition(w, -top_k)[-top_k:]
        mask = numpy.zeros(w.size, dtype=bool)
        mask[idx] = True
        w = numpy.where(mask, w, -numpy.inf)
    if min_p and min_p > 0:
        mx = numpy.max(w)
        w = numpy.where(w >= mx + numpy.log(min_p), w, -numpy.inf)
    w = (w - numpy.max(w)) / max(temperature, 1e-9)
    p = numpy.exp(w)
    p /= p.sum()
    if top_p and top_p < 1.0:
        order = numpy.argsort(-p)
        cum = numpy.cumsum(p[order])
        cut = int(numpy.searchsorted(cum, top_p)) + 1
        keep = order[:max(1, cut)]
        mask = numpy.zeros(p.size, dtype=bool)
        mask[keep] = True
        p = numpy.where(mask, p, 0.0)
        p /= p.sum()
    r = rng if rng is not None else numpy.random.default_rng()
    return int(r.choice(p.size, p=p))


def _f16_to_f32(ptr, n):
    """ushort (float16) n ตัว → numpy float32 (copy ทันที — บัฟเฟอร์ของ engine).

    ใช้ frombuffer แทน struct.unpack: เดิมแตกทั้ง vocab (~150k ค่า) เป็นตัวเลข Python
    ทุกโทเค็น ~7-14ms เหลือ <1ms ได้ค่าเท่ากันทุกบิต."""
    import numpy
    raw = ctypes.string_at(ptr, n * 2)
    return numpy.frombuffer(raw, dtype="<f2").astype(numpy.float32)


class NpuLLM:
    """LLM บน NPU — โหลดครั้งเดียวค้างไว้ได้ (ไม่แย่ง VRAM งานเจนรูป)."""

    def __init__(self):
        self.lock = threading.RLock()
        self.model = None
        self.model_dir = None
        self.context_size = 0
        self._cancel_cb = _CANCEL_CB(lambda _u: 0)

    def loaded(self):
        return self.model is not None

    def close(self):
        with self.lock:
            m, self.model, self.model_dir = self.model, None, None
            self.context_size = 0
        if m is not None and _LIB is not None:
            _LIB.flm_model_free(m)

    def load(self, model_dir=None, context_size=MIN_CONTEXT):
        """โหลดโมเดลขึ้น NPU — คืนชื่อโมเดล."""
        with self.lock:
            d = model_dir or npu_model_dir()
            if not d:
                raise NpuError(MODEL_HINT)
            if self.model is not None and self.model_dir == d:
                return os.path.basename(os.path.normpath(d))
            try:
                d.encode("ascii")
            except UnicodeEncodeError:
                raise NpuError("path โมเดล NPU ต้องเป็นภาษาอังกฤษล้วน (engine อ่าน path "
                               f"ตาม code page): {d}")
            info = model_info_for(d)
            if info is None:
                raise NpuError(f"ไม่มี {os.path.basename(d)} ใน model_list.json ของ runtime "
                               "— โมเดลนี้ FastFlowLM ไม่รู้จัก")
            L = _lib()
            m = ctypes.c_void_p()
            st = L.flm_model_load(os.fsencode(os.path.abspath(d)),
                                  json.dumps(info).encode("utf-8"),
                                  max(MIN_CONTEXT, int(context_size)),
                                  ctypes.byref(m))
            _check(L, st, "โหลดโมเดล")
            self.close()
            self.model = m
            self.model_dir = d
            self.context_size = _check(L, L.flm_context_capacity(m), "อ่าน context")
            return info.get("name", os.path.basename(d))

    def generate(self, messages, max_tokens=300, temperature=0.0, top_k=0,
                 top_p=1.0, min_p=0.0, seed=0, thinking=False):
        """แชตหนึ่งรอบ — messages = [(role, content)] คืนข้อความตอบ."""
        import numpy
        with self.lock:
            if self.model is None:
                self.load()
            m, L = self.model, _lib()
            req = chat_request_json(messages, thinking=thinking,
                                    temperature=temperature, top_k=top_k,
                                    top_p=top_p, min_p=min_p, seed=seed)
            res = _ChatResult()
            st = L.flm_chat_prefill(m, req.encode("utf-8"), self._cancel_cb,
                                    None, ctypes.byref(res))
            if st == ERR_CONTEXT_FULL:
                raise NpuError("prompt ยาวเกิน context ของโมเดล NPU")
            _check(L, st, "ประมวล prompt")
            stops = _eos_ids(L, m)
            logits = _f16_to_f32(res.logits, res.logit_count)
            ctx = int(res.context_tokens)
            parts = []
            if res.preamble_count > 0:
                parts.append(b"".join(
                    _token_text(L, m, res.preamble[i]).encode("utf-8", "replace")
                    for i in range(res.preamble_count)
                ).decode("utf-8", "replace"))
            pending = int(res.first_token)
            rng = numpy.random.default_rng(seed or None)
            for _ in range(max(1, int(max_tokens))):
                tok = (pending if pending >= 0
                       else sample_token(logits, temperature, top_k, top_p, min_p, rng))
                pending = -1
                if tok in stops:
                    break
                parts.append(_token_text(L, m, tok))
                if ctx + 1 >= self.context_size:
                    break
                lg, cnt = ctypes.POINTER(ctypes.c_ushort)(), ctypes.c_int()
                _check(L, L.flm_decode(m, tok, ctypes.byref(lg), ctypes.byref(cnt)),
                       "เจนโทเค็น")
                logits = _f16_to_f32(lg, cnt.value)
                ctx += 1
            return "".join(parts)

    def translate(self, text):
        """ไทย→อังกฤษ — ไม่มีอักษรไทยคืนเดิม (ไม่โหลดโมเดล)."""
        from cloud_translate import SYSTEM_PROMPT, has_thai
        text = (text or "").strip()
        if not has_thai(text):
            return text
        out = self.generate([("system", SYSTEM_PROMPT), ("user", text)],
                            max_tokens=300, temperature=0.0)
        import local_llm
        clean = local_llm.clean(out)
        if not clean:
            raise NpuError("โมเดล NPU ไม่ได้ส่งคำแปลกลับมา")
        return clean


LLM = NpuLLM()


def translate(text):
    """ไทย→อังกฤษบน NPU (โหลดโมเดลครั้งแรกอัตโนมัติ)."""
    return LLM.translate(text)


def download_model(name, dest_dir=None, progress=None):
    """โหลดโมเดล NPU จาก huggingface.co/FastFlowLM/<name> — คืนโฟลเดอร์โมเดล.

    progress(downloaded_bytes, total_bytes|None) เรียกเป็นระยะ (total จาก file API)."""
    base = f"https://huggingface.co/FastFlowLM/{name}"
    try:
        with urllib.request.urlopen(base + "/raw/main/config.json", timeout=30) as r:
            cfg = json.loads(r.read())
    except (OSError, ValueError) as e:
        raise NpuError(f"โหลด {name} ไม่ได้ ({base}): {e}")
    files = ["config.json", "tokenizer.json", "tokenizer_config.json",
             "model.q4nx", "model.q4nx.data"]
    try:
        with urllib.request.urlopen(
                f"https://huggingface.co/api/models/FastFlowLM/{name}/tree/main",
                timeout=30) as r:
            tree = json.load(r)
        remote = [t["path"] for t in tree if t.get("type") != "directory"]
        files = [f for f in files if f in remote] or remote
    except (OSError, ValueError):
        pass  # ใช้รายชื่อมาตรฐานต่อไป
    import generate
    root = dest_dir or os.path.join(generate.app_dir(), "models", "npu")
    out = os.path.join(root, name)
    os.makedirs(out, exist_ok=True)
    done = 0
    for f in files:
        target = os.path.join(out, f)
        if os.path.isfile(target) and os.path.getsize(target) > 0:
            continue
        tmp = target + ".part"
        req = urllib.request.Request(f"{base}/resolve/main/{f}")
        try:
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as fh:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, None)
        except OSError as e:
            if os.path.isfile(tmp):
                os.remove(tmp)
            raise NpuError(f"โหลด {f} ไม่สำเร็จ: {e}")
        os.replace(tmp, target)
    if not os.path.isfile(os.path.join(out, "model.q4nx")):
        raise NpuError(f"โฟลเดอร์ {name} ไม่มี model.q4nx — โหลดไม่ครบ?")
    return out


def main(argv=None):
    """CLI บางๆ — npu_llm.py [ข้อความไทย] (ว่าง = เช็คสถานะ)."""
    import argparse
    import sys
    ap = argparse.ArgumentParser(description="LLM บน NPU (FastFlowLM) — แปลไทย→อังกฤษ")
    ap.add_argument("text", nargs="?", default=None, help="ข้อความไทย (ว่าง = เช็คสถานะ)")
    ap.add_argument("--model", default=None, help="ชื่อ/โฟลเดอร์โมเดล (ค่าเริ่มตัวแรกที่พบ)")
    ap.add_argument("--download", default=None, metavar="NAME",
                    help="โหลดโมเดลจาก FastFlowLM (เช่น Qwen3-0.6B-NPU2) แล้วจบ")
    args = ap.parse_args(argv)
    try:
        if args.download:
            def prog(d, _t):
                print(f"\r{d / 2**20:.0f} MB", end="", flush=True)
            print("saved:", download_model(args.download, progress=prog))
            return 0
        if args.text is None:
            print("runtime:", flm_dir() or "(ไม่มี)")
            print("model:", npu_model_dir() or "(ไม่มี)")
            print("ready:", "yes" if available() else "no")
            return 0
        if args.model:
            d = (args.model if os.path.isdir(args.model) else None)
            if d is None:
                import generate
                cand = os.path.join(generate.app_dir(), "models", "npu", args.model)
                d = cand if os.path.isdir(cand) else None
            if d is None:
                print(f"ผิดพลาด: ไม่พบโมเดล {args.model}", file=sys.stderr)
                return 1
            LLM.load(d)
        print(translate(args.text))
        return 0
    except (NpuError, FileNotFoundError, RuntimeError, ValueError) as e:
        print("ผิดพลาด: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
