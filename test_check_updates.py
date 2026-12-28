"""เทส check_updates.py แบบไม่ใช้เน็ต (`python test_check_updates.py`)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_updates as cu

# เทสห้ามเขียนลง update.log ตัวจริง (เคยทำให้ log มีบรรทัดลบบิลด์ปลอม)
cu.LOG_PATH = os.path.join(tempfile.mkdtemp(prefix="genjab-upd-log-"), "update.log")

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
check("help path stripped", cu.portable_help(b"v1\r\nUsage: C:\\my dir\\bin\\sd-cli.exe [options]\r\n  --x\r\n")
      == b"v1\r\nUsage: sd-cli.exe [options]\r\n  --x\r\n")
check("help without path kept", cu.portable_help(b"Usage: sd-cli.exe [options]\r\n") == b"Usage: sd-cli.exe [options]\r\n")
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

# prune_old_engines: เหลือใหม่สุด + ตัวที่ env ชี้ + alt ที่อ้างชื่อ — ที่เหลือลบ
import shutil as _shutil
_ptmp = tempfile.mkdtemp(prefix="genjab-prune-test-")
for _d in ("sdcli-1195", "sdcli-1221", "sdcli-1226", "sdcli-1106",
           "sdcli-rocm-1218", "sdcli-rocm-1221", "sdcli-broken"):
    os.makedirs(os.path.join(_ptmp, _d, "bin"), exist_ok=True)
for _d in ("sdcli-1195", "sdcli-1221", "sdcli-1226", "sdcli-1106",
           "sdcli-rocm-1218", "sdcli-rocm-1221"):
    open(os.path.join(_ptmp, _d, "bin", "sd-cli.exe"), "w").close()
cu.ROOT = _ptmp
_old_env = dict(os.environ)
os.environ["TEXT2IMAGE_SDCLI"] = os.path.join(_ptmp, "sdcli-1221", "bin", "sd-cli.exe")
os.environ["TEXT2IMAGE_SDCLI_ROCM"] = os.path.join(_ptmp, "sdcli-rocm-1218", "bin", "sd-cli.exe")
try:
    _msg = cu.prune_old_engines()
    _left = sorted(os.listdir(_ptmp))
    check("prune keeps newest", "sdcli-1226" in _left and "sdcli-rocm-1221" in _left)
    check("prune keeps env", "sdcli-1221" in _left and "sdcli-rocm-1218" in _left)
    check("prune keeps alt+broken", "sdcli-1106" in _left and "sdcli-broken" in _left)
    check("prune deletes old", "sdcli-1195" not in _left)
    check("prune msg", "1 โฟลเดอร์" in _msg)
finally:
    cu.ROOT = old_root
    os.environ.clear()
    os.environ.update(_old_env)
_shutil.rmtree(_ptmp, ignore_errors=True)

# บิลด์ที่ smoke ไม่ผ่าน: ต้องลบโฟลเดอร์ ลองใหม่รอบหน้า ครบ 3 ครั้งค่อยข้าม และไม่ขวางช่อง rocm
_ftmp = tempfile.mkdtemp(prefix="genjab-fail-test-")
_names = ("ROOT", "FAILED_PATH", "log", "ensure_gitignore", "help_bytes", "check_free_space",
          "download_asset", "stage_vulkan", "stage_rocm", "smoke", "set_user_env", "HELP_PATH",
          "code_flags", "fetch_releases")
_saved = {k: getattr(cu, k) for k in _names}
_old_env = dict(os.environ)


def _stage(prefix):
    def go(n, _zip):
        d = os.path.join(_ftmp, f"{prefix}{n}", "bin")
        os.makedirs(d)
        exe = os.path.join(d, "sd-cli.exe")
        open(exe, "w").close()
        return exe
    return go


_downloads = []
try:
    cu.ROOT = _ftmp
    cu.FAILED_PATH = os.path.join(_ftmp, "update_failed.json")
    cu.HELP_PATH = os.path.join(_ftmp, "help.txt")
    cu.log = lambda m: None
    cu.ensure_gitignore = lambda e: None
    cu.help_bytes = lambda e: b"--x " * 200
    cu.code_flags = lambda: set()
    cu.check_free_space = lambda *a: None
    cu.download_asset = lambda a, d: _downloads.append(a["name"])
    cu.stage_vulkan, cu.stage_rocm = _stage("sdcli-"), _stage("sdcli-rocm-")
    cu.smoke = lambda env, tag, args=(): not tag.startswith("vulkan")
    _set = []
    cu.set_user_env = lambda k, v: _set.append(k)
    os.environ.pop("TEXT2IMAGE_SDCLI", None)
    os.environ["TEXT2IMAGE_SDCLI_ROCM"] = os.path.join(_ftmp, "sdcli-rocm-1", "bin", "sd-cli.exe")
    cu.fetch_releases = lambda: [{"tag_name": "master-1300-abc", "assets": [
        {"name": "sd-master-abc-bin-win-vulkan-x64.zip"},
        {"name": "sd-master-abc-bin-win-rocm-10.1.0-x64.zip"}]}]
    for _i in range(3):
        try:
            cu.sdcli_update(no_prune=True)
            check("failed build raises", False)
        except RuntimeError as e:
            check("failed build raises", "smoke" in str(e))
        check("failed build removed", not os.path.exists(os.path.join(_ftmp, "sdcli-1300")))
    check("rocm still switched", _set == ["TEXT2IMAGE_SDCLI_ROCM"])
    check("retried 3 times", sum("vulkan" in d for d in _downloads) == 3)
    _out = cu.sdcli_update(no_prune=True)
    check("skips after 3", _out[0].startswith("ข้าม") and len(_downloads) == 4)
    os.environ["TEXT2IMAGE_SDCLI"] = os.path.join(_ftmp, "sdcli-1200", "bin", "sd-cli.exe")
    check("env behind warns", "1200" in cu._env_behind("TEXT2IMAGE_SDCLI", cu.DIR_RE, 1243))
    check("env current quiet", cu._env_behind("TEXT2IMAGE_SDCLI", cu.DIR_RE, 1200) == "")
finally:
    for _k, _v in _saved.items():
        setattr(cu, _k, _v)
    os.environ.clear()
    os.environ.update(_old_env)
    _shutil.rmtree(_ftmp, ignore_errors=True)

# acquire_lock: กันรันซ้อน — ล็อกของโปรเซสที่ยังอยู่กันไว้, ล็อกค้าง/โปรเซสตายยึดคืนได้
_ltmp = tempfile.mkdtemp(prefix="genjab-lock-test-")
_lock = os.path.join(_ltmp, "update.lock")
try:
    check("lock first", cu.acquire_lock(_lock))
    check("lock busy (same pid)", not cu.acquire_lock(_lock))
    cu.release_lock(_lock)
    check("lock released", not os.path.exists(_lock))
    import subprocess as _sp
    _p = _sp.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        with open(_lock, "w") as _fh:
            _fh.write(str(_p.pid))
        check("pid alive", cu._pid_alive(_p.pid))
        check("lock held by live proc", not cu.acquire_lock(_lock))
        _old = os.path.getmtime(_lock) - cu.LOCK_STALE_SECS - 10
        os.utime(_lock, (_old, _old))
        check("stale lock taken", cu.acquire_lock(_lock))
        cu.release_lock(_lock)
    finally:
        _p.kill()
        _p.wait()
    with open(_lock, "w") as _fh:
        _fh.write(str(_p.pid))
    check("pid dead", not cu._pid_alive(_p.pid))
    check("dead-owner lock taken", cu.acquire_lock(_lock))
    cu.release_lock(_lock)
    with open(_lock, "w") as _fh:
        _fh.write("garbage")
    check("corrupt lock taken", cu.acquire_lock(_lock))
    # main(): มีรอบอื่นถือล็อกอยู่ → ข้ามเงียบ ๆ ไม่แตะอะไร
    _saved_lock = cu.LOCK_PATH
    cu.LOCK_PATH = _lock
    _calls = []
    _saved_run = cu._run
    cu._run = lambda a: _calls.append(a) or 0
    try:
        check("main skips when locked", cu.main(["--sdcli-only"]) == 0 and _calls == []
              and os.path.exists(_lock))
        cu.release_lock(_lock)
        check("main runs + releases", cu.main(["--sdcli-only"]) == 0 and len(_calls) == 1
              and not os.path.exists(_lock))
    finally:
        cu._run = _saved_run
        cu.LOCK_PATH = _saved_lock
finally:
    _shutil.rmtree(_ltmp, ignore_errors=True)

# download_asset: หลุดกลางทางต้องโหลดต่อ (เซิร์ฟเวอร์ปลอม ไม่ใช้เน็ต)
import hashlib as _hl
import io as _io

_data = bytes(range(256)) * 40
_ranges = []


class _Resp(_io.BytesIO):
    def __init__(self, body, status):
        super().__init__(body)
        self.status = status
        self.headers = {}


def _server(per_conn, support_range=True):
    def _open(req, timeout=None):
        rng = req.get_header("Range")
        _ranges.append(rng)
        start = int(rng[6:-1]) if rng and support_range else 0
        if per_conn == 0:
            raise cu.urllib.error.URLError("down")
        n = per_conn if support_range or not rng else len(_data)
        return _Resp(_data[start:start + n], 206 if start else 200)
    return _open


_dl_saved = (cu.urllib.request.urlopen, cu.time.sleep)
_dl_dir = tempfile.mkdtemp(prefix="genjab-dl-")
_dl = os.path.join(_dl_dir, "a.zip")
_asset = {"browser_download_url": "https://x/a.zip", "size": len(_data),
          "digest": "sha256:" + _hl.sha256(_data).hexdigest()}


def _dl_error(asset):
    try:
        cu.download_asset(asset, _dl)
    except RuntimeError as e:
        return str(e)
    return ""


try:
    cu.time.sleep = lambda s: None
    cu.urllib.request.urlopen = _server(3000)
    check("download resumes", cu.download_asset(_asset, _dl) == len(_data)
          and open(_dl, "rb").read() == _data
          and _ranges == [None, "bytes=3000-", "bytes=6000-", "bytes=9000-"])
    cu.urllib.request.urlopen = _server(3000, support_range=False)
    check("download restarts without range", cu.download_asset(_asset, _dl) == len(_data)
          and open(_dl, "rb").read() == _data)
    _ranges.clear()
    cu.urllib.request.urlopen = _server(0)
    check("download gives up when stalled", "ไม่ตรง" in _dl_error(_asset)
          and len(_ranges) == cu.DOWNLOAD_STALL_TRIES)
    cu.urllib.request.urlopen = _server(3000)
    check("download bad sha rejected",
          "sha256" in _dl_error(dict(_asset, digest="sha256:" + "0" * 64)))
finally:
    cu.urllib.request.urlopen, cu.time.sleep = _dl_saved
    __import__("shutil").rmtree(_dl_dir, ignore_errors=True)

# git_update กับ repo จริงใน temp: ดึงไม่ได้/สาขาถูกลบต้องแจ้ง ไม่ใช่บอกว่า "ล่าสุดแล้ว"
import subprocess as _sp
_gtmp = tempfile.mkdtemp(prefix="genjab-git-test-")
_remote, _work = os.path.join(_gtmp, "remote.git"), os.path.join(_gtmp, "work")


def _git(*a, cwd=None):
    _sp.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
            cwd=cwd or _work, check=True, capture_output=True)


def _git_result():
    try:
        return "ok", cu.git_update()
    except RuntimeError as e:
        return "error", str(e)


_groot = cu.ROOT
try:
    _git("init", "--bare", "-b", "main", _remote, cwd=_gtmp)
    _git("clone", _remote, _work, cwd=_gtmp)
    _git("checkout", "-b", "main")
    _git("commit", "--allow-empty", "-m", "a")
    _git("push", "-u", "origin", "main")
    _git("checkout", "-b", "old")
    _git("push", "-u", "origin", "old")
    cu.ROOT = _work
    _r = _git_result()
    check("git up to date", _r[0] == "ok" and "ล่าสุดแล้ว" in _r[1])
    _git("branch", "-D", "old", cwd=_remote)
    _r = _git_result()
    check("deleted branch reported", _r[0] == "error" and "ถูกลบ" in _r[1] and "switch main" in _r[1])
    _git("fetch", "--prune", "origin")
    _r = _git_result()
    check("deleted branch reported after prune", _r[0] == "error" and "ถูกลบ" in _r[1])
    _git("checkout", "-b", "mine", "--no-track")
    _r = _git_result()
    check("local-only branch skipped", _r[0] == "ok" and _r[1].startswith("ข้าม"))
    _git("checkout", "main")
    _git("remote", "set-url", "origin", os.path.join(_gtmp, "nope.git"))
    _r = _git_result()
    check("fetch failure reported", _r[0] == "error" and "fetch ล้มเหลว" in _r[1])
finally:
    cu.ROOT = _groot
    _shutil.rmtree(_gtmp, ignore_errors=True)

print(f"{N} tests OK")
