"""เช็ก + ติดตั้งอัพเดต GenJab อัตโนมัติ (รันตอนเปิดเครื่องผ่าน Scheduled Task).

```
.venv\\Scripts\\python.exe check_updates.py              # รันจริง: อัปเดตทุกอย่างที่ทำได้
.venv\\Scripts\\python.exe check_updates.py --check     # ดูอย่างเดียว ไม่เปลี่ยนอะไร
.venv\\Scripts\\python.exe check_updates.py --git-only  # อัปโค้ดอย่างเดียว
.venv\\Scripts\\python.exe check_updates.py --sdcli-only # อัปบิลด์ sd-cli อย่างเดียว
.venv\\Scripts\\python.exe check_updates.py --skip-smoke # ข้ามเจนทดสอบ (เร็ว แต่เสี่ยง)
.venv\\Scripts\\python.exe check_updates.py --no-switch  # โหลด+ตรวจบิลด์ใหม่ แต่ยังไม่สลับ env
.venv\\Scripts\\python.exe check_updates.py --no-prune   # เก็บ build เก่าไว้ทั้งหมด (ปกติลบอัตโนมัติ)
```

ทำ 2 อย่าง: (1) `git pull --ff-only` (ข้ามถ้ามีงานค้าง/คอมมิตโลคัล;
ไฟล์ที่สคริปต์นี้เจนเอง `sdcli-help.txt`/`.gitignore` ถูกเขียนทับได้เลย
ไม่นับเป็นงานค้าง) (2) เทียบบิลด์ sd-cli `master-N` ล่าสุดของ
leejet/stable-diffusion.cpp กับโฟลเดอร์ `sdcli-*/` ถ้ามีใหม่กว่า → โหลด zip
(vulkan + rocm ถ้าเครื่องนี้ใช้ rocm อยู่) → ตรวจ sha256 เทียบ digest ของ
release → แตกไฟล์ → รัน `--help` + เทียบแฟล็กที่โค้ด GenJab ใช้ → smoke test
เจนจริง → ผ่านหมดค่อยสลับ env `TEXT2IMAGE_SDCLI*` (เก็บบิลด์ใหม่สุด + ตัวที่กำลังใช้ไว้ถอยกลับ ที่เหลือลบอัตโนมัติ; ปิดด้วย `--no-prune`)

บันทึกผลทุกครั้งที่ `update.log` + แจ้งเตือน Windows toast เฉพาะตอนมีอะไร
เปลี่ยนหรือล้มเหลว (ไม่มีอะไรใหม่ = เงียบ) — ใช้ stdlib ล้วน ไม่มี dependency.
"""
import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(ROOT, "update.log")
HELP_PATH = os.path.join(ROOT, "sdcli-help.txt")
LOCK_PATH = os.path.join(ROOT, "update.lock")  # กันรันซ้อน (Scheduled Task + รันมือ)
LOCK_STALE_SECS = 3 * 3600  # ล็อกเก่ากว่านี้ถือว่าค้าง (smoke 2 ช่อง ~20 นาที + โหลด)
FAILED_PATH = os.path.join(ROOT, "update_failed.json")  # {"vulkan-1300": จำนวนครั้งที่ไม่ผ่าน}
MAX_BUILD_TRIES = 3  # บิลด์เดิมไม่ผ่านครบเท่านี้เลิกโหลดซ้ำ รอรุ่นถัดไป (rocm ก้อนละ ~300MB)
GITIGNORE_PATH = os.path.join(ROOT, ".gitignore")
API_URL = "https://api.github.com/repos/leejet/stable-diffusion.cpp/releases?per_page=10"
TAG_RE = re.compile(r"^master-(\d+)-([0-9a-f]+)$")
DIR_RE = re.compile(r"^sdcli-(\d+)$")
ROCM_DIR_RE = re.compile(r"^sdcli-rocm-(\d+)$")
FLAG_RE = re.compile(r"--[a-z][a-z0-9-]+")
ARG_RE = re.compile(r"add_argument\(\s*[\"'](--[a-z0-9-]+)[\"']")

# ไฟล์ที่สคริปต์นี้เขียนเอง — pull ทับได้เลย ไม่ถือว่าเป็นงานค้าง
AUTO_FILES = {"sdcli-help.txt", ".gitignore", "update.log"}
# แฟล็ก sd-cli ที่หายไปแล้วยอมได้ (โค้ดมี fallback: face engine / canny ผ่าน PIL)
OPTIONAL_PREFIXES = ("--ip-adapter", "--image-preprocess")
# ไฟล์โค้ดที่ประกอบคำสั่ง sd-cli — สแกนหาแฟล็กที่ GenJab ใช้จริง
FLAG_SOURCES = ("generate.py", "model_catalog.py", "appcore.py", "sd_server.py")
LOG_KEEP_BYTES = 200 * 1024
DOWNLOAD_SLACK_BYTES = 512 * 1024 * 1024  # เผื่อที่แตกไฟล์ + ไฟล์ชั่วคราว
DOWNLOAD_STALL_TRIES = 5  # ต่อใหม่แล้วไม่ได้ข้อมูลเพิ่มติดกันเท่านี้ = ยอมแพ้
DOWNLOAD_MAX_CONNECTS = 200


