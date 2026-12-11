"""ตัดพื้นหลังรูปด้วย BiRefNet (ONNX) — คืน PIL RGBA พื้นหลังโปร่งใส.

โมเดล: ไฟล์ BiRefNet*.onnx ใน models/ ข้างโปรแกรม (หรือโฟลเดอร์โมเดลของ Amuse,
หรือตั้ง path เองผ่าน env GENJAB_BIREFNET) — ไม่มีคืนสตริงว่าง/raise พร้อมบอกที่วาง.
"""
import glob
import os

import numpy
from PIL import Image

MODEL_GLOB = "BiRefNet*.onnx"
MODEL_ENV = "GENJAB_BIREFNET"
SIZE = 1024
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
HINT = ("ไม่มีโมเดลตัดพื้นหลัง BiRefNet — วางไฟล์ BiRefNet*.onnx "
        "ใน models/ ข้างโปรแกรม (หรือตั้ง path ผ่าน env GENJAB_BIREFNET)")

try:
    import onnxruntime as ort
except ImportError:
    ort = None

_SESSIONS = {}


def birefnet_model():
    """path โมเดล BiRefNet — ไม่มีคืนสตริงว่าง."""
    env = os.environ.get(MODEL_ENV, "")
    if env:
        return env if os.path.isfile(env) else ""
    import generate
    cands = [os.path.join(generate.app_dir(), "models"),
             os.path.join(generate.AMUSE_MODELS, "Models"),
             generate.AMUSE_MODELS]
    for d in cands:
        hits = sorted(glob.glob(os.path.join(d, "**", MODEL_GLOB), recursive=True))
        if hits:
            return hits[0]
    return ""


def available():
    """ตัดพื้นหลังได้ไหม (มีทั้ง onnxruntime และโมเดล)."""
    return bool(ort is not None and birefnet_model())


def _preprocess(im):
    """PIL Image → float32 (1, 3, 1024, 1024) normalize แบบ ImageNet."""
    im = im.convert("RGB").resize((SIZE, SIZE), Image.BILINEAR)
    a = numpy.asarray(im, dtype=numpy.float32) / 255.0
    a = (a - numpy.array(MEAN, dtype=numpy.float32)) / numpy.array(STD, dtype=numpy.float32)
    return a.transpose(2, 0, 1)[numpy.newaxis].astype(numpy.float32)


def _postprocess(logits, size):
    """logits (1, 1, h, w) → มาสก์ขาวดำ PIL L ขนาด size (กว้าง, สูง)."""
    m = numpy.asarray(logits, dtype=numpy.float32).squeeze()
    m = 1.0 / (1.0 + numpy.exp(-m))
    m = numpy.round(m * 255).astype(numpy.uint8)
    return Image.fromarray(m, mode="L").resize((int(size[0]), int(size[1])), Image.BILINEAR)


def _session_for(model):
    if model not in _SESSIONS:
        _SESSIONS[model] = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    return _SESSIONS[model]


def remove_bg(src):
    """ตัดพื้นหลังรูป คืน PIL RGBA — ไฟล์/โมเดลไม่มี raise FileNotFoundError."""
    if not src or not os.path.isfile(str(src)):
        raise FileNotFoundError(f"ไม่พบรูปที่จะตัดพื้นหลัง: {src}")
    model = birefnet_model()
    if not model:
        raise FileNotFoundError(HINT)
    if ort is None:
        raise RuntimeError("ตัดพื้นหลังต้องติดตั้ง onnxruntime (pip install onnxruntime)")
    with Image.open(src) as im:
        rgb = im.convert("RGB")
    t = _preprocess(rgb)
    sess = _session_for(model)
    out = sess.run(None, {sess.get_inputs()[0].name: t})[0]
    rgba = rgb.copy()
    rgba.putalpha(_postprocess(out, rgb.size))
    return rgba