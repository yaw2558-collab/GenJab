"""ติดตั้ง env ทำ 3D ในเครื่อง (TripoSR + torch CPU + โมเดลฟรี) — รันครั้งเดียวต่อเครื่อง.

ใช้: python setup_local3d.py  (รันด้วย python ตัวไหนก็ได้ — สคริปต์สร้าง venv ของตัวเอง)
ได้: local3d-env/ (gitignore) + local3d-src/TripoSR/ (gitignore) + models/3d/triposr/ (gitignore)
เน็ตต้องใช้ตอนติดตั้ง (pip ~1GB + โมเดล 1.7GB + rembg ~170MB) — ติดตั้งแล้วเจนออฟไลน์ได้.
"""
import glob
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ENV = os.path.join(BASE, "local3d-env")
SRC = os.path.join(BASE, "local3d-src", "TripoSR")
WEIGHTS = os.path.join(BASE, "models", "3d", "triposr")
WHEELS = os.path.join(BASE, "local3d_wheels")
TORCH_INDEX = "https://download.pytorch.org/whl/cpu"
DEPS = ["torch==2.15.0", "transformers==4.35.0", "einops==0.7.0",
        "omegaconf==2.3.0", "trimesh==4.4.1", "xatlas==0.0.9",
        "moderngl==5.10.0", "rembg==2.0.57", "onnxruntime", "huggingface-hub",
        "imageio"]
TRIPOSR_URL = "https://github.com/VAST-AI-Research/TripoSR.git"
TORCHMCUBES_URL = "https://github.com/tatsy/torchmcubes.git"


def _env_python():
    return os.path.join(ENV, "Scripts", "python.exe")


def _sh(cmd, **kw):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def step_src():
    if os.path.isfile(os.path.join(SRC, "run.py")):
        print("มีซอร์ส TripoSR แล้ว — ข้าม")
        return
    _sh(["git", "clone", "--depth", "1", TRIPOSR_URL, SRC])


def step_venv():
    if os.path.isfile(_env_python()):
        print("มี local3d-env แล้ว — ข้าม")
        return
    _sh([sys.executable, "-m", "venv", ENV])


def step_deps():
    py = _env_python()
    _sh([py, "-m", "pip", "install", "--upgrade", "pip"])
    _sh([py, "-m", "pip", "install", "--index-url", TORCH_INDEX, DEPS[0]])
    _sh([py, "-m", "pip", "install"] + DEPS[1:])


def step_torchmcubes():
    py = _env_python()
    wheels = sorted(glob.glob(os.path.join(WHEELS, "torchmcubes-*.whl")))
    if wheels:
        _sh([py, "-m", "pip", "install", wheels[-1]])
        return
    print("ไม่มี wheel สำเร็จ — build จากซอร์ส (ต้องมี Visual Studio C++)")
    _sh([py, "-m", "pip", "install", "scikit-build-core", "cmake", "ninja", "pybind11"])
    _sh([py, "-m", "pip", "install", "--no-build-isolation",
         "git+" + TORCHMCUBES_URL])


def step_weights():
    ckpt = os.path.join(WEIGHTS, "model.ckpt")
    cfg = os.path.join(WEIGHTS, "config.yaml")
    if os.path.isfile(ckpt) and os.path.isfile(cfg):
        print("มีโมเดล TripoSR แล้ว — ข้าม")
        return
    code = ("from huggingface_hub import hf_hub_download; "
            "[print(hf_hub_download('stabilityai/TripoSR', f, local_dir=%r)) "
            "for f in ['model.ckpt', 'config.yaml']]" % WEIGHTS)
    _sh([_env_python(), "-c", code])


def step_rembg():
    try:
        _sh([_env_python(), "-c", "import rembg; rembg.new_session('u2net'); print('rembg ok')"])
    except subprocess.CalledProcessError:
        print("โหลดโมเดลตัดพื้นหลังไม่สำเร็จ — ไว้โหลดตอนเจนครั้งแรกก็ได้")


def step_verify():
    _sh([_env_python(), os.path.join(SRC, "run.py"), "--help"], cwd=SRC,
        stdout=subprocess.DEVNULL)
    print("ตรวจแล้ว: TripoSR รันได้")


def main():
    os.chdir(BASE)
    for name, fn in (("ซอร์ส TripoSR", step_src), ("venv", step_venv),
                     ("ไลบรารี", step_deps), ("torchmcubes", step_torchmcubes),
                     ("โมเดล", step_weights), ("ตัวตัดพื้นหลัง", step_rembg),
                     ("ตรวจ", step_verify)):
        print("== %s ==" % name, flush=True)
        fn()
    print("เสร็จ! ปุ่ม ส่งไปทำ 3D ใน GenJab ใช้โหมด local ได้แล้ว")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        raise SystemExit("ติดตั้งไม่สำเร็จ (คำสั่งล้มเหลว %d) — ดูข้อความข้างบน" % e.returncode)