def log(msg):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    try:
        print(line, flush=True)
    except UnicodeEncodeError:  # console ไม่ใช่ UTF-8 (เช่น cp874) — พิมพ์แบบตัดอักขระ
        print(line.encode("ascii", "replace").decode("ascii"), flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def rotate_log():
    try:
        if os.path.getsize(LOG_PATH) > LOG_KEEP_BYTES * 2:
            with open(LOG_PATH, "rb") as fh:
                fh.seek(-LOG_KEEP_BYTES, os.SEEK_END)
                tail = fh.read().decode("utf-8", "replace").split("\n", 1)[-1]
            with open(LOG_PATH, "w", encoding="utf-8") as fh:
                fh.write(tail)
    except (OSError, ValueError):
        pass


def _popen_flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(cmd, timeout=120, env=None, cwd=None):
    """รันคำสั่งแบบซ่อนหน้าต่าง คืน CompletedProcess (text, แทนอักขระพัง)."""
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                          timeout=timeout, env=env, cwd=cwd or ROOT,
                          creationflags=_popen_flags())


def notify(title, body):
    """แจ้งเตือน Windows toast (พังก็ข้าม — มี update.log เป็นหลักฐานอยู่แล้ว)."""
    t = title.replace("'", "''")
    b = body.replace("'", "''")
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
          "ContentType = WindowsRuntime] | Out-Null; "
          "$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(1); "
          f"$x.GetElementsByTagName('text')[0].AppendChild($x.CreateTextNode('{t}')) | Out-Null; "
          f"$x.GetElementsByTagName('text')[1].AppendChild($x.CreateTextNode('{b}')) | Out-Null; "
          "$n = [Windows.UI.Notifications.ToastNotification]::new($x); "
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('GenJab').Show($n)")
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                        "-WindowStyle", "Hidden", "-Command", ps],
                       capture_output=True, timeout=30, creationflags=_popen_flags())
    except (OSError, subprocess.SubprocessError):
        pass


# ---------- ส่วนที่ 1: โค้ด GenJab (git) ----------
def _fetch_failed(branch, fetched):
    """fetch ไม่ผ่าน — สาขาถูกลบ/ดึงไม่ได้ raise (ขึ้นแจ้งเตือน), สาขาที่ไม่เคย push คืนข้อความข้าม."""
    try:
        # exit 2 = ติดต่อ GitHub ได้แต่ไม่มีสาขานี้ (ไม่ต้องแกะข้อความ error ที่แปลตามภาษาเครื่อง)
        gone = run(["git", "ls-remote", "--exit-code", "--heads", "origin",
                    f"refs/heads/{branch}"], timeout=60).returncode == 2
    except subprocess.SubprocessError:
        gone = False
    if not gone:
        raise RuntimeError(f"git fetch ล้มเหลว: {(fetched.stderr or fetched.stdout).strip()[:300]}")
    tracked = (run(["git", "config", f"branch.{branch}.merge"], timeout=30).returncode == 0
               or run(["git", "rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}"],
                      timeout=30).returncode == 0)
    if not tracked:
        return f"ข้าม git: สาขา {branch} มีแค่ในเครื่อง ยังไม่เคย push"
    raise RuntimeError(f"สาขา {branch} ถูกลบจาก GitHub แล้ว เครื่องนี้จะไม่ได้โค้ดใหม่ — "
                       "ย้ายสาขาด้วย git switch main แล้ว git pull")


