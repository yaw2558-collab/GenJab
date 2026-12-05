"""รวมไฟล์ transformer แบบ sharded ของ SD 3.5 Large ใน Amuse เป็นไฟล์เดี่ยว — รันครั้งเดียว.

ใช้: python merge_sd35_transformer.py  (อ่าน 2 shards ~15GB ในโฟลเดอร์ Amuse + เขียนไฟล์รวม
ลง models/sd35-large-transformer.safetensors — สตรีมทีละส่วน ไม่โหลดทั้งไฟล์ลงแรม)
"""
import json
import os
import struct
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
from generate import amuse_path  # noqa: E402

SHARDS = ("diffusion_pytorch_model-00001-of-00002.safetensors",
          "diffusion_pytorch_model-00002-of-00002.safetensors")
OUT_NAME = "sd35-large-transformer.safetensors"
CHUNK = 64 * 1024 * 1024


def read_header(path):
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        if n > 200_000_000:
            raise ValueError("header ใหญ่ผิดปกติ (%d) — ไม่ใช่ไฟล์ safetensors?" % n)
        return n, json.loads(f.read(n))


def main():
    src_dir = os.path.join(os.path.dirname(amuse_path("diffusion", "x")),
                           "stable-diffusion-3.5-large", "transformer")
    shards = [os.path.join(src_dir, s) for s in SHARDS]
    for s in shards:
        if not os.path.isfile(s):
            raise SystemExit("ไม่พบ %s — โหลด Stable Diffusion 3.5 Large ในแอป Amuse ก่อน" % s)
    out = os.path.join(BASE, "models", OUT_NAME)
    if os.path.isfile(out):
        print("มี %s แล้ว — ข้าม (ลบไฟล์เดิมก่อนถ้าอยากรวมใหม่)" % out)
        return
    infos = [(s,) + read_header(s) for s in shards]
    merged, order, offset = {}, [], 0
    for s, n, h in infos:
        data_start = 8 + n
        for k, v in h.items():
            if k == "__metadata__":
                continue
            if k in merged:
                raise SystemExit("tensor ซ้ำกัน (%s) — รวมแบบนี้ไม่ได้" % k)
            b, e = v["data_offsets"]
            nv = dict(v)
            nv["data_offsets"] = [offset, offset + (e - b)]
            # เติม prefix แบบไฟล์เดี่ยวมาตรฐาน (ไม่งั้น sd-cli จับตระกูลโมเดลไม่ได้)
            merged["model.diffusion_model." + k] = nv
            order.append((s, data_start + b, e - b))
            offset += e - b
    if "__metadata__" in infos[0][2]:
        merged["__metadata__"] = infos[0][2]["__metadata__"]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    hjson = json.dumps(merged).encode("utf-8")
    with open(out, "wb") as f:
        f.write(struct.pack("<Q", len(hjson)))
        f.write(hjson)
        for s, src_off, sz in order:
            with open(s, "rb") as sf:
                sf.seek(src_off)
                left = sz
                while left:
                    buf = sf.read(min(CHUNK, left))
                    if not buf:
                        raise SystemExit("อ่าน %s ไม่ครบ" % s)
                    f.write(buf)
                    left -= len(buf)
    print("รวมเสร็จ: %s (%d tensors, %.2f GB)"
          % (out, len(merged), os.path.getsize(out) / 1024**3))


if __name__ == "__main__":
    main()
