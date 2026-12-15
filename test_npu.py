"""เทส npu_llm.py แบบไม่แตะ NPU จริง (`python test_npu.py`)."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import npu_llm as npu

N = 0


def check(name, cond):
    global N
    assert cond, f"FAIL: {name}"
    N += 1


d = json.loads(npu.chat_request_json([("system", "s"), ("user", "u")]))
check("req roles", [m["role"] for m in d["messages"]] == ["system", "user"])
check("req thinking off", d["thinking"] is False)
check("req sampler", d["sampler"]["temperature"] == 0.0 and d["sampler"]["top_p"] == 1.0)
d2 = json.loads(npu.chat_request_json([("user", "x")], thinking=True,
                                      temperature=0.7, top_k=40, seed=5))
check("req opts", d2["thinking"] is True and d2["sampler"]["top_k"] == 40
      and d2["sampler"]["seed"] == 5)

import numpy
check("greedy", npu.sample_token(numpy.array([1.0, 5.0, 2.0])) == 1)
check("greedy temp0", npu.sample_token(numpy.array([1.0, 5.0, 2.0]),
                                       temperature=0.0) == 1)
t1 = npu.sample_token(numpy.array([1.0, 5.0, 2.0]), temperature=1.0,
                      rng=numpy.random.default_rng(1))
t2 = npu.sample_token(numpy.array([1.0, 5.0, 2.0]), temperature=1.0,
                      rng=numpy.random.default_rng(1))
check("seeded same", t1 == t2 and t1 in (0, 1, 2))
check("top1 greedy", npu.sample_token(numpy.array([1.0, 5.0, 2.0]),
                                      temperature=1.0, top_k=1,
                                      rng=numpy.random.default_rng(0)) == 1)

tmp = tempfile.mkdtemp(prefix="genjab-npu-test-")
rt = os.path.join(tmp, "npu")
os.makedirs(rt)
open(os.path.join(rt, "flmapi.dll"), "w").close()
ml = {"model_path": "models",
      "models": {"qwen3": {"0.6b": {"name": "Qwen3-0.6B-NPU2", "size": 600000000}}}}
with open(os.path.join(rt, "model_list.json"), "w", encoding="utf-8") as f:
    json.dump(ml, f)
mdir = os.path.join(tmp, "models", "npu", "Qwen3-0.6B-NPU2")
os.makedirs(mdir)
open(os.path.join(mdir, "model.q4nx"), "w").close()
os.makedirs(os.path.join(rt, "xclbins", "Qwen3-0.6B-NPU2"))
old_flm = os.environ.get(npu.FLM_ENV)
old_mod = os.environ.get(npu.NPU_MODEL_ENV)
os.environ[npu.FLM_ENV] = rt
os.environ[npu.NPU_MODEL_ENV] = mdir
try:
    check("flm dir", npu.flm_dir() == rt)
    check("model dir", npu.npu_model_dir() == mdir)
    info = npu.model_info_for(mdir)
    check("info found", info is not None and info["size"] == 600000000)
    check("available true", npu.available() is True)
    os.environ[npu.NPU_MODEL_ENV] = os.path.join(tmp, "Other-NPU2")
    check("info missing", npu.model_info_for(os.environ[npu.NPU_MODEL_ENV]) is None)
    check("available false", npu.available() is False)
    llm = npu.NpuLLM()
    check("not loaded", llm.loaded() is False)
    llm.close()
    try:
        llm.load(os.path.join(tmp, "nope"))
        check("load missing raises", False)
    except npu.NpuError:
        check("load missing raises", True)
    check("translate passthrough", llm.translate("hello") == "hello")
    check("translate empty", llm.translate("  ") == "")
finally:
    if old_flm is None:
        os.environ.pop(npu.FLM_ENV, None)
    else:
        os.environ[npu.FLM_ENV] = old_flm
    if old_mod is None:
        os.environ.pop(npu.NPU_MODEL_ENV, None)
    else:
        os.environ[npu.NPU_MODEL_ENV] = old_mod

# logits float16 จาก engine → float32 ต้องได้ค่าเท่ากับวิธีเดิม (struct.unpack) ทุกตัว
import ctypes
import struct
_vals = numpy.array([0.0, -0.0, 1.5, -2.25, 65504.0, 1e-7, numpy.inf, -numpy.inf]
                    + list(numpy.linspace(-30, 30, 1000)), dtype=numpy.float16)
_buf = ctypes.create_string_buffer(_vals.tobytes(), len(_vals) * 2)
_ptr = ctypes.cast(_buf, ctypes.POINTER(ctypes.c_ushort))
_got = npu._f16_to_f32(_ptr, len(_vals))
_old = numpy.array(struct.unpack("<%de" % len(_vals), _vals.tobytes()), dtype=numpy.float32)
check("f16 dtype", _got.dtype == numpy.float32 and _got.shape == (len(_vals),))
check("f16 same as struct", numpy.array_equal(_got, _old))
_buf[0:2] = b"\x00\x3c"  # แก้บัฟเฟอร์ engine ทีหลังต้องไม่กระทบค่าที่คืนไป (copy แล้ว)
check("f16 copied", _got[0] == 0.0)
check("f16 writable", _got.flags.writeable)

check("cli status", npu.main([]) == 0)

print(f"{N} tests OK")