def git_update(check_only=False):
    """fetch + pull --ff-only — คืนข้อความสรุปยกเว้นพัง (raise)."""
    if not shutil.which("git"):
        return "ข้าม git: ไม่พบคำสั่ง git"
    br = run(["git", "branch", "--show-current"], timeout=30)
    branch = (br.stdout or "").strip()
    if not branch:
        return "ข้าม git: ไม่ได้อยู่บนสาขาไหน (detached HEAD?)"
    try:
        fetched = run(["git", "fetch", "origin", branch], timeout=180)
    except subprocess.TimeoutExpired:
        raise RuntimeError("git fetch หมดเวลา (เน็ตล่ม?)")
    except subprocess.SubprocessError as e:
        raise RuntimeError(f"git fetch ล้มเหลว: {e}")
    if fetched.returncode != 0:  # ไม่เช็กตรงนี้จะเทียบกับ origin/ ที่จำไว้เก่า แล้วบอกว่า "ล่าสุดแล้ว"
        return _fetch_failed(branch, fetched)
    behind = run(["git", "rev-list", "--count", f"HEAD..origin/{branch}"],
                 timeout=30)
    ahead = run(["git", "rev-list", "--count", f"origin/{branch}..HEAD"],
                timeout=30)
    try:
        n_behind, n_ahead = int(behind.stdout.strip()), int(ahead.stdout.strip())
    except ValueError:
        return f"ข้าม git: อ่านสถานะสาขา {branch} ไม่ได้"
    if n_behind <= 0:
        return f"โค้ดล่าสุดแล้ว ({branch})"
    if n_ahead > 0:
        return (f"ข้าม git pull: มีคอมมิตโลคัล {n_ahead} ตัวบน {branch} "
                f"(ตามหลัง origin {n_behind}) — push/จัดการเองก่อน")
    dirty = run(["git", "status", "--porcelain"], timeout=30).stdout.splitlines()
    dirty_paths = [ln[3:].strip().strip('"') for ln in dirty if len(ln) > 3]
    foreign = [p for p in dirty_paths if p.split("/")[0] not in AUTO_FILES
               and p not in AUTO_FILES]
    if foreign:
        shown = ", ".join(foreign[:5]) + ("..." if len(foreign) > 5 else "")
        return (f"ข้าม git pull: มีงานค้าง ({shown}) — "
                f"commit/stash ก่อนแล้วรันใหม่ (ตามหลัง origin {n_behind} คอมมิต)")
    if check_only:
        return f"มีโค้ดใหม่รอ pull {n_behind} คอมมิตบน {branch} (--check ไม่ pull ให้)"
    if dirty_paths:  # เหลือแต่ไฟล์ที่สคริปต์นี้เจนเอง — ทิ้งแล้ว pull ทับได้
        run(["git", "checkout", "--", "sdcli-help.txt", ".gitignore"], timeout=30)
    p = run(["git", "pull", "--ff-only"], timeout=300)
    if p.returncode != 0:
        raise RuntimeError(f"git pull ล้มเหลว: {(p.stderr or p.stdout).strip()[:300]}")
    return f"อัปโค้ด {branch} แล้ว (+{n_behind} คอมมิต)"


# ---------- ส่วนที่ 2: บิลด์ sd-cli ----------
def local_versions(pattern, need_exe=True):
    """เลข N สูงสุดของโฟลเดอร์ที่ตรง pattern (มี bin/sd-cli.exe) — ไม่มีคืน 0."""
    best = 0
    try:
        names = os.listdir(ROOT)
    except OSError:
        return 0
    for name in names:
        m = pattern.match(name)
        if not m:
            continue
        if need_exe and not os.path.isfile(os.path.join(ROOT, name, "bin", "sd-cli.exe")):
            continue
        best = max(best, int(m.group(1)))
    return best


