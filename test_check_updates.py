"""เทส check_updates.py แบบไม่ใช้เน็ต (`python test_check_updates.py`)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_updates as cu

N = 0


def check(name, cond):
    global N
    assert cond, f"FAIL: {name}"
    N += 1


def fake_asset(name):
    return {"name": name, "browser_download_url": f"https://x/{name}",
            "size": 10, "digest": "sha256:" + "0" * 64}


def fake_rel(tag, sha, kinds=("vulkan", "rocm"), draft=False):
    assets = []
    if "vulkan" in kinds:
        assets.append(fake_asset(f"sd-master-{sha}-bin-win-vulkan-x64.zip"))
    if "rocm" in kinds:
        assets.append(fake_asset(f"sd-master-{sha}-bin-win-rocm-10.1.0-x64.zip"))
    return {"tag_name": tag, "draft": draft, "assets": assets}


# pick_release: เลือกเลขสูงสุด ข้าม draft/asset ไม่ครบ
rels = [fake_rel("master-1195-f036d77", "f036d77"),
        fake_rel("master-1196-aaaaaaa", "aaaaaaa", kinds=("vulkan",)),
        fake_rel("master-1194-15f75a5", "15f75a5", draft=True),
        fake_rel("not-a-release", "xxxxxxx")]
r = cu.pick_release(rels, need_rocm=True)
check("pick newest complete", r is not None and r[0] == 1195 and r[1] == "f036d77"
      and set(r[2]) == {"vulkan", "rocm"})
r = cu.pick_release(rels, need_rocm=False)
check("pick newest vulkan-only", r is not None and r[0] == 1196 and set(r[2]) == {"vulkan"})
check("pick none", cu.pick_release([fake_rel("x", "y", kinds=())], True) is None)

# local_versions: อ่านเลขจากโฟลเดอร์ที่มี bin/sd-cli.exe
tmp = tempfile.mkdtemp(prefix="genjab-upd-test-")
os.makedirs(os.path.join(tmp, "sdcli-1187", "bin"))
open(os.path.join(tmp, "sdcli-1187", "bin", "sd-cli.exe"), "w").close()
os.makedirs(os.path.join(tmp, "sdcli-1195"))  # ไม่มี exe — ไม่นับ
os.makedirs(os.path.join(tmp, "sdcli-rocm-1187", "bin"))
open(os.path.join(tmp, "sdcli-rocm-1187", "bin", "sd-cli.exe"), "w").close()
old_root = cu.ROOT
cu.ROOT = tmp
try:
    check("local vulkan", cu.local_versions(cu.DIR_RE) == 1187)
    check("local rocm", cu.local_versions(cu.ROCM_DIR_RE) == 1187)
finally:
    cu.ROOT = old_root

# help_flags / is_optional / code_flags
help_out = b"  --steps INT\n  --cfg FLOAT\n  --ip-adapter PATH\n  --help\n"
flags = cu.help_flags(help_out)
check("help flags", flags == {"--steps", "--cfg", "--ip-adapter", "--help"})
check("optional ip-adapter", cu.is_optional("--ip-adapter-strength"))
check("optional preprocess", cu.is_optional("--image-preprocess"))
check("not optional", not cu.is_optional("--steps"))
cf = cu.code_flags()
check("code flags type", isinstance(cf, set) and len(cf) > 10)
check("own args excluded", "--engine" not in cf and "--backend" not in cf)

# check_free_space: พอผ่าน ไม่พอ raise บอก MB (mock disk_usage ไม่แตะดิสก์จริง)
import types as _t
_real_du = cu.shutil.disk_usage
try:
    cu.shutil.disk_usage = lambda p: _t.SimpleNamespace(total=100, used=10, free=90)
    check("space enough", cu.check_free_space("x", 90, "T") == 90)
    cu.shutil.disk_usage = lambda p: _t.SimpleNamespace(total=100, used=99, free=1)
    try:
        cu.check_free_space("x", 90, "T")
    except RuntimeError as e:
        check("space short msg", "MB" in str(e))
    else:
        raise AssertionError("short space should raise RuntimeError")

    def _boom(p):
        raise OSError("no disk")
    cu.shutil.disk_usage = _boom
    try:
        cu.check_free_space("x", 1, "T")
    except RuntimeError as e:
        check("space check error", "no disk" in str(e))
    else:
        raise AssertionError("disk error should raise RuntimeError")
finally:
    cu.shutil.disk_usage = _real_du
check("slack const", cu.DOWNLOAD_SLACK_BYTES == 512 * 1024 * 1024)

print(f"{N} tests OK")
