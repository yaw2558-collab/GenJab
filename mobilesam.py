"""จิ้มวัตถุเพื่อสร้างมาสก์ด้วย MobileSAM (ONNX) — เหมือน Select Object ของ Amuse 4.3.

โมเดล: mobile_sam_image_encoder.onnx (28MB) + sam_mask_decoder_single.onnx (16MB)
ใน models/extractors/ ข้างโปรแกรม (หรือโฟลเดอร์ extractors ของ Amuse,
หรือตั้ง path เองผ่าน env GENJAB_MOBILESAM_ENC/GENJAB_MOBILESAM_DEC).
ที่มา: huggingface.co/t9749/mobilesam-onnx (encoder รับรูป RGB 0..255 ด้านยาว 1024,
decoder คืนมาสก์ logits ขนาดเท่ารูปต้นฉบับ — > 0 คือวัตถุ).
"""
import glob
import os

import numpy
from PIL import Image

ENCODER_FILE = "mobile_sam_image_encoder.onnx"
DECODER_FILE = "sam_mask_decoder_single.onnx"
ENCODER_ENV = "GENJAB_MOBILESAM_ENC"
DECODER_ENV = "GENJAB_MOBILESAM_DEC"
ENCODER_SIDE = 1024
HINT = ("ไม่มีโมเดล MobileSAM — วาง mobile_sam_image_encoder.onnx + "
        "sam_mask_decoder_single.onnx (huggingface.co/t9749/mobilesam-onnx) "
        "ใน models/extractors/ ข้างโปรแกรม")

try:
    import onnxruntime as ort
except ImportError:
    ort = None

_SESSIONS = {}


def _find_model(env_name, filename):
    """path โมเดลตาม env ก่อน แล้ว models/extractors/ + โฟลเดอร์ของ Amuse."""
    env = os.environ.get(env_name, "")
    if env:
        return env if os.path.isfile(env) else ""
    import generate
    cands = [os.path.join(generate.app_dir(), "models", "extractors"),
             os.path.join(generate.app_dir(), "models")]
    for base in (generate.AMUSE_MODELS, os.path.join(generate.AMUSE_MODELS, "Models")):
        cands += [os.path.join(base, "extractors"), base]
    for d in cands:
        hits = sorted(glob.glob(os.path.join(d, "**", filename), recursive=True))
        if hits:
            return hits[0]
    return ""


def encoder_model():
    """path encoder — ไม่มีคืนสตริงว่าง."""
    return _find_model(ENCODER_ENV, ENCODER_FILE)


def decoder_model():
    """path decoder — ไม่มีคืนสตริงว่าง."""
    return _find_model(DECODER_ENV, DECODER_FILE)


def available():
    """จิ้มวัตถุได้ไหม (มีทั้ง onnxruntime และโมเดลคู่)."""
    return bool(ort is not None and encoder_model() and decoder_model())


def _session_for(model):
    if model not in _SESSIONS:
        _SESSIONS[model] = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    return _SESSIONS[model]


def _prep_encoder_input(rgb):
    """PIL RGB → (array [H, W, 3] float32 ด้านยาว 1024, สเกลที่ใช้)."""
    w, h = rgb.size
    s = ENCODER_SIDE / max(w, h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    a = numpy.asarray(rgb.resize((nw, nh), Image.BILINEAR), dtype=numpy.float32)
    return a, s


class MobileSAM:
    """เอนโค้ดรูปครั้งเดียว แล้วจิ้ม/ตีกรอบถามมาสก์ได้หลายรอบ (แคชตามรูป)."""

    def __init__(self, image_path):
        if ort is None:
            raise RuntimeError("จิ้มวัตถุต้องติดตั้ง onnxruntime (pip install onnxruntime)")
        enc, dec = encoder_model(), decoder_model()
        if not enc or not dec:
            raise FileNotFoundError(HINT)
        if not image_path or not os.path.isfile(image_path):
            raise FileNotFoundError(f"ไม่พบรูป: {image_path}")
        self.enc_sess = _session_for(enc)
        self.dec_sess = _session_for(dec)
        with Image.open(image_path) as im:
            self.rgb = im.convert("RGB")
        self.size = self.rgb.size
        arr, self.scale = _prep_encoder_input(self.rgb)
        ein = self.enc_sess.get_inputs()[0]
        feed = {ein.name: arr[None] if len(ein.shape) == 4 else arr}
        self.embedding = self.enc_sess.run(None, feed)[0]

    def _decoder_feed(self, points, box):
        """points = [(x, y, label)] พิกัดรูปต้นฉบับ (1 = วัตถุ, 0 = พื้นหลัง)."""
        names = [i.name for i in self.dec_sess.get_inputs()]
        coords, labels = [], []
        for x, y, lab in points:
            coords.append([x * self.scale, y * self.scale])
            labels.append(1 if lab else 0)
        if box is not None:
            (x0, y0, x1, y1) = box
            coords += [[x0 * self.scale, y0 * self.scale],
                       [x1 * self.scale, y1 * self.scale]]
            labels += [2, 3]
        if not coords:
            raise ValueError("ต้องมีจุดหรือกรอบอย่างน้อยหนึ่งอย่าง")
        coords.append([0.0, 0.0])
        labels.append(-1)
        feed = {}
        if "image_embeddings" in names:
            feed["image_embeddings"] = self.embedding.astype(numpy.float32)
        else:
            feed[names[0]] = self.embedding.astype(numpy.float32)
        pc = numpy.array([coords], dtype=numpy.float32)
        pl = numpy.array([labels], dtype=numpy.float32)
        for cand in ("point_coords", "points", names[1] if len(names) > 1 else ""):
            if cand and cand in names:
                feed[cand] = pc
                break
        for cand in ("point_labels", "labels", names[2] if len(names) > 2 else ""):
            if cand and cand in names:
                feed[cand] = pl
                break
        if "mask_input" in names:
            feed["mask_input"] = numpy.zeros((1, 1, 256, 256), dtype=numpy.float32)
        if "has_mask_input" in names:
            feed["has_mask_input"] = numpy.zeros((1,), dtype=numpy.float32)
        if "orig_im_size" in names:
            feed["orig_im_size"] = numpy.array(self.size[::-1], dtype=numpy.float32)
        return feed

    def select(self, points=(), box=None):
        """คืนมาสก์ PIL L ขนาดเท่ารูปต้นฉบับ (ขาว = วัตถุที่จิ้ม/ตีกรอบ)."""
        feed = self._decoder_feed(list(points), box)
        out = self.dec_sess.run(None, feed)[0]
        m = numpy.asarray(out, dtype=numpy.float32).reshape(-1)
        want = self.size[0] * self.size[1]
        if m.size != want:
            # decoder บางตัวคืน [1, 1, 256, 256] — ขยายให้เท่ารูปต้นฉบับเอง
            sq = int(round(m.size ** 0.5))
            m = numpy.asarray(Image.fromarray((m.reshape(sq, sq) > 0).astype(numpy.uint8) * 255)
                              .resize(self.size, Image.NEAREST)).reshape(-1) > 0
        else:
            m = m > 0
        return Image.fromarray((m.reshape(self.size[1], self.size[0])
                                .astype(numpy.uint8) * 255), mode="L")