def fetch_releases(retries=5, wait=30):
    """ดึง release ล่าสุดจาก GitHub API (รอเน็ตหลังบูต) — คืน list ของ dict."""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(API_URL, headers={"User-Agent": "GenJab-update-check"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001 — เน็ตยังไม่มา ลองใหม่
            last = e
            log(f"ดึง release ไม่ได้ (รอบ {i + 1}/{retries}): {e}")
            time.sleep(wait)
    raise RuntimeError(f"ติดต่อ GitHub API ไม่ได้เลย: {last}")


def pick_release(releases, need_rocm):
    """release ใหม่สุดที่มี asset ครบตามต้องการ — คืน (N, sha, {kind: asset}) หรือ None."""
    best = None
    for rel in releases:
        m = TAG_RE.match(rel.get("tag_name") or "")
        if not m or rel.get("draft"):
            continue
        n, sha = int(m.group(1)), m.group(2)
        by_name = {a.get("name"): a for a in rel.get("assets") or []}
        vk = by_name.get(f"sd-master-{sha}-bin-win-vulkan-x64.zip")
        rc = by_name.get(f"sd-master-{sha}-bin-win-rocm-10.1.0-x64.zip")
        if not vk or (need_rocm and not rc):
            continue
        if best is None or n > best[0]:
            best = (n, sha, {"vulkan": vk, "rocm": rc} if need_rocm else {"vulkan": vk})
    return best


def check_free_space(path, need, label):
    """พื้นที่ว่างต้องพอ — ไม่พอ raise RuntimeError บอกเลข MB (เช็กก่อนเริ่มโหลด)."""
    try:
        free = shutil.disk_usage(path).free
    except OSError as e:
        raise RuntimeError(f"เช็คพื้นที่ว่าง{label}ไม่ได้: {e}")
    if free < need:
        raise RuntimeError(
            f"พื้นที่ว่าง{label}ไม่พอ: มี {free // 1024 // 1024}MB "
            f"ต้องใช้ {need // 1024 // 1024}MB — ลบไฟล์แล้วรันใหม่")
    return free


def download_asset(asset, dest):
    """โหลด asset + ตรวจขนาด/sha256 เทียบ digest ของ release.

    หลุดกลางทางโหลดต่อจากจุดเดิม (HTTP Range) — ยอมแพ้เมื่อไม่คืบหน้าติดกัน
    DOWNLOAD_STALL_TRIES ครั้ง หรือต่อใหม่ครบ DOWNLOAD_MAX_CONNECTS."""
    url, want_size = asset["browser_download_url"], asset.get("size", 0)
    digest = (asset.get("digest") or "").replace("sha256:", "")
    h = hashlib.sha256()
    got = stalls = connects = 0
    last = None
    with open(dest, "wb") as fh:
        while True:
            connects += 1
            before = got
            headers = {"User-Agent": "GenJab-update-check"}
            if got:
                headers["Range"] = f"bytes={got}-"
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=120) as r:
                    if got and r.status != 206:  # เซิร์ฟเวอร์ไม่รับ Range ส่งมาทั้งไฟล์ — เริ่มใหม่
                        fh.seek(0)
                        fh.truncate()
                        h = hashlib.sha256()
                        got = 0
                    if not want_size:  # API ไม่บอกขนาด — ใช้ที่เซิร์ฟเวอร์แจ้งแทน
                        want_size = int(r.headers.get("Content-Length") or 0)
                    while True:
                        chunk = r.read(64 * 1024)
                        if not chunk:
                            break
                        fh.write(chunk)
                        h.update(chunk)
                        got += len(chunk)
                last = None
            except (urllib.error.URLError, http.client.HTTPException,
                    ConnectionError, TimeoutError, ssl.SSLError) as e:
                last = e
            if got >= want_size if want_size else last is None:
                break
            stalls = 0 if got > before else stalls + 1
            if stalls >= DOWNLOAD_STALL_TRIES or connects >= DOWNLOAD_MAX_CONNECTS:
                break
            time.sleep(min(30, 2 ** stalls))
    if connects > 1:
        log(f"โหลดหลุดกลางทาง ต่อใหม่ {connects - 1} ครั้ง (ได้ {got}/{want_size} bytes)")
    if want_size and got != want_size:
        raise RuntimeError(f"{dest} ขนาด {got} ไม่ตรง {want_size} (โหลดไม่ครบ?"
                           + (f" {last}" if last else "") + ")")
    if last is not None and not want_size:
        raise RuntimeError(f"{dest} โหลดไม่สำเร็จ: {last}")
    if digest and h.hexdigest() != digest:
        raise RuntimeError(f"{dest} sha256 ไม่ตรง digest ของ release")
    return got


def stage_vulkan(n, zippath):
    """แตก zip vulkan (ไฟล์อยู่ชั้นบนสุด) ลง sdcli-N/bin/ — คืน path sd-cli.exe."""
    bindir = os.path.join(ROOT, f"sdcli-{n}", "bin")
    os.makedirs(bindir, exist_ok=True)
    with zipfile.ZipFile(zippath) as zf:
        bad = zf.testzip()
        if bad:
            raise RuntimeError(f"zip เสียที่ไฟล์ {bad}")
        zf.extractall(bindir)
    exe = os.path.join(bindir, "sd-cli.exe")
    if not os.path.isfile(exe):
        raise RuntimeError("แตก zip แล้วไม่เจอ sd-cli.exe")
    keep = os.path.join(ROOT, f"sdcli-{n}", f"vulkan-{n}.zip")
    if os.path.abspath(zippath) != os.path.abspath(keep):
        shutil.move(zippath, keep)
    return exe


def stage_rocm(n, zippath):
    """ก๊อปรันไทม์ rocm ชุดเดิมทั้งโฟลเดอร์ แล้วทับด้วยไฟล์ใน zip (สูตรเดิม)."""
    base = os.path.join(ROOT, "sdcli-rocm", "bin")
    if not os.path.isfile(os.path.join(base, "sd-cli.exe")):
        prev = local_versions(ROCM_DIR_RE)
        base = os.path.join(ROOT, f"sdcli-rocm-{prev}", "bin") if prev else ""
        if not base or not os.path.isfile(os.path.join(base, "sd-cli.exe")):
            raise RuntimeError("ไม่พบรันไทม์ rocm ชุดเดิมให้ก๊อปต่อ")
    bindir = os.path.join(ROOT, f"sdcli-rocm-{n}", "bin")
    os.makedirs(bindir, exist_ok=True)
    for name in os.listdir(base):
        s = os.path.join(base, name)
        d = os.path.join(bindir, name)
        if os.path.isdir(s):
            shutil.copytree(s, d, dirs_exist_ok=True)
        else:
            shutil.copy2(s, d)
    with zipfile.ZipFile(zippath) as zf:
        bad = zf.testzip()
        if bad:
            raise RuntimeError(f"zip rocm เสียที่ไฟล์ {bad}")
        zf.extractall(bindir)
    exe = os.path.join(bindir, "sd-cli.exe")
    if not os.path.isfile(exe):
        raise RuntimeError("ทับ zip rocm แล้วไม่เจอ sd-cli.exe")
    keep = os.path.join(ROOT, f"sdcli-rocm-{n}", f"rocm-{n}.zip")
    if os.path.abspath(zippath) != os.path.abspath(keep):
        shutil.move(zippath, keep)
    return exe


# ---------- ส่วนที่ 3: ตรวจ + สลับบิลด์ ----------
def help_bytes(exe):
    """รัน sd-cli --help (พิสูจน์ว่า DLL ครบรันได้) — คืน bytes ดิบของ output."""
    p = subprocess.run([exe, "--help"], capture_output=True, timeout=60,
                       creationflags=_popen_flags())
    out = (p.stdout or b"") + (p.stderr or b"")
    if len(out) < 500:
        raise RuntimeError(f"{exe} --help ได้ output แค่ {len(out)} bytes (รันไม่ขึ้น?)")
    return out


def portable_help(out):
    """ตัด path ของเครื่องออกจากบรรทัด Usage — sdcli-help.txt เหมือนกันทุกเครื่อง ไม่ขึ้นเป็นงานค้าง."""
    return re.sub(rb"(?m)^(Usage: ).*?(sd-cli\.exe)", rb"\1\2", out, count=1)


def help_flags(out):
    return set(FLAG_RE.findall(out.decode("utf-8", "replace")))


def code_flags():
    """แฟล็ก `--x` ที่โค้ด GenJab อ้างถึง (ตัดออปชันของ generate.py เองออก)."""
    own = set()
    try:
        with open(os.path.join(ROOT, "generate.py"), encoding="utf-8") as fh:
            own = set(ARG_RE.findall(fh.read()))
    except OSError:
        pass
    found = set()
    for name in FLAG_SOURCES:
        try:
            with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
                found |= set(FLAG_RE.findall(fh.read()))
        except OSError:
            pass
    return (found - own) - {"--help"}


def is_optional(flag):
    return flag.startswith(OPTIONAL_PREFIXES)


def check_compat(new_exe, old_exe):
    """เทียบบิลด์ใหม่กับตัวปัจจุบัน — คืน (new_help_bytes, added, removed, missing).

    required = แฟล็กที่โค้ดอ้างถึงและตัวปัจจุบันรองรับจริง (กันสตริงตกค้างในโค้ด);
    missing = required ที่หายไปในตัวใหม่ (ไม่นับตัวที่มี fallback)."""
    new_help = help_bytes(new_exe)
    new_flags = help_flags(new_help)
    if old_exe and os.path.isfile(old_exe):
        try:
            old_flags = help_flags(help_bytes(old_exe))
        except (OSError, subprocess.SubprocessError, RuntimeError):
            old_flags = set()
    else:
        old_flags = set()
    required = code_flags() & old_flags if old_flags else code_flags()
    missing = sorted(f for f in required - new_flags if not is_optional(f))
    added = sorted(new_flags - old_flags) if old_flags else []
    removed = sorted(old_flags - new_flags) if old_flags else []
    return new_help, added, removed, missing


def smoke(exe_env, tag, engine_args=()):
    """เจนจริง sd-turbo 256px 2 steps ลงโฟลเดอร์ชั่วคราว — ผ่านคืน True."""
    gen = os.path.join(ROOT, "generate.py")
    tmp = tempfile.mkdtemp(prefix=f"genjab-smoke-{tag}-")
    out = os.path.join(tmp, "smoke.png")
    env = dict(os.environ)
    env.update(exe_env)
    cmd = [sys.executable, gen, "an orange cat, photo", "--model", "sd-turbo",
           "--steps", "2", "--size", "256", "--seed", "42", "-o", out,
           *engine_args]
    log(f"smoke {tag}: เจนจริง 256px 2 steps...")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                           timeout=600, cwd=ROOT, env=env,
                           creationflags=_popen_flags())
    except subprocess.TimeoutExpired:
        log(f"smoke {tag} ล้มเหลว: เกิน 10 นาที")
        return False
    ok = p.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 1024
    if not ok:
        tail = ((p.stderr or "") + (p.stdout or ""))[-500:]
        log(f"smoke {tag} ล้มเหลว (exit {p.returncode}): {tail}")
    else:
        log(f"smoke {tag} ผ่าน ({os.path.getsize(out)} bytes)")
    shutil.rmtree(tmp, ignore_errors=True)
    return ok


