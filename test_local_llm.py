"""เทส local_llm.py แบบไม่เปิด server (`python test_local_llm.py`)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generate
import local_llm as llm

N = 0


def check(name, cond):
    global N
    assert cond, f"FAIL: {name}"
    N += 1


tmp = tempfile.mkdtemp(prefix="genjab-llm-test-")
models = os.path.join(tmp, "models")
amuse = os.path.join(tmp, "amuse", "llm")
os.makedirs(models)
os.makedirs(amuse)
old_app_dir = generate.app_dir
old_amuse = generate.AMUSE_MODELS
old_env = os.environ.get("GENJAB_LLM_MODEL")
generate.app_dir = lambda: tmp
generate.AMUSE_MODELS = os.path.join(tmp, "amuse")
os.environ.pop("GENJAB_LLM_MODEL", None)
try:
    check("no model", llm.llm_model() == "")
    lfm = os.path.join(models, "LFM3-1.7B-Instruct-Q4_K_M.gguf")
    open(lfm, "w").close()
    check("lfm3 fallback", llm.llm_model() == lfm)
    q3 = os.path.join(models, "Qwen3-4B-Instruct-2507-Q4_K_M.gguf")
    open(q3, "w").close()
    check("qwen3 first", llm.llm_model() == q3)
    os.remove(q3)
    gra = os.path.join(models, "granite-4.2-3b-instruct-Q4_K_M.gguf")
    open(gra, "w").close()
    check("lfm3 before granite", llm.llm_model() == lfm)
    os.remove(lfm)
    check("granite fallback", llm.llm_model() == gra)
    q4 = os.path.join(models, "Qwen4-35B-A3B-Q4_K_M.gguf")
    open(q4, "w").close()
    check("granite before qwen4", llm.llm_model() == gra)
    os.remove(gra)
    os.remove(q4)
    mm = os.path.join(amuse, "mmproj-Qwen3VL-8B-Q8_0.gguf")
    al = os.path.join(amuse, "Qwen3-4B-Instruct-2507-Q4_K_M.gguf")
    open(mm, "w").close()
    open(al, "w").close()
    check("amuse llm fallback skips mmproj", llm.llm_model() == al)
    os.remove(al)
    check("mmproj only means none", llm.llm_model() == "")
    ov = os.path.join(tmp, "custom.gguf")
    open(ov, "w").close()
    os.environ["GENJAB_LLM_MODEL"] = ov
    check("env override", llm.llm_model() == ov)
    os.environ["GENJAB_LLM_MODEL"] = os.path.join(tmp, "nope.gguf")
    check("env missing file", llm.llm_model() == "")
finally:
    generate.app_dir = old_app_dir
    generate.AMUSE_MODELS = old_amuse
    if old_env is None:
        os.environ.pop("GENJAB_LLM_MODEL", None)
    else:
        os.environ["GENJAB_LLM_MODEL"] = old_env

exe = os.path.join(tmp, "llama-server.exe")
open(exe, "w").close()
old_se = os.environ.get("GENJAB_LLAMA_SERVER")
os.environ["GENJAB_LLAMA_SERVER"] = exe
os.environ["GENJAB_LLM_MODEL"] = os.path.join(tmp, "nope.gguf")
try:
    check("not available without model", not llm.available())
    os.environ["GENJAB_LLM_MODEL"] = ov
    check("available with exe+model", llm.available())
finally:
    if old_se is None:
        os.environ.pop("GENJAB_LLAMA_SERVER", None)
    else:
        os.environ["GENJAB_LLAMA_SERVER"] = old_se
    if old_env is None:
        os.environ.pop("GENJAB_LLM_MODEL", None)
    else:
        os.environ["GENJAB_LLM_MODEL"] = old_env

check("clean think", llm.clean("abc</think>hello") == "hello")
check("clean quotes", llm.clean(chr(34) + "hello" + chr(34)) == "hello")
check("clean prefix", llm.clean("English prompt: a cat") == "a cat")

old_be = os.environ.get("GENJAB_LLM_BACKEND")
real_npu = sys.modules.get("npu_llm")


class FakeNpu:
    def __init__(self, avail):
        self._avail = avail
        self.calls = []

    def available(self):
        return self._avail

    def translate(self, text):
        self.calls.append(text)
        return "FAKE:" + text


try:
    os.environ.pop("GENJAB_LLM_BACKEND", None)
    check("default not npu", llm.use_npu() is False)
    os.environ["GENJAB_LLM_BACKEND"] = "npu"
    check("forced npu", llm.use_npu() is True)
    sys.modules["npu_llm"] = FakeNpu(True)
    os.environ["GENJAB_LLM_BACKEND"] = "auto"
    check("auto with npu", llm.use_npu() is True)
    check("auto available", llm.available() is True)
    check("translate routes npu", llm.translate("สวัสดี") == "FAKE:สวัสดี")
    sys.modules["npu_llm"] = FakeNpu(False)
    check("auto without npu", llm.use_npu() is False)
finally:
    if old_be is None:
        os.environ.pop("GENJAB_LLM_BACKEND", None)
    else:
        os.environ["GENJAB_LLM_BACKEND"] = old_be
    if real_npu is None:
        sys.modules.pop("npu_llm", None)
    else:
        sys.modules["npu_llm"] = real_npu

print(f"{N} tests OK")