def set_user_env(name, value):
    """ตั้ง user env ถาวรด้วย setx (มีผลกับโปรแกรมที่เปิดใหม่)."""
    p = run(["setx", name, value], timeout=30)
    if p.returncode != 0:
        raise RuntimeError(f"setx {name} ล้มเหลว: {(p.stderr or p.stdout).strip()[:200]}")


def ensure_gitignore(entries):
    try:
        with open(GITIGNORE_PATH, encoding="utf-8") as fh:
            have = set(ln.strip() for ln in fh)
    except OSError:
        have = set()
    if "sdcli-*/" in have:  # glob คลุมทุกบิลด์แล้ว ไม่ต้องเติมรายรุ่น
        have |= {e for e in entries if e.startswith("sdcli-")}
    new = [e for e in entries if e not in have]
    if new:
        with open(GITIGNORE_PATH, "a", encoding="utf-8") as fh:
            for e in new:
                fh.write(e + "\n")


# โฟลเดอร์ engine ที่โค้ดอ้างชื่อตรง (เมนู alt / ROCm หลัก) — prune ห้ามแตะ
PROTECTED_ENGINE_DIRS = frozenset({"sdcli-1106", "sdcli-new", "sdcli-rocm"})


def _env_engine_dirs():
    """ชื่อโฟลเดอร์ engine ที่ env ชี้อยู่ (กำลังใช้จริง) — ห้ามลบเด็ดขาด."""
    out = set()
    for var in ("TEXT2IMAGE_SDCLI", "TEXT2IMAGE_SDCLI_ROCM"):
        p = os.environ.get(var, "")
        if p:
            d = os.path.basename(os.path.dirname(os.path.dirname(p)))
            if d:
                out.add(d)
    return out


def _numbered_engines(pattern):
    """[(N, ชื่อโฟลเดอร์)] ของบิลด์ที่มี bin/sd-cli.exe ครบ — ข้ามโฟลเดอร์เสีย."""
    found = []
    try:
        names = os.listdir(ROOT)
    except OSError:
        return found
    for name in names:
        m = pattern.match(name)
        if not m:
            continue
        if not os.path.isfile(os.path.join(ROOT, name, "bin", "sd-cli.exe")):
            continue
        found.append((int(m.group(1)), name))
    return found


def prune_old_engines():
    """ลบบิลด์ sdcli-N เก่าที่ไม่มีอะไรใช้แล้ว เหลือตัวใหม่สุด + ตัวที่ env ชี้ไว้ถอยกลับ.

    ไม่แตะ: ตัวที่ env ชี้ (กำลังใช้), ตัวใหม่สุดของแต่ละสาย,
    โฟลเดอร์พิเศษที่โค้ดอ้างชื่อ (alt/ROCm หลัก). ลบไม่ลงแค่ข้าม+log ไม่พังทั้งรอบ."""
    keep = _env_engine_dirs()
    removed, freed = [], 0
    for pattern in (DIR_RE, ROCM_DIR_RE):
        cands = [(n, name) for n, name in _numbered_engines(pattern)
                 if name not in PROTECTED_ENGINE_DIRS and name not in keep]
        if not cands:
            continue
        newest = max(n for n, _ in cands)
        for n, name in sorted(cands):
            if n == newest:
                continue
            p = os.path.join(ROOT, name)
            try:
                size = 0
                for dp, _, fs in os.walk(p):
                    for f in fs:
                        try:
                            size += os.path.getsize(os.path.join(dp, f))
                        except OSError:
                            pass
                shutil.rmtree(p)
            except OSError as e:
                log(f"ข้ามลบ {name}: {e}")
                continue
            freed += size
            removed.append(name)
    if removed:
        log(f"ลบบิลด์เก่า: {', '.join(removed)}")
        return (f"ลบบิลด์ sd-cli เก่า {len(removed)} โฟลเดอร์ "
                f"ได้ที่คืน ~{freed // 1024 // 1024}MB")
    return "บิลด์เก่าไม่มีอะไรให้ลบ"


def _pid_alive(pid):
    """โปรเซส pid ยังรันอยู่ไหม — เช็กไม่ได้ถือว่ายังอยู่ (ปลอดภัยไว้ก่อน)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.GetLastError() == 5  # ACCESS_DENIED = มีอยู่แต่เปิดไม่ได้
        try:
            code = ctypes.c_ulong()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def acquire_lock(path=None):
    """จองสิทธิ์รันคนเดียว — คืน True ถ้าได้, False ถ้ามีรอบอื่นรันอยู่.

    ล็อกที่โปรเซสเจ้าของตายแล้วหรือเก่าเกิน LOCK_STALE_SECS ยึดคืนได้."""
    path = path or LOCK_PATH
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                with open(path, encoding="utf-8") as fh:
                    pid = int(fh.read().strip() or 0)
                age = time.time() - os.path.getmtime(path)
            except (OSError, ValueError):
                pid, age = 0, LOCK_STALE_SECS + 1
            if pid == os.getpid() or (_pid_alive(pid) and age < LOCK_STALE_SECS):
                return False
            try:
                os.remove(path)
            except OSError:
                return False
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
        return True
    return False


def release_lock(path=None):
    try:
        os.remove(path or LOCK_PATH)
    except OSError:
        pass


def load_failed():
    """บิลด์ที่เคยไม่ผ่าน {"vulkan-1300": ครั้ง} — ไฟล์ไม่มี/พังคืน {}."""
    try:
        with open(FAILED_PATH, encoding="utf-8") as fh:
            d = json.load(fh)
        return {k: int(v) for k, v in d.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def mark_failed(kind, n):
    """นับครั้งที่บิลด์นี้ไม่ผ่าน (เก็บเฉพาะรุ่นล่าสุดของแต่ละช่อง) — คืนจำนวนครั้ง."""
    d = load_failed()
    key = f"{kind}-{n}"
    tries = d.get(key, 0) + 1
    d = {k: v for k, v in d.items() if not k.startswith(kind + "-")}
    d[key] = tries
    try:
        with open(FAILED_PATH, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
    except OSError:
        pass
    return tries


def update_channel(kind, n, *args):
    """อัปเดตบิลด์ช่องเดียว — ไม่ผ่านต้องลบโฟลเดอร์ที่แตกไว้ ไม่งั้นรอบหน้านับว่า "ล่าสุดแล้ว"."""
    if load_failed().get(f"{kind}-{n}", 0) >= MAX_BUILD_TRIES:
        return (f"ข้าม {kind} master-{n}: ไม่ผ่านมาแล้ว {MAX_BUILD_TRIES} ครั้ง รอรุ่นถัดไป "
                "(ลบ update_failed.json ถ้าอยากลองใหม่)")
    try:
        return _update_channel(kind, n, *args)
    except Exception:
        name = f"sdcli-{n}" if kind == "vulkan" else f"sdcli-rocm-{n}"
        staged = os.path.join(ROOT, name)
        if os.path.isdir(staged):  # แตกไฟล์แล้วแต่ไม่ผ่าน (โหลดไม่สำเร็จไม่นับ)
            shutil.rmtree(staged, ignore_errors=True)
            mark_failed(kind, n)
        raise


def _update_channel(kind, n, asset, old_exe, env_name, stage_fn, engine_args,
                    check_only, skip_smoke, no_switch):
    """โหลด → แตก → ตรวจ → สลับ ของช่องเดียว (vulkan/rocm) — คืนข้อความสรุป."""
    label = {"vulkan": "Vulkan", "rocm": "ROCm"}[kind]
    if check_only:
        return f"มีบิลด์ {label} ใหม่ master-{n} (--check ไม่โหลดให้)"
    tmpzip = os.path.join(tempfile.gettempdir(), f"genjab-{kind}-{n}.zip")
    if os.path.isfile(tmpzip):
        os.remove(tmpzip)
    log(f"โหลด {label} master-{n} ({asset.get('size', 0) // 1024 // 1024}MB)...")
    size = asset.get("size", 0)
    if size:  # ไม่รู้ขนาดไฟล์ข้ามการเช็ก (เซิร์ฟเวอร์เก่าไม่ส่ง size)
        check_free_space(tempfile.gettempdir(), size + DOWNLOAD_SLACK_BYTES, "ไดรฟ์ temp")
        check_free_space(ROOT, size * 2 + DOWNLOAD_SLACK_BYTES, "ไดรฟ์ GenJab")
    download_asset(asset, tmpzip)
    log(f"แตกไฟล์ {label} master-{n}...")
    new_exe = stage_fn(n, tmpzip)
    new_help, added, removed, missing = check_compat(new_exe, old_exe)
    log(f"{label} master-{n}: แฟล็กเพิ่ม {len(added)} ตัด {len(removed)}"
        + (f" (ตัด: {', '.join(removed[:8])})" if removed else ""))
    if missing:
        raise RuntimeError(f"{label} master-{n} ขาดแฟล็กที่ GenJab ใช้: "
                           f"{', '.join(missing[:10])} — ไม่สลับให้")
    if not skip_smoke and not smoke({env_name: new_exe}, f"{kind}-{n}", engine_args):
        raise RuntimeError(f"smoke {label} master-{n} ไม่ผ่าน — ไม่สลับให้ (ของเก่ายังอยู่)")
    if no_switch:
        return f"เตรียม {label} master-{n} แล้ว (--no-switch ยังไม่สลับ env)"
    old = os.environ.get(env_name, "")
    set_user_env(env_name, new_exe)
    if kind == "vulkan":  # ธรรมเนียมเดิม: help txt ตามบิลด์ vulkan ตัวหลัก
        with open(HELP_PATH, "wb") as fh:
            fh.write(portable_help(new_help))
    prev_tag = os.path.basename(os.path.dirname(os.path.dirname(old))) if old else "?"
    new_tag = f"sdcli-{n}" if kind == "vulkan" else f"sdcli-rocm-{n}"
    log(f"สลับ {env_name}: {prev_tag} → {new_tag}")
    return f"อัป {label} เป็น master-{n} แล้ว"


def _env_behind(env_name, pattern, newest):
    """env ยังชี้บิลด์เก่ากว่าตัวใหม่สุดในเครื่องไหม — คืนข้อความเตือนต่อท้าย (ไม่ใช่คืนสตริงว่าง)."""
    p = os.environ.get(env_name, "")
    m = pattern.match(os.path.basename(os.path.dirname(os.path.dirname(p)))) if p else None
    if m and int(m.group(1)) < newest:
        return (f" แต่ยังใช้ master-{m.group(1)} อยู่ — ตัวใหม่อาจเคยไม่ผ่านทดสอบ "
                "ลบโฟลเดอร์ตัวใหม่แล้วรันใหม่เพื่อลองอีกครั้ง")
    return ""


def sdcli_update(check_only=False, skip_smoke=False, no_switch=False, no_prune=False):
    """เช็ก + อัปบิลด์ sd-cli ทั้ง 2 ช่อง (ถ้าเครื่องใช้) — คืน list ข้อความสรุป."""
    use_rocm = bool(os.environ.get("TEXT2IMAGE_SDCLI_ROCM")
                    or local_versions(ROCM_DIR_RE)
                    or os.path.isfile(os.path.join(ROOT, "sdcli-rocm", "bin", "sd-cli.exe")))
    local_vk = local_versions(DIR_RE)
    local_rc = local_versions(ROCM_DIR_RE)
    log(f"บิลด์ในเครื่อง: vulkan {local_vk or '-'} / rocm {local_rc or '-'}"
        + ("" if use_rocm else " (ไม่ใช้ rocm)"))
    rel = pick_release(fetch_releases(), use_rocm)
    if rel is None:
        return ["ข้าม sd-cli: ไม่เจอ release ที่มี asset ครบ"]
    n, _sha, assets = rel
    log(f"release ล่าสุด: master-{n}")
    ensure_gitignore(["update.log", "update_failed.json", "update.lock"])
    out, errors = [], []

    def channel(*args):  # ช่องหนึ่งพังต้องไม่ขวางอีกช่อง
        try:
            out.append(update_channel(*args))
        except Exception as e:  # noqa: BLE001
            errors.append(str(e))
            log(f"{args[0]} master-{args[1]} ล้มเหลว: {e}")

    if n <= local_vk:
        out.append(f"บิลด์ Vulkan ล่าสุดแล้ว (master-{local_vk})"
                   + _env_behind("TEXT2IMAGE_SDCLI", DIR_RE, local_vk))
    else:
        ensure_gitignore([f"sdcli-{n}/"])
        channel("vulkan", n, assets["vulkan"], os.environ.get("TEXT2IMAGE_SDCLI", ""),
                "TEXT2IMAGE_SDCLI", stage_vulkan, (), check_only, skip_smoke, no_switch)
    if use_rocm:
        if n <= local_rc:
            out.append(f"บิลด์ ROCm ล่าสุดแล้ว (master-{local_rc})"
                       + _env_behind("TEXT2IMAGE_SDCLI_ROCM", ROCM_DIR_RE, local_rc))
        else:
            ensure_gitignore([f"sdcli-rocm-{n}/"])
            channel("rocm", n, assets["rocm"], os.environ.get("TEXT2IMAGE_SDCLI_ROCM", ""),
                    "TEXT2IMAGE_SDCLI_ROCM", stage_rocm, ("--engine", "rocm"),
                    check_only, skip_smoke, no_switch)
    if errors:
        raise RuntimeError("; ".join(errors + out))
    if not check_only and not no_switch and not no_prune:
        try:
            _prune_msg = prune_old_engines()
        except Exception as e:  # noqa: BLE001 - ลบไม่ได้ห้ามพังรอบอัปเดต
            _prune_msg = f"ลบของเก่าล้มเหลว: {e}"
        out.append(_prune_msg)  # main() log ให้เองแล้ว — ไม่ log ซ้ำที่นี่
    return out


def main(argv=None):
    os.chdir(ROOT)
    rotate_log()
    ap = argparse.ArgumentParser(description="เช็ก + ติดตั้งอัพเดต GenJab อัตโนมัติ")
    ap.add_argument("--check", action="store_true", help="ดูอย่างเดียว ไม่เปลี่ยนอะไร")
    ap.add_argument("--git-only", action="store_true", help="อัปโค้ดอย่างเดียว")
    ap.add_argument("--sdcli-only", action="store_true", help="อัปบิลด์ sd-cli อย่างเดียว")
    ap.add_argument("--skip-smoke", action="store_true", help="ข้ามเจนทดสอบ")
    ap.add_argument("--no-switch", action="store_true", help="ไม่สลับ env")
    ap.add_argument("--no-prune", action="store_true", help="เก็บ build เก่าไว้ทั้งหมด")
    args = ap.parse_args(argv)
    if not args.check and not acquire_lock():
        log("มีรอบอัปเดตอื่นรันอยู่ — ข้ามรอบนี้")
        return 0
    try:
        return _run(args)
    finally:
        if not args.check:
            release_lock()


def _run(args):
    log("=== เริ่มเช็กอัพเดต ===")
    summaries, failed = [], False
    do_git = not args.sdcli_only
    do_sdcli = not args.git_only
    if do_git:
        try:
            summaries.append(git_update(args.check))
        except Exception as e:  # noqa: BLE001 — รอบบูตห้าม traceback หลุด
            failed = True
            summaries.append(f"git ล้มเหลว: {e}")
        log(summaries[-1])
    if do_sdcli:
        try:
            for s in sdcli_update(args.check, args.skip_smoke, args.no_switch, args.no_prune):
                summaries.append(s)
                log(s)
        except Exception as e:  # noqa: BLE001 — รอบบูตห้าม traceback หลุด
            failed = True
            summaries.append(f"sd-cli ล้มเหลว: {e}")
            log(summaries[-1])
    changed = any(s.startswith(("อัป", "มีบิลด์", "มีโค้ด", "เตรียม")) for s in summaries)
    if changed or failed:
        notify("GenJab อัปเดต" + ("ล้มเหลว" if failed else "แล้ว"),
               "; ".join(summaries)[:240] or "ดู update.log")
    log("=== จบรอบ (มีอะไรเปลี่ยน: %s, ล้มเหลว: %s) ===" % (changed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
