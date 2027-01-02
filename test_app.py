"""เทส logic ที่เก็บรูปของ app.py (ไม่ต้องเปิด GUI) — รันด้วย `python test_app.py`."""
import contextlib
import os
import tempfile

import gpu_lock
from app import LOCAL_OUT_DIR, NAS_OUT_DIR, OUT_DIR, load_out_dir, next_path, save_out_dir


gpu_lock.LOCK.path = os.path.join(tempfile.mkdtemp(prefix="genjab-app-test-"), "gpu.lock")


def test_gpu_job_waits_and_cancels():
    """งานในแอปรอเว็บเจนเสร็จก่อน, ยกเลิกระหว่างรอไม่เริ่มงาน."""
    import threading
    import types
    import app
    ran, calls = [], []
    job = app.gpu_job(lambda self: ran.append(1))
    ns = types.SimpleNamespace(cancel_event=threading.Event(), after=lambda ms, fn, *a: calls.append((fn, a)),
                               _gpu_waiting="wait", _gpu_ready="ready", show_cancelled="cancelled")
    web = gpu_lock.GpuLock(gpu_lock.LOCK.path)

    def start():
        t = threading.Thread(target=job, args=(ns,))
        t.start()
        t.join(1.2)
        assert t.is_alive() and not ran
        return t
    with web.hold("หน้าเว็บ"):
        t = start()
        assert calls == [("wait", ({"who": "หน้าเว็บ", "detail": ""},))], calls
        ns.cancel_event.set()
        t.join(5)
        assert not ran and calls[-1][0] == "cancelled", calls
        ns.cancel_event.clear()
        t = start()
    t.join(5)
    assert ran == [1] and calls[-1][0] == "ready", calls


def test_next_path_empty_dir():
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)  # ตัวนับเลขอยู่ใน cwd — แยกสภาพทุกเทส
        try:
            assert next_path(td) == os.path.join(td, "pic001.png")
        finally:
            os.chdir(cwd)


def test_next_path_skips_existing():
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            for name in ("pic001.png", "pic002.png", "notes.txt"):
                open(os.path.join(td, name), "w").close()
            assert next_path(td) == os.path.join(td, "pic003.png")
        finally:
            os.chdir(cwd)


def test_default_out_dir():
    assert OUT_DIR == NAS_OUT_DIR


def _in_tmp_cwd(td):
    cwd = os.getcwd()
    os.chdir(td)
    return cwd


@contextlib.contextmanager
def _nas_reachable(reachable):
    """จำลองว่าเข้า NAS ได้/ไม่ได้ เทสต์จะได้ผลเหมือนกันทุกเครื่อง."""
    import appcore
    real_isdir = os.path.isdir

    def fake_isdir(p):
        if os.path.normpath(p) == os.path.normpath(appcore.NAS_OUT_DIR):
            return reachable
        return real_isdir(p)
    os.path.isdir = fake_isdir
    try:
        yield
    finally:
        os.path.isdir = real_isdir


def test_out_dir_persists():
    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "pics")
        os.makedirs(target)
        cwd = _in_tmp_cwd(td)
        try:
            with _nas_reachable(False):
                assert load_out_dir() == LOCAL_OUT_DIR  # ยังไม่เคยเลือก
                save_out_dir(target)
                assert load_out_dir() == os.path.normpath(target)
        finally:
            os.chdir(cwd)


def test_out_dir_defaults_to_nas_when_reachable():
    import appcore
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            with _nas_reachable(True):
                assert load_out_dir() == os.path.normpath(appcore.NAS_OUT_DIR)
        finally:
            os.chdir(cwd)


def test_out_dir_falls_back():
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            with _nas_reachable(False):
                save_out_dir(os.path.join(td, "deleted"))  # โฟลเดอร์ไม่อยู่แล้ว
                assert load_out_dir() == LOCAL_OUT_DIR
                with open("settings.json", "w", encoding="utf-8") as f:
                    f.write("{broken")
                assert load_out_dir() == LOCAL_OUT_DIR  # ไฟล์พัง
        finally:
            os.chdir(cwd)


def test_sysmon_sample_shape():
    from sysmon import SysMon
    m = SysMon()
    try:
        for _ in range(2):
            s = m.sample()
            assert set(s) == {"cpu", "ram", "gpu", "ram_used_mb", "ram_total_mb",
                              "vram_used_mb", "vram_total_mb"}, set(s)
            for k in ("cpu", "ram", "gpu"):
                assert s[k] is None or 0 <= s[k] <= 100, (k, s[k])
            for k in ("ram_used_mb", "ram_total_mb", "vram_used_mb", "vram_total_mb"):
                assert s[k] is None or s[k] >= 0, (k, s[k])
            if s["vram_used_mb"] is not None and s["vram_total_mb"] is not None:
                assert s["vram_used_mb"] <= s["vram_total_mb"], s
    finally:
        m.close()
        m.close()  # ปิดซ้ำต้องไม่พัง


def test_fit_size():
    from app import fit_size
    assert fit_size(512, 512, 560, 560) == (560, 560)
    assert fit_size(384, 512, 700, 500) == (375, 500)
    assert fit_size(1024, 320, 700, 500) == (700, 218)
    assert fit_size(10, 10, 5, 500) == (5, 5)
    w, h = fit_size(100, 200, 1000, 1000)
    assert (w, h) == (500, 1000) and w >= 1 and h >= 1


def test_ctk_image_size():
    from app import ctk_image_size
    # สเกล 100% = เท่า fit เดิม
    assert ctk_image_size(512, 512, 560, 560) == (560, 560)
    assert ctk_image_size(512, 512, 560, 560, 1.0) == (560, 560)
    # จอ 150%: กล่อง physical 600 → logical 400 คูณสเกลกลับต้องไม่ล้นกล่อง
    w, h = ctk_image_size(512, 512, 600, 600, 1.5)
    assert (w, h) == (400, 400)
    assert w * 1.5 <= 600 and h * 1.5 <= 600
    # รูปแนวตั้งบนจอ 125% คูณสเกลกลับต้องไม่ล้นกล่อง
    w, h = ctk_image_size(384, 512, 700, 500, 1.25)
    assert (w, h) == (300, 400)
    assert w * 1.25 <= 700 and h * 1.25 <= 500
    # สเกลพัง → fallback 1.0 ไม่ error
    assert ctk_image_size(512, 512, 560, 560, 0) == (560, 560)
    assert ctk_image_size(512, 512, 560, 560, None) == (560, 560)


def test_next_paths_reserves_ahead():
    import tempfile
    from app import next_path, next_paths
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            assert next_paths(td, 4) == [os.path.join(td, f"pic{i:03d}.png") for i in (1, 2, 3, 4)]
            open(os.path.join(td, "pic001.png"), "w").close()
            open(os.path.join(td, "pic003.png"), "w").close()
            # เลขเดินหน้าอย่างเดียว ไม่ย้อนใช้เลขเก่า (ย้าย/ลบรูปไปแล้วชื่อรอบหลังไม่ซ้ำ)
            assert next_paths(td, 3) == [os.path.join(td, f"pic{i:03d}.png") for i in (5, 6, 7)]
            assert next_path(td) == os.path.join(td, "pic008.png")
        finally:
            os.chdir(cwd)


def test_next_paths_no_reuse_after_delete():
    """เคสที่ user เจอ: จองเลขไปแล้ว ย้ายรูปออก+ลบต้นฉบับ เจนรอบหลังเลขต้องไม่ซ้ำเดิม."""
    import tempfile
    from app import next_path, next_paths
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            first = next_paths(td, 2)
            assert [os.path.basename(p) for p in first] == ["pic001.png", "pic002.png"]
            for p in first:  # จำลองเจนเสร็จแล้วย้ายออก + ลบต้นฉบับ
                open(p, "w").close()
            for p in first:
                os.remove(p)
            assert next_path(td) == os.path.join(td, "pic003.png")
            assert next_path(td) == os.path.join(td, "pic004.png")
        finally:
            os.chdir(cwd)


def test_next_paths_seeds_from_existing():
    """ครั้งแรก/ไฟล์จำหาย — ตั้งต้นจากเลขมากสุดที่มีอยู่ ไม่ทับไฟล์เดิม."""
    import tempfile
    from app import next_path
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            open(os.path.join(td, "pic005.png"), "w").close()
            open(os.path.join(td, "notes.txt"), "w").close()
            assert next_path(td) == os.path.join(td, "pic006.png")
        finally:
            os.chdir(cwd)


def test_next_paths_corrupt_seq():
    """ไฟล์จำพัง — ถอยไปนับจากไฟล์จริงแทน ไม่ล้ม."""
    import tempfile
    from app import next_path
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            with open("genjab_seq.json", "w", encoding="utf-8") as f:
                f.write("{broken")
            assert next_path(td) == os.path.join(td, "pic001.png")
            with open("genjab_seq.json", "w", encoding="utf-8") as f:
                f.write('{"pic.png": -3, "x": "a"}')
            assert next_path(td) == os.path.join(td, "pic001.png")
        finally:
            os.chdir(cwd)


def test_load_gallery_thumbs():
    from PIL import Image
    from app import GALLERY_LIMIT, load_gallery_thumbs
    assert GALLERY_LIMIT == 40
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p1 = os.path.join(td, "a.png")
        p2 = os.path.join(td, "b.png")
        Image.new("RGB", (200, 100)).save(p1)
        Image.new("RGB", (100, 300)).save(p2)
        with open(os.path.join(td, "broken.png"), "w") as f:
            f.write("not an image")
        out = load_gallery_thumbs([p1, p2, os.path.join(td, "broken.png"),
                                   os.path.join(td, "missing.png")])
        assert [p for p, _ in out] == [p1, p2]
        for _, t in out:
            assert t.mode == "RGB" and max(t.size) <= 84, t.size
        assert out[0][1].size == (84, 42)
        assert out[1][1].size == (28, 84)
        assert load_gallery_thumbs([]) == []


def test_remove_bg_flow():
    """ปุ่มตัดพื้นหลัง: เซฟ _nobg.png โปร่งใส+ค่าเดิม, ยกเลิกแล้วไม่เซฟ, โชว์ไม่เห็นพื้นเดิม."""
    import tempfile
    import threading
    import types
    import bg_remove
    from PIL import Image
    from app import App
    from appcore import flatten_alpha, load_gallery_thumbs, read_params, save_png
    old = bg_remove.remove_bg
    cut = Image.new("RGBA", (8, 8), (255, 0, 0, 0))
    bg_remove.remove_bg = lambda src: cut
    try:
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "pic001.png")
            save_png(Image.new("RGB", (8, 8), (255, 0, 0)), src, {"prompt": "cat"})
            got = []
            ns = types.SimpleNamespace(out_dir=td, after=lambda ms, fn, *a: got.append((fn, a)),
                                       show_remove_bg_result="done", show_cancelled="cancel",
                                       show_error="error")
            App.work_remove_bg(ns, src, threading.Event())
            out = os.path.join(td, "pic001_nobg.png")
            assert got[0][0] == "done" and got[0][1][1] == out, got
            with Image.open(out) as im:
                assert im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0
                assert flatten_alpha(im).getpixel((0, 0)) == (72, 72, 72)
            assert load_gallery_thumbs([out])[0][1].getpixel((0, 0)) == (72, 72, 72)
            assert read_params(out)["prompt"] == "cat"
            ev = threading.Event()
            ev.set()
            App.work_remove_bg(ns, src, ev)
            assert got[1][0] == "cancel" and len(os.listdir(td)) == 2, got
    finally:
        bg_remove.remove_bg = old


def test_load_gallery_thumbs_cache_and_order():
    """รูปที่ไม่เปลี่ยนใช้ภาพย่อเดิม (ไม่เปิดไฟล์ซ้ำ), ไฟล์ที่ถูกเขียนทับต้องย่อใหม่, ลำดับตาม paths."""
    import tempfile
    from PIL import Image
    from appcore import load_gallery_thumbs
    with tempfile.TemporaryDirectory() as td:
        paths = []
        for i in range(12):
            p = os.path.join(td, f"g{i:02d}.png")
            Image.new("RGB", (100 + i * 10, 50), (i * 20, 0, 0)).save(p)
            paths.append(p)
        first = load_gallery_thumbs(paths)
        assert [p for p, _ in first] == paths
        again = load_gallery_thumbs(paths)
        assert all(a[1] is b[1] for a, b in zip(first, again))  # จาก cache
        Image.new("RGB", (40, 80), (0, 255, 0)).save(paths[3])
        st = os.stat(paths[3])
        os.utime(paths[3], ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        third = load_gallery_thumbs(paths)
        assert third[3][1] is not first[3][1]
        assert third[3][1].size == (40, 80), third[3][1].size  # รูปเล็กกว่า 84 ไม่ขยาย
        assert third[0][1] is first[0][1]


def test_next_vid_paths():
    import tempfile
    from app import next_vid_path, next_vid_paths
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            assert next_vid_paths(td, 2) == [os.path.join(td, f"vid{i:03d}.webm") for i in (1, 2)]
            open(os.path.join(td, "vid001.webm"), "w").close()
            open(os.path.join(td, "pic001.png"), "w").close()  # ชื่อรูปไม่ชนชื่อวิดีโอ
            assert next_vid_path(td) == os.path.join(td, "vid003.webm")
            os.remove(os.path.join(td, "vid001.webm"))  # ลบแล้วยังไม่วนกลับ
            assert next_vid_path(td) == os.path.join(td, "vid004.webm")
        finally:
            os.chdir(cwd)


def test_app_video_wired():
    import generate
    import app
    assert app.txt2vid is generate.txt2vid
    assert set(generate.VIDEO_MODELS) <= set(app.MODEL_IDS.values())
    for mid in generate.VIDEO_MODELS:
        assert app.MODEL_SIZES[mid][0] in ("256", "480")


def test_apply_out_dir():
    import tempfile
    import types
    from app import App
    calls = []

    class Stub:
        def __init__(self, text=""):
            self.text = text
        def configure(self, text=""):
            self.text = text
        def get(self):
            return self.text
        def delete(self, a, b=None):
            self.text = ""

    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "pics")
        os.makedirs(target)
        cwd = _in_tmp_cwd(td)
        try:
            self = types.SimpleNamespace(
                out_dir=".", out_label=Stub(), status=Stub(),
                out_entry=Stub(target),
                refresh_gallery=lambda: calls.append("refresh"))
            self.apply_out_dir = types.MethodType(App.apply_out_dir, self)
            from app import load_out_dir
            assert App.apply_out_dir(self, target) is True
            assert self.out_dir == os.path.normpath(target)
            assert load_out_dir() == os.path.normpath(target)
            assert calls == ["refresh"]
            App.on_use_typed_dir(self)
            assert self.out_entry.text == ""
            assert App.apply_out_dir(self, os.path.join(td, "nope")) is False
            assert self.out_dir == os.path.normpath(target)  # ค่าเดิมไม่เปลี่ยน
            self.out_entry.text = ""
            App.on_use_typed_dir(self)
            assert "วาง path" in self.status.text
        finally:
            os.chdir(cwd)


def test_model_menu_consistent():
    from app import MODEL_IDS, MODEL_SIZES
    assert set(MODEL_IDS.values()) == set(MODEL_SIZES), (MODEL_IDS, MODEL_SIZES)
    assert "qwen21" in MODEL_IDS.values()
    assert MODEL_SIZES["qwen21"] == ["512", "768", "1024"]


def test_app_batch_wired():
    import generate
    import app
    assert app.txt2img_batch is generate.txt2img_batch
    assert app.txt2img is generate.txt2img


FULL_SETTINGS = {"prompt": "a cat astronaut", "negative": "blurry",
                 "model": "anima-turbo", "size": "1024", "ratio": "9:16",
                 "count": "4", "lora": "some-lora", "lora_strength": 0.8,
                 "steps": 8, "cfg": 1.5, "seed": "123", "out_dir": "",
                 "mode": "แปลงรูป", "init_img": "C:/tmp/in.png",
                 "style": "สงกรานต์", "strength": 0.6,
                 "keep_face": True, "face_strength": 0.7, "upscaler": "RealESRGAN_x4plus", "extend_secs": "5",
                 "engine": "alt", "engine3d": "meshy",
                 "keep_model": False, "translate_local": False, "npu_translate": False,
                 "hires": True, "gpu": "second"}


def test_settings_roundtrip():
    from app import load_settings, save_settings
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            save_settings(dict(FULL_SETTINGS))
            assert load_settings() == FULL_SETTINGS
        finally:
            os.chdir(cwd)


def test_normalize_settings_falls_back():
    from app import DEFAULT_ENGINE, default_settings, normalize_settings
    d = default_settings()
    assert normalize_settings(None) == d  # ไฟล์พัง/ไม่ใช่ dict
    assert normalize_settings("oops") == d
    bad = {"prompt": 123, "negative": None, "model": "nope", "size": "9999",
           "ratio": "2:3", "count": "9", "lora": 7, "lora_strength": 99,
           "steps": -5, "cfg": 0.0, "seed": 0, "out_dir": 5,
           "mode": "ลบรูป", "init_img": 5, "style": "ไม่มี", "strength": 99,
           "keep_face": "yes", "face_strength": 5, "engine": "nope", "engine3d": "nope"}
    got = normalize_settings(bad)
    assert got["prompt"] == "123" and got["negative"] == "None"
    assert got["model"] == "sd-turbo" and got["size"] == "512"
    assert got["ratio"] == "1:1" and got["count"] == "1"
    assert got["lora"] == "7"
    assert got["lora_strength"] == 2.0 and got["steps"] == 1
    assert got["cfg"] == 1.0 and got["seed"] == "0"
    assert got["out_dir"] == "5"
    assert got["mode"] == "เจนรูป" and got["init_img"] == "5"
    assert got["style"] == "(ไม่ใช้สไตล์)" and got["strength"] == 0.95
    assert got["keep_face"] is False and got["face_strength"] == 1.0
    assert got["engine"] == DEFAULT_ENGINE
    assert normalize_settings({"engine": "alt"})["engine"] == "alt"
    # keep_model: ไม่เคยจำ/ค่าพัง = เปิด (ค่าเริ่มต้น), ปิดเฉพาะ False จริง ๆ
    assert normalize_settings({})["keep_model"] is True
    assert normalize_settings({"keep_model": "no"})["keep_model"] is True
    assert normalize_settings({"keep_model": False})["keep_model"] is False
    assert normalize_settings({})["translate_local"] is True
    assert normalize_settings({"translate_local": False})["translate_local"] is False
    assert normalize_settings({})["npu_translate"] is False
    assert normalize_settings({"npu_translate": True})["npu_translate"] is True
    # size ต้องอยู่ในรายการของโมเดลนั้น
    assert normalize_settings({"model": "sdxl-turbo", "size": "256"})["size"] == "512"
    assert normalize_settings({"model": "sdxl-turbo", "size": "768"})["size"] == "768"
    # ทุกโมเดล: ค่าพังต้องได้ขนาดที่โมเดลนั้นมีจริง (Iris/วิดีโอไม่มี 512)
    from appcore import MODEL_IDS, MODEL_SIZES
    for mid in MODEL_IDS.values():
        assert normalize_settings({"model": mid, "size": "9999"})["size"] in MODEL_SIZES[mid], mid
    assert normalize_settings({"model": "iris-turbo", "size": "512"})["size"] == "1024"


def test_save_out_dir_merges():
    from app import load_settings, save_out_dir, save_settings
    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "pics")
        os.makedirs(target)
        cwd = _in_tmp_cwd(td)
        try:
            save_settings(dict(FULL_SETTINGS))
            save_out_dir(target)
            got = load_settings()
            assert got["out_dir"] == target
            assert got["prompt"] == FULL_SETTINGS["prompt"]  # ค่าอื่นต้องไม่หาย
            assert got["steps"] == FULL_SETTINGS["steps"]
        finally:
            os.chdir(cwd)


def test_collect_settings_maps_widgets():
    import types
    from app import App, engine_label

    class Get:
        def __init__(self, v):
            self.v = v
        def get(self, *a):
            return self.v

    self = types.SimpleNamespace(
        prompt=Get("a cat "), negative=Get(" blurry "),
        model=Get("Anima Turbo (สวย ~45 วิ)"), size=Get("1024"),
        ratio=Get("9:16"), count=Get("4"), lora=Get("some-lora"),
        lora_strength=Get(0.8), steps=Get(8.0), cfg=Get(1.0),
        seed=Get(" 123 "), out_dir="mydir", mode_btn=Get("แปลงรูป"),
        style=Get("สงกรานต์"), strength=Get(0.6), init_img_path="C:/tmp/in.png",
        keep_face=Get(1), face_strength=Get(0.7),
        upscaler_menu=Get("RealESRGAN_x4plus"), extend_secs=Get("5"),
        engine=Get(engine_label("amuse")), engine3d_menu=Get("Meshy API (เสีย credits)"),
        keep_model=Get(1), translate_local=Get(0), npu_translate=Get(1), hires=Get(1), _gpu_mode="dual")
    assert App.collect_settings(self) == {
        "prompt": "a cat", "negative": "blurry", "model": "anima-turbo",
        "size": "1024", "ratio": "9:16", "count": "4", "lora": "some-lora",
        "lora_strength": 0.8, "steps": 8, "cfg": 1.0, "seed": "123",
        "out_dir": "mydir", "mode": "แปลงรูป", "init_img": "C:/tmp/in.png",
        "style": "สงกรานต์", "strength": 0.6,
        "keep_face": True, "face_strength": 0.7, "upscaler": "RealESRGAN_x4plus", "extend_secs": "5",
        "engine": "amuse", "engine3d": "meshy",
        "keep_model": True, "translate_local": False, "npu_translate": True, "hires": True, "gpu": "dual"}


def test_face_img2img_note():
    from app import face_img2img_note
    assert "0.5" in face_img2img_note(0.9)
    assert "0.5" not in face_img2img_note(0.5)  # ไม่ได้ลด ไม่ต้องบอก
    assert "img2img" in face_img2img_note(0.3)


def test_engine_labels_roundtrip():
    from app import DEFAULT_ENGINE, engine_id, engine_label
    assert engine_id(engine_label("amuse")) == "amuse"
    assert engine_id(engine_label("alt")) == "alt"
    assert engine_id(engine_label("rocm")) == "rocm"
    assert engine_id("ป้ายมั่ว") == DEFAULT_ENGINE
    assert engine_label("nope") == engine_label(DEFAULT_ENGINE)


def test_show_result_clears_seed():
    import types
    from PIL import Image
    from app import App
    seen = {}

    class W:
        def __init__(self, v="42"):
            self.v = v
            self.cfg = {}
        def delete(self, a, b=None):
            self.v = ""
        def insert(self, i, v):
            self.v = v
        def configure(self, **kw):
            self.cfg.update(kw)

    ns = types.SimpleNamespace(seed=W(), status=W(), current_path=None,
                               progress=W())
    ns.display = lambda img, name: seen.setdefault("display", name)
    ns._gen_done = lambda: seen.setdefault("done", True)
    ns.refresh_gallery = lambda: seen.setdefault("gallery", True)
    ns.progress.stop = lambda: seen.setdefault("stop", True)
    App.show_result(ns, Image.new("RGB", (8, 8)), "out/pic001.png", 123)
    assert ns.seed.v == "", ns.seed.v  # กดเจนครั้งต่อไปต้องสุ่มใหม่ ไม่ใช้ seed เดิม
    assert "seed 123" in ns.status.cfg["text"]
    assert seen.get("display") == "pic001.png" and seen.get("done") is True


def test_restore_settings_applies():
    import types
    from app import DEFAULT_ENGINE, MODEL_SIZES, App, engine_label, save_settings

    class W:
        def __init__(self, v=""):
            self.v = v
            self.cfg = {}
        def get(self, *a):
            return self.v
        def set(self, v):
            self.v = v
        def delete(self, *a):
            self.v = ""
        def insert(self, *a):
            self.v = a[-1] if a else ""
        def pack(self, **kw):
            self.cfg["packed"] = kw
        def pack_forget(self):
            self.cfg["packed"] = None
        def select(self):
            self.cfg["selected"] = True
        def deselect(self):
            self.cfg["selected"] = False
        def configure(self, **kw):
            self.cfg.update(kw)
            if "values" in kw:
                self.values = kw["values"]

    def make_ns():
        ns = types.SimpleNamespace(
            prompt=W(), negative=W(), model=W(), size=W(), ratio=W(),
            count=W(), lora=W(), lora_strength=W(1.0), lora_val=W(),
            steps=W(4), steps_val=W(), cfg=W(1.0), cfg_val=W(), seed=W(),
            mode_btn=W(), convert_frame=W(), control_frame=W(), init_label=W(), style=W(),
            refs_frame=W(), restyle_frame=W(), clip_frame=W(), mask_head=W(), outpaint_btn=W(),
            strength=W(0.6), strength_val=W(), btn=W(), size_label=W(),
            keep_face=W(), face_strength=W(0.6), face_strength_val=W(), extend_secs=W(),
            engine=W(), _engine_labels=[engine_label("amuse"), engine_label("alt")],
            engine3d_menu=W(), _engine3d_labels=["3D ในเครื่อง (ฟรี)", "Meshy API (เสีย credits)"],
            keep_model=W(), translate_local=W(), npu_translate=W(), hires=W(), gpu=W(),
            _lora_names=["(ไม่ใช้)", "my-lora"])
        ns._apply_mode = types.MethodType(App._apply_mode, ns)
        ns._restore_engine3d = types.MethodType(App._restore_engine3d, ns)
        ns._apply_npu_env = types.MethodType(App._apply_npu_env, ns)
        ns._restore_gpu = types.MethodType(App._restore_gpu, ns)
        return ns

    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            init = os.path.join(td, "in.png")
            open(init, "w").close()
            save_settings({"prompt": "p1", "negative": "n1",
                           "model": "anima-turbo", "size": "1024",
                           "ratio": "9:16", "count": "4", "lora": "my-lora",
                           "lora_strength": 0.8, "steps": 8, "cfg": 1.5,
                           "seed": "7", "out_dir": "", "mode": "แปลงรูป",
                           "init_img": init, "style": "สงกรานต์", "strength": 0.7,
                           "keep_face": True, "face_strength": 0.8, "extend_secs": "5",
                           "engine": "alt", "keep_model": False})
            ns = make_ns()
            App._restore_settings(ns)
            assert ns.prompt.v == "p1" and ns.negative.v == "n1"
            assert ns.model.v == "Anima Turbo (สวย ~45 วิ)"
            assert ns.size.values == MODEL_SIZES["anima-turbo"]
            assert ns.size.v == "1024"
            assert ns.ratio.v == "9:16" and ns.count.v == "4"
            assert ns.lora.v == "my-lora"
            assert ns.lora_strength.v == 0.8 and ns.steps.v == 8
            assert ns.cfg.v == 1.5 and ns.seed.v == "7"
            assert ns.mode_btn.v == "แปลงรูป" and ns.style.v == "สงกรานต์"
            assert ns.strength.v == 0.7
            assert ns.strength_val.cfg["text"] == "0.7"
            assert ns.init_label.cfg["text"] == "in.png"
            assert ns.keep_face.cfg["selected"] is True
            assert ns.face_strength.v == 0.8
            assert ns.face_strength_val.cfg["text"] == "0.8"
            assert ns.extend_secs.v == "5"
            assert ns.engine.v == engine_label("alt")
            assert ns.keep_model.cfg["selected"] is False
            assert ns.convert_frame.cfg.get("packed") is not None
            assert ns.btn.cfg["text"] == "แปลงรูป"
            assert ns.steps_val.cfg["text"] == "8"
            assert ns.cfg_val.cfg["text"] == "1.5"
            # LoRA ที่ถูกลบไปแล้ว → กลับเป็น (ไม่ใช้), โมเดลพัง → sd-turbo
            save_settings({"model": "nope", "lora": "gone-lora"})
            ns = make_ns()
            App._restore_settings(ns)
            assert ns.model.v == "SD-Turbo (เร็ว ~4 วิ)"
            assert ns.lora.v == "(ไม่ใช้)"
            assert ns.extend_secs.v == "1"
            assert ns.engine.v == engine_label(DEFAULT_ENGINE)
            assert ns.mode_btn.v == "เจนรูป" and ns.style.v == "(ไม่ใช้สไตล์)"
            assert ns.convert_frame.cfg.get("packed") is None
            assert ns.btn.cfg["text"] == "เจนรูป"
            assert ns.init_label.cfg["text"] == "ยังไม่เลือกรูป"
            assert ns.keep_face.cfg["selected"] is False
            assert ns.face_strength.v == 0.6
        finally:
            os.chdir(cwd)


def test_gpu_menu():
    import types
    from app import App, gpu_label, normalize_settings
    from appcore import default_settings, gen_params, params_to_settings
    old = os.environ.get("GENJAB_BACKEND")
    dual = "diffusion=vulkan0,te=vulkan1"
    try:
        box = {}
        ns = types.SimpleNamespace(
            gpu=types.SimpleNamespace(set=lambda v: box.update(menu=v)),
            status=types.SimpleNamespace(configure=lambda **k: box.update(k)),
            save_current_settings=lambda: box.update(saved=ns._gpu_mode))
        # ไม่เคยเลือก: โชว์ตาม run.bat ไม่แตะ env
        os.environ["GENJAB_BACKEND"] = dual
        App._restore_gpu(ns, normalize_settings({}))
        assert box["menu"] == gpu_label("dual") and ns._gpu_mode == ""
        os.environ["GENJAB_BACKEND"] = "cpu"
        App._restore_gpu(ns, normalize_settings({"gpu": "nope"}))
        assert os.environ["GENJAB_BACKEND"] == "cpu" and "GENJAB_BACKEND" in box["menu"]
        # เคยเลือกไว้: ชนะ run.bat
        os.environ["GENJAB_BACKEND"] = dual
        App._restore_gpu(ns, normalize_settings({"gpu": "single"}))
        assert os.environ["GENJAB_BACKEND"] == "" and box["menu"] == gpu_label("single")
        # เลือกในเมนู: มีผลทันที + จำไว้
        App.on_gpu_change(ns, gpu_label("second"))
        assert os.environ["GENJAB_BACKEND"] == "vulkan1" and box["saved"] == "second"
        # ค่าการ์ดเป็นของเครื่อง ไม่ฝังลงรูป/ไม่ดึงจากรูป
        assert "gpu" not in gen_params({"gpu": "dual"}, 1)
        assert params_to_settings({"gpu": "dual"}, dict(default_settings(), gpu="single"))["gpu"] == "single"
    finally:
        if old is None:
            os.environ.pop("GENJAB_BACKEND", None)
        else:
            os.environ["GENJAB_BACKEND"] = old


def test_log_startup_error():
    from app import log_startup_error
    with tempfile.TemporaryDirectory() as td:
        cwd = _in_tmp_cwd(td)
        try:
            try:
                raise RuntimeError("boom-test")
            except RuntimeError:
                log_startup_error()
            with open("error.log", encoding="utf-8") as f:
                assert "boom-test" in f.read()
        finally:
            os.chdir(cwd)




def test_on_cancel_sets_event():
    import threading
    import types
    from app import App

    class Stub:
        def __init__(self):
            self.text = ""
        def configure(self, text=""):
            self.text = text

    self = types.SimpleNamespace(cancel_event=threading.Event(), status=Stub())
    App.on_cancel(self)
    assert self.cancel_event.is_set()
    assert "ยกเลิก" in self.status.text


def test_work_cancelled_shows_cancelled():
    import types
    import app
    from app import App, GenerationCancelled
    calls = []

    class Stub:
        def __init__(self):
            self.kw = []
        def configure(self, **kw):
            self.kw.append(kw)
        def stop(self):
            calls.append("stop")

    def boom(*a, **k):
        raise GenerationCancelled()

    real = app.txt2img
    app.txt2img = boom
    try:
        status, btn, cancel_btn, progress, animate_btn = Stub(), Stub(), Stub(), Stub(), Stub()
        upscale_btn, restyle_btn = Stub(), Stub()
        self = types.SimpleNamespace(
            out_dir=".", cancel_event=None,
            after=lambda ms, fn, *a: calls.append(fn.__name__),
            status=status, btn=btn, cancel_btn=cancel_btn, progress=progress,
            animate_btn=animate_btn, upscale_btn=upscale_btn, restyle_btn=restyle_btn)
        self.show_cancelled = types.MethodType(App.show_cancelled, self)
        self._gen_done = types.MethodType(App._gen_done, self)
        App.work(self, "p", 4, None, 512, 1.0, "", "sd-turbo")
        assert "show_cancelled" in calls, calls
        self.show_cancelled = types.MethodType(App.show_cancelled, self)
        App.show_cancelled(self)
        assert any("ยกเลิกแล้ว" in d.get("text", "") for d in status.kw), status.kw
        assert {"state": "normal"} in btn.kw, btn.kw
        assert {"state": "disabled"} in cancel_btn.kw, cancel_btn.kw
        assert {"state": "normal"} in animate_btn.kw, animate_btn.kw
        assert self.cancel_event is None
    finally:
        app.txt2img = real


def test_app_img2img_wired():
    import generate
    import app
    assert app.img2img is generate.img2img
    assert app.apply_style is generate.apply_style
    assert app.NO_STYLE == generate.NO_STYLE
    assert set(generate.STYLE_PRESETS) == {"สงกรานต์", "ลอยกระทง", "งานวัด",
                                           "Diwali", "Holi", "คาร์นิวัล"}
    assert (app.MODE_TXT, app.MODE_CONVERT) == ("เจนรูป", "แปลงรูป")
    assert app.IP_ADAPTER_MODELS == ("sdxl-turbo", "sdxl-base")


def test_edit_mode():
    """โหมดแก้รูป: ผ่าน normalize, สลับไปโมเดลที่แก้ได้ แล้วคืนโมเดล/ค่าเดิมตอนออก."""
    import types
    import app
    import generate
    from app import App, model_id, model_label
    from appcore import normalize_settings
    assert app.edit_image is generate.edit_image and app.MODE_EDIT == "แก้รูป"
    assert normalize_settings({"mode": app.MODE_EDIT})["mode"] == app.MODE_EDIT

    class W:
        def __init__(self, v=None):
            self.v = v
            self.cfg = {}
        def set(self, v):
            self.v = v
        def get(self):
            return self.v
        def configure(self, **kw):
            self.cfg.update(kw)

    ns = types.SimpleNamespace(model=W(model_label("sd-turbo")), size=W("256"), steps=W(7), cfg=W(2.5),
                               steps_val=W(), cfg_val=W(), size_label=W(), lora=W("my-lora"), status=W(),
                               refs_label=W(), edit_refs=[], _before_edit=None, _apply_mode=lambda: None)
    ns.on_model_change = lambda c: App.on_model_change(ns, c)
    ns.on_steps = lambda v: App.on_steps(ns, v)
    ns.on_cfg = lambda v: App.on_cfg(ns, v)
    App.on_mode_change(ns, app.MODE_EDIT)
    assert model_id(ns.model.v) == app.EDIT_MODELS[0]
    assert (ns.size.v, ns.lora.v) == ("1024", "(ไม่ใช้)")
    App.on_mode_change(ns, app.MODE_TXT)
    assert model_id(ns.model.v) == "sd-turbo" and ns._before_edit is None
    assert (ns.size.v, ns.steps.v, ns.cfg.v, ns.lora.v) == ("256", 7, 2.5, "my-lora")
    assert ns.steps_val.cfg["text"] == "7"
    App._set_refs(ns, ["a.png", "b.png", "c.png", "d.png"])
    assert ns.edit_refs == ["a.png", "b.png", "c.png"] and "a.png" in ns.refs_label.cfg["text"]
    App._set_refs(ns, [])
    assert ns.edit_refs == [] and ns.refs_label.cfg["text"] == "ไม่ใช้"


def test_app_img2vid_wired():
    import generate
    import app
    assert app.img2vid is generate.img2vid
    assert app.img2vid_extend is generate.img2vid_extend
    assert app.comfy_i2v is generate.comfy_i2v
    assert app.EXTEND_DURATIONS == ("1", "3", "5", "10", "30", "60", "120")
    assert app.fit_video_size is generate.fit_video_size
    assert app.I2V_MODELS == ("wan22-5b", "wan22-14b-comfy")


def test_flow_url():
    from app import FLOW_URL
    assert FLOW_URL == "https://flow.google.com"


def test_copy_to_flow():
    import tempfile
    from app import FLOW_EXPORT_SUBDIR, copy_to_flow
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "pic001.png")
        with open(src, "wb") as f:
            f.write(b"fake-png-bytes")
        dest = copy_to_flow(src, td)
        assert dest == os.path.join(td, FLOW_EXPORT_SUBDIR, "pic001.png")
        with open(dest, "rb") as f:
            assert f.read() == b"fake-png-bytes"
        # ชื่อชน → เติม _2 ไม่เขียนทับของเดิม
        dest2 = copy_to_flow(src, td)
        assert dest2 == os.path.join(td, FLOW_EXPORT_SUBDIR, "pic001_2.png")
        with open(dest, "rb") as f:
            assert f.read() == b"fake-png-bytes"


def test_copy_to_flow_missing_src():
    import tempfile
    from app import copy_to_flow
    with tempfile.TemporaryDirectory() as td:
        for bad in (os.path.join(td, "nope.png"), None, ""):
            try:
                copy_to_flow(bad, td)
            except FileNotFoundError:
                pass
            else:
                raise AssertionError(f"ต้อง raise FileNotFoundError: {bad!r}")


def test_on_export_flow():
    import tempfile
    import types
    import app
    from app import FLOW_URL, App

    class Stub:
        def __init__(self):
            self.text = ""
        def configure(self, text=""):
            self.text = text

    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "pic001.png")
        with open(src, "wb") as f:
            f.write(b"fake-png-bytes")
        opened = []
        real_open = app.webbrowser.open
        app.webbrowser.open = lambda url: opened.append(url)
        try:
            self = types.SimpleNamespace(current_path=src, out_dir=td, status=Stub())
            App.on_export_flow(self)
            assert opened == [FLOW_URL], opened
            assert os.path.isfile(os.path.join(td, "flow", "pic001.png"))
            assert "flow" in self.status.text
            # ไม่มีรูป → ไม่เปิดเบราว์เซอร์
            opened.clear()
            self.current_path = None
            App.on_export_flow(self)
            assert opened == []
            assert "ไม่มีรูป" in self.status.text
        finally:
            app.webbrowser.open = real_open


def test_kinolocal_url():
    from app import KINOLOCAL_URL
    assert KINOLOCAL_URL == "https://kinolocal-studio-559158679915.asia-east1.run.app"


def test_copy_to_kinolocal():
    import tempfile
    from app import KINOLOCAL_EXPORT_SUBDIR, copy_to_kinolocal
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "pic001.png")
        with open(src, "wb") as f:
            f.write(b"fake-png-bytes")
        dest = copy_to_kinolocal(src, td)
        assert dest == os.path.join(td, KINOLOCAL_EXPORT_SUBDIR, "pic001.png")
        with open(dest, "rb") as f:
            assert f.read() == b"fake-png-bytes"
        # ชื่อชน → เติม _2 ไม่เขียนทับของเดิม
        dest2 = copy_to_kinolocal(src, td)
        assert dest2 == os.path.join(td, KINOLOCAL_EXPORT_SUBDIR, "pic001_2.png")
        with open(dest, "rb") as f:
            assert f.read() == b"fake-png-bytes"


def test_copy_to_kinolocal_missing_src():
    import tempfile
    from app import copy_to_kinolocal
    with tempfile.TemporaryDirectory() as td:
        for bad in (os.path.join(td, "nope.png"), None, ""):
            try:
                copy_to_kinolocal(bad, td)
            except FileNotFoundError:
                pass
            else:
                raise AssertionError(f"ต้อง raise FileNotFoundError: {bad!r}")


def test_on_export_kinolocal():
    import tempfile
    import types
    import app
    from app import KINOLOCAL_URL, App

    class Stub:
        def __init__(self):
            self.text = ""
        def configure(self, text=""):
            self.text = text

    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "pic001.png")
        with open(src, "wb") as f:
            f.write(b"fake-png-bytes")
        opened = []
        real_open = app.webbrowser.open
        app.webbrowser.open = lambda url: opened.append(url)
        try:
            self = types.SimpleNamespace(current_path=src, out_dir=td, status=Stub())
            App.on_export_kinolocal(self)
            assert opened == [KINOLOCAL_URL], opened
            assert os.path.isfile(os.path.join(td, "kinolocal", "pic001.png"))
            assert "kinolocal" in self.status.text
            # ไม่มีรูป → ไม่เปิดเบราว์เซอร์
            opened.clear()
            self.current_path = None
            App.on_export_kinolocal(self)
            assert opened == []
            assert "ไม่มีรูป" in self.status.text
        finally:
            app.webbrowser.open = real_open


def test_png_params_roundtrip():
    import tempfile
    from PIL import Image
    from app import gen_params, read_params, save_png
    settings = {"prompt": "ช้างน้อย cute", "negative": "blurry", "model": "sdxl-turbo",
                "steps": 4, "cfg": 1.0, "seed": "", "out_dir": "D:/secret", "count": "4"}
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "pic001.png")
        save_png(Image.new("RGB", (16, 8)), path, gen_params(settings, 123))
        p = read_params(path)
        assert p["prompt"] == "ช้างน้อย cute" and p["seed"] == "123", p
        assert "out_dir" not in p and "count" not in p, p  # ไม่ฝังที่เก็บรูปของเครื่อง
        with Image.open(path) as im:
            assert "Seed: 123" in im.text["parameters"] and "Size: 16x8" in im.text["parameters"]
        plain = os.path.join(td, "plain.png")
        save_png(Image.new("RGB", (4, 4)), plain)
        assert read_params(plain) is None
        assert read_params(os.path.join(td, "nope.png")) is None
        bad = os.path.join(td, "bad.png")
        open(bad, "wb").write(b"not a png")
        assert read_params(bad) is None


def test_params_to_settings_merges_and_validates():
    from app import default_settings, params_to_settings
    cur = dict(default_settings(), out_dir="mine", count="2", prompt="old")
    s = params_to_settings({"prompt": "new", "model": "anima-turbo", "size": "1344",
                            "steps": 999, "seed": "42", "out_dir": "theirs", "count": "4",
                            "junk": 1}, cur)
    assert s["prompt"] == "new" and s["model"] == "anima-turbo" and s["size"] == "1344"
    assert s["steps"] == 60  # ค่าเกินช่วงถูกบีบ
    assert s["seed"] == "42"
    assert s["out_dir"] == "mine" and s["count"] == "2"  # คงค่าของเครื่องนี้
    assert "junk" not in s


def test_unique_path():
    import tempfile
    from app import unique_path
    with tempfile.TemporaryDirectory() as td:
        assert unique_path(td, "a_up.png") == os.path.join(td, "a_up.png")
        open(os.path.join(td, "a_up.png"), "w").close()
        open(os.path.join(td, "a_up_2.png"), "w").close()
        assert unique_path(td, "a_up.png") == os.path.join(td, "a_up_3.png")


def test_model_defaults_consistent():
    from app import MODEL_DEFAULTS, MODEL_IDS, MODEL_SIZES
    assert set(MODEL_DEFAULTS) <= set(MODEL_IDS.values())
    for mid, d in MODEL_DEFAULTS.items():
        assert d["size"] in MODEL_SIZES[mid], (mid, d)
        assert 1 <= d["steps"] <= 60


def test_on_model_change_uses_table():
    import types
    from app import App

    class W:
        def __init__(self, v=None):
            self.v = v
            self.cfg = {}
        def set(self, v):
            self.v = v
        def get(self):
            return self.v
        def configure(self, **kw):
            self.cfg.update(kw)

    ns = types.SimpleNamespace(size=W(), steps=W(), steps_val=W(), cfg=W(3.3), cfg_val=W(),
                               ratio=W("1:1"), frames=W("9"), fps=W("16"), size_label=W(),
                               lora=W("(ไม่ใช้)"), status=W(), _apply_mode=lambda: None)
    App.on_model_change(ns, "Wan2.2 5B (วิดีโอ)")
    assert (ns.steps.v, ns.size.v, ns.cfg.v) == (30, "704", 5.0)
    assert (ns.ratio.v, ns.frames.v, ns.fps.v) == ("16:9", "17", "24")
    assert "วิดีโอ" in ns.size_label.cfg["text"]
    ns.cfg.v = 3.3
    App.on_model_change(ns, "SD-Turbo (เร็ว ~4 วิ)")
    assert (ns.steps.v, ns.size.v) == (4, "512")
    assert ns.cfg.v == 3.3  # โมเดลที่ไม่มีในตารางไม่แตะ CFG (เหมือนเดิม)
    App.on_model_change(ns, "SDXL-Turbo (512px เร็ว)")
    assert ns.size.v == "512"  # Turbo เทรนที่ 512 — 1024 ได้คนซ้ำ/ตัวเพี้ยน
    # LoRA ไม่ตรงรุ่นถูกเอาออกตอนเปลี่ยนโมเดล ตรงรุ่น/ไม่รู้ตระกูลคงไว้
    import app
    real = app.lora_compatible
    app.lora_compatible = lambda lora, model: model.startswith("anima")
    try:
        ns.lora.v = "anima-x"
        App.on_model_change(ns, "Anima Turbo (สวย ~45 วิ)")
        assert ns.lora.v == "anima-x"
        App.on_model_change(ns, "SDXL Base (1024px ละเอียด)")
        assert ns.lora.v == "(ไม่ใช้)" and "anima-x" in ns.status.cfg["text"]
    finally:
        app.lora_compatible = real


def test_on_reuse_params():
    import tempfile
    import types
    from PIL import Image
    from app import App, default_settings, gen_params, save_png

    class Stub:
        def __init__(self):
            self.text = ""
        def configure(self, text=""):
            self.text = text

    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "pic001.png")
        save_png(Image.new("RGB", (8, 8)), path,
                 gen_params(dict(default_settings(), prompt="from image"), 77))
        got = []
        ns = types.SimpleNamespace(current_path=path, status=Stub(),
                                   collect_settings=lambda: dict(default_settings(), out_dir="x"),
                                   _restore_settings=lambda s: got.append(s))
        App.on_reuse_params(ns)
        assert got and got[0]["prompt"] == "from image" and got[0]["seed"] == "77"
        assert got[0]["out_dir"] == "x"
        assert "77" in ns.status.text
        plain = os.path.join(td, "plain.png")
        Image.new("RGB", (8, 8)).save(plain)
        ns.current_path, got[:] = plain, []
        App.on_reuse_params(ns)
        assert got == [] and "ไม่มีค่า" in ns.status.text


def test_comfy_model_in_menu_and_normalized():
    import appcore
    from app import MODEL_DEFAULTS, MODEL_IDS, MODEL_SIZES
    assert MODEL_IDS["Juggernaut XL (ComfyUI)"] == "comfy-juggernaut-xl"
    assert MODEL_SIZES["comfy-juggernaut-xl"][0] == "256"
    s = appcore.normalize_settings({"model": "comfy-juggernaut-xl", "size": "512"})
    assert s["model"] == "comfy-juggernaut-xl" and s["size"] == "512"
    bad = appcore.normalize_settings({"model": "comfy-juggernaut-xl", "size": "2048"})
    assert bad["size"] == "512"
    d = MODEL_DEFAULTS["comfy-sd35-large"]
    assert (d["steps"], d["size"], d["cfg"]) == (20, "1024", 4.5)
    n = MODEL_DEFAULTS["comfy-noobai-xl"]
    assert (n["steps"], n["size"], n["cfg"]) == (24, "512", 4.5)


def test_on_model_change_comfy_strips_lora():
    import types
    import app
    from app import App

    class W:
        def __init__(self, v=None):
            self.v = v
            self.cfg = {}
        def set(self, v):
            self.v = v
        def get(self):
            return self.v
        def configure(self, **kw):
            self.cfg.update(kw)
        def pack(self, **kw):
            pass
        def pack_forget(self):
            pass

    ns = types.SimpleNamespace(size=W(), steps=W(), steps_val=W(), cfg=W(), cfg_val=W(),
                               size_label=W(), lora=W("some-lora"), status=W(),
                               model=W("Juggernaut XL (ComfyUI)"), mode_btn=W("เจนรูป"),
                               convert_frame=W(), btn=W(), _apply_mode=lambda: None)
    real = app.lora_compatible
    app.lora_compatible = lambda lora, model: True
    try:
        App.on_model_change(ns, "Juggernaut XL (ComfyUI)")
    finally:
        app.lora_compatible = real
    assert (ns.steps.v, ns.size.v, ns.cfg.v) == (8, "512", 2.0)
    assert ns.lora.v == "(ไม่ใช้)" and "ComfyUI" in ns.status.cfg["text"]


def test_app_comfy_img2img_wired():
    import generate
    import app
    assert app.comfy_img2img is generate.comfy_img2img
    assert app.comfy_txt2img is generate.comfy_txt2img


def test_on_model_change_comfy_keeps_server_lora():
    import types
    import app
    from app import App

    class W:
        def __init__(self, v=None):
            self.v = v
            self.cfg = {}
        def set(self, v):
            self.v = v
        def get(self):
            return self.v
        def configure(self, **kw):
            self.cfg.update(kw)

    ns = types.SimpleNamespace(size=W(), steps=W(), steps_val=W(), cfg=W(), cfg_val=W(),
                               size_label=W(), lora=W("ganjad-style-sdxl-000002"), status=W(),
                               model=W("Juggernaut XL (ComfyUI)"),
                               _apply_mode=lambda: None)
    real = app.lora_compatible
    app.lora_compatible = lambda lora, model: True
    try:
        App.on_model_change(ns, "Juggernaut XL (ComfyUI)")
    finally:
        app.lora_compatible = real
    assert ns.lora.v == "ganjad-style-sdxl-000002", ns.lora.v
    assert ns.status.cfg.get("text", "") == "" or "ComfyUI" not in ns.status.cfg.get("text", "")


def test_on_model_change_comfy_strips_flux_lora():
    import types
    import app
    from app import App

    class W:
        def __init__(self, v=None):
            self.v = v
            self.cfg = {}
        def set(self, v):
            self.v = v
        def get(self):
            return self.v
        def configure(self, **kw):
            self.cfg.update(kw)

    ns = types.SimpleNamespace(size=W(), steps=W(), steps_val=W(), cfg=W(), cfg_val=W(),
                               size_label=W(), lora=W("flux-ada"), status=W(),
                               model=W("Juggernaut XL (ComfyUI)"),
                               _apply_mode=lambda: None)
    real = app.lora_compatible
    app.lora_compatible = lambda lora, model: True
    try:
        App.on_model_change(ns, "Juggernaut XL (ComfyUI)")
    finally:
        app.lora_compatible = real
    assert ns.lora.v == "(ไม่ใช้)" and "flux-ada" in ns.status.cfg["text"]


def test_mask_helpers():
    from PIL import Image
    from mask_editor import mask_coverage, paint_stroke, tinted, view_scale
    assert view_scale(1800, 1280) == 0.5
    assert view_scale(100, 100) == 1.0  # ไม่ขยายรูปเล็ก
    m = Image.new("L", (100, 100), 0)
    assert mask_coverage(m) == 0
    paint_stroke(m, (0, 50), (100, 50), 10)
    assert m.getpixel((50, 50)) == 255 and m.getpixel((50, 5)) == 0
    assert 0.15 < mask_coverage(m) < 0.3
    paint_stroke(m, (0, 50), (100, 50), 10, value=0)
    assert mask_coverage(m) == 0
    m.paste(255, (0, 0, 50, 100))
    out = tinted(Image.new("RGB", (100, 100), (0, 0, 0)), m)
    assert out.getpixel((10, 10))[0] > 0 and out.getpixel((90, 10)) == (0, 0, 0)


def test_mask_undo_helpers():
    from PIL import Image
    from mask_editor import MODES, MODE_LABELS, apply_select, push_undo
    assert set(MODE_LABELS) == set(MODES)
    st = []
    m = Image.new("L", (8, 8), 0)
    push_undo(st, m)
    assert len(st) == 1 and st[0].tobytes() == m.tobytes()
    m.putpixel((0, 0), 255)
    assert st[0].getpixel((0, 0)) == 0  # เก็บสำเนา ไม่ใช่ตัวจริง
    for _ in range(40):
        push_undo(st, m)
    assert len(st) == 30  # ตัดเก่าสุด
    base = Image.new("L", (8, 8), 0)
    found = Image.new("L", (8, 8), 0)
    found.paste(255, (0, 0, 4, 8))
    assert apply_select(base, found).getpixel((0, 0)) == 255
    assert base.getpixel((0, 0)) == 0  # ไม่แตะต้นฉบับ
    full = Image.new("L", (8, 8), 255)
    assert apply_select(full, found, subtract=True).getpixel((0, 0)) == 0
    assert apply_select(full, found, subtract=True).getpixel((7, 7)) == 255


def test_plan_label():
    from app import plan_label
    assert plan_label({"aspect": "16:9", "expand": 0.25, "position": "right"}) == "16:9 +25% ขวา"
    assert plan_label({"aspect": None, "expand": 0.5, "position": "center"}) == "สัดส่วนเดิม +50% กลาง"


def test_mobilesam_helpers():
    import os
    from PIL import Image
    import mobilesam as msam
    assert msam.ENCODER_FILE.endswith(".onnx") and msam.DECODER_FILE.endswith(".onnx")
    a, s = msam._prep_encoder_input(Image.new("RGB", (512, 256), (1, 2, 3)))
    assert a.shape == (512, 1024, 3) and abs(s - 2.0) < 1e-9
    a2, s2 = msam._prep_encoder_input(Image.new("RGB", (2048, 1024)))
    assert a2.shape == (512, 1024, 3) and abs(s2 - 0.5) < 1e-9
    old = os.environ.get(msam.ENCODER_ENV)
    os.environ[msam.ENCODER_ENV] = os.path.join("nope", "missing.onnx")
    try:
        assert msam.encoder_model() == ""
    finally:
        if old is None:
            os.environ.pop(msam.ENCODER_ENV, None)
        else:
            os.environ[msam.ENCODER_ENV] = old
    assert isinstance(msam.available(), bool)


def test_custom_sdxl_in_menu():
    import appcore
    from appcore import custom_sdxl_defaults
    assert custom_sdxl_defaults("RealVisXL_V5.0_Lightning_fp16") == {"steps": 5, "size": "1024", "cfg": 1.5}
    assert custom_sdxl_defaults("juggernautXL_v9") == {"steps": 25, "size": "1024", "cfg": 5.0}
    real = appcore.list_sdxl_checkpoints
    appcore.list_sdxl_checkpoints = lambda: {"myXL": "C:/x/myXL.safetensors"}
    try:
        appcore._add_custom_sdxl()
        assert appcore.MODEL_IDS["myXL (SDXL)"] == "sdxl:myXL"
        assert appcore.MODEL_SIZES["sdxl:myXL"] == ["512", "768", "1024"]
        # โมเดลที่วางเองผ่าน normalize ได้ (จำค่าข้ามการเปิดโปรแกรม)
        s = appcore.normalize_settings({"model": "sdxl:myXL", "size": "1024"})
        assert s["model"] == "sdxl:myXL" and s["size"] == "1024"
    finally:
        appcore.list_sdxl_checkpoints = real
        del appcore.MODEL_IDS["myXL (SDXL)"]
        del appcore.MODEL_SIZES["sdxl:myXL"]
        del appcore.MODEL_DEFAULTS["sdxl:myXL"]


def test_engine3d_setting():
    import types
    from app import App
    from appcore import normalize_settings

    class W:
        def __init__(self):
            self.v = ""
        def set(self, v):
            self.v = v

    assert normalize_settings({"engine3d": "meshy"})["engine3d"] == "meshy"
    assert normalize_settings({"engine3d": "nope"})["engine3d"] == "meshy"
    assert normalize_settings({})["engine3d"] == "meshy"
    ns = types.SimpleNamespace(engine3d_menu=W(),
                               _engine3d_labels=["3D ในเครื่อง (ฟรี)", "Meshy API (เสีย credits)"])
    App._restore_engine3d(ns, {"engine3d": "local"})
    assert ns.engine3d_menu.v == "3D ในเครื่อง (ฟรี)"
    App._restore_engine3d(ns, {"engine3d": "nope"})
    assert ns.engine3d_menu.v == "Meshy API (เสีย credits)"


def test_video_results_keep_canvas_displayable():
    """ผลวิดีโอ/เพลง/สไลด์โชว์/restyle/3D ต้องทิ้งจอใหญ่ในสภาพที่โชว์รูปต่อได้ — regression:
    เคยทำ main_img=None + canvas image=None ทำให้ Tk ลบ pyimage ทิ้งแต่ label ยังชี้ชื่อเดิม
    แล้ว display ครั้งถัดไปพังด้วย TclError: image "pyimageN" doesn't exist (view_image เงียบ,
    show_result พังก่อน _gen_done ปุ่มค้าง disabled ต้องปิดแล้วเปิดใหม่)."""
    import types
    from PIL import Image
    from app import App

    class W:
        def __init__(self, v=""):
            self.v = v
            self.cfg = {}
        def get(self, *a):
            return self.v
        def set(self, v):
            self.v = v
        def delete(self, *a):
            self.v = ""
        def configure(self, **kw):
            self.cfg.update(kw)
        def cget(self, k):
            return self.cfg.get(k)
        def winfo_width(self):
            return 560
        def winfo_height(self):
            return 560
        def stop(self):
            self.cfg["stopped"] = True

    def make_ns():
        ns = types.SimpleNamespace(
            canvas=W(), img_name=W(), status=W(), seed=W("7"), progress=W(),
            btn=W(), cancel_btn=W(), animate_btn=W(), restyle_btn=W(),
            upscale_btn=W(), music_btn=W(), slideshow_btn=W(), meshy_btn=W(),
            current_img="OLD", main_img="OLD", current_path=None,
            current_video=None, cancel_event="EVT", _blank_img=None, _show_star=lambda: None)
        ns._gen_done = types.MethodType(App._gen_done, ns)
        ns.show_canvas_text = types.MethodType(App.show_canvas_text, ns)
        return ns

    cases = [
        ("slideshow", lambda ns: App.show_slideshow_result(ns, "out/pic502_slideshow.mp4", 6, 3.0)),
        ("music", lambda ns: App.show_music_result(ns, "out/pic502_slideshow_music.mp4", 18.0, "lofi")),
        ("video", lambda ns: App.show_video_result(ns, [("out/v1.webm", 11)], 512, 512, 25)),
        ("restyle", lambda ns: App.show_restyle_result(ns, "out/r.webm", 5, 40)),
        ("meshy", lambda ns: App.show_meshy_result(ns, "no/such.glb", 5)),
    ]
    for label, run in cases:
        ns = make_ns()
        run(ns)
        assert ns.current_img is None, label  # จอใหญ่ไม่มีรูปค้าง (resize ไม่วาดทับข้อความ)
        assert ns.main_img is not None, label  # เก็บรูปค้างไว้กัน Tk ลบ pyimage ใต้ label
        assert ns.canvas.cfg.get("image") is not None, label
        assert ns.btn.cfg.get("state") == "normal", label
        # รูปที่เจนใหม่ต้องขึ้นจอต่อได้ทันที ไม่พังแบบที่ต้องรีสตาร์ท
        App.display(ns, Image.new("RGB", (16, 16)), "new.png")
        assert ns.canvas.cfg.get("image") is ns.main_img, label
        assert ns.current_img is not None and ns.img_name.cfg.get("text") == "new.png", label


def test_model_menu_missing_tag():
    import appcore
    from appcore import MISSING_TAG, MODEL_IDS, build_model_menu, model_id, model_label
    try:
        labels = build_model_menu(ready=lambda mid: mid != "flux2-dev")
        assert len(labels) == len(MODEL_IDS)
        flux = next(k for k, v in MODEL_IDS.items() if v == "flux2-dev")
        assert flux + MISSING_TAG in labels and flux not in labels
        assert model_id(flux + MISSING_TAG) == "flux2-dev"
        assert model_id(flux) == "flux2-dev"
        assert model_label("flux2-dev") == flux + MISSING_TAG
        assert model_label("anima-turbo") == "Anima Turbo (สวย ~45 วิ)"
        assert model_id("ไม่มีชื่อนี้") == "sd-turbo"
    finally:
        appcore._MENU_LABELS.clear()
    assert model_label("flux2-dev") == flux  # ยังไม่สร้างเมนู → ป้ายเดิม


def test_model_ready_comfy_and_missing():
    import appcore
    from appcore import model_ready
    assert model_ready("comfy-sd15") and model_ready("wan22-14b-comfy")
    real = appcore.model_files
    try:
        def boom(mid):
            raise FileNotFoundError("x")
        appcore.model_files = boom
        assert not model_ready("flux2-dev")
        appcore.model_files = lambda mid: {"m": __file__}
        assert model_ready("sd-turbo")
        appcore.model_files = lambda mid: {"m": __file__, "vae": "C:/nope/vae.safetensors"}
        assert not model_ready("sd-turbo")
    finally:
        appcore.model_files = real


def test_on_model_change_warns_missing():
    import types
    from app import App, MISSING_TAG

    class W:
        def __init__(self, v=None):
            self.v = v
            self.cfg = {}
        def set(self, v):
            self.v = v
        def get(self):
            return self.v
        def configure(self, **kw):
            self.cfg.update(kw)

    ns = types.SimpleNamespace(size=W(), steps=W(), steps_val=W(), cfg=W(3.3), cfg_val=W(),
                               ratio=W("1:1"), frames=W("9"), fps=W("16"), size_label=W(),
                               lora=W("(ไม่ใช้)"), status=W(), _apply_mode=lambda: None)
    App.on_model_change(ns, "FLUX.2 Dev 32B (1024px ช้าหนัก)" + MISSING_TAG)
    assert "ไม่ครบ" in ns.status.cfg["text"]
    assert ns.size.cfg["values"] == ["512", "768", "1024"]


def test_lora_menu_hides_epochs():
    from appcore import is_epoch_lora, lora_menu_names
    names = ["anima-bolly-r5", "anima-bolly-r5-000002", "anima-bolly-r5-000004",
             "flux-ada", "ganjad-style-sdxl-000002", "my-lora-v2"]
    assert is_epoch_lora("anima-bolly-r5-000006") and not is_epoch_lora("anima-bolly-r5")
    assert lora_menu_names(names) == ["anima-bolly-r5", "flux-ada", "my-lora-v2"]
    assert lora_menu_names(names, keep="anima-bolly-r5-000004") == [
        "anima-bolly-r5", "anima-bolly-r5-000004", "flux-ada", "my-lora-v2"]


if __name__ == "__main__":
    test_next_path_empty_dir()
    test_next_path_skips_existing()
    test_next_paths_no_reuse_after_delete()
    test_next_paths_seeds_from_existing()
    test_next_paths_corrupt_seq()
    test_next_paths_reserves_ahead()
    test_default_out_dir()
    test_out_dir_defaults_to_nas_when_reachable()
    test_out_dir_persists()
    test_out_dir_falls_back()
    test_sysmon_sample_shape()
    test_fit_size()
    test_ctk_image_size()
    test_load_gallery_thumbs()
    test_load_gallery_thumbs_cache_and_order()
    test_remove_bg_flow()
    test_apply_out_dir()
    test_app_batch_wired()
    test_settings_roundtrip()
    test_normalize_settings_falls_back()
    test_save_out_dir_merges()
    test_collect_settings_maps_widgets()
    test_face_img2img_note()
    test_engine_labels_roundtrip()
    test_show_result_clears_seed()
    test_restore_settings_applies()
    test_gpu_menu()
    test_engine_labels_roundtrip()
    test_log_startup_error()
    test_app_video_wired()
    test_next_vid_paths()
    test_model_menu_consistent()
    test_on_cancel_sets_event()
    test_work_cancelled_shows_cancelled()
    test_app_img2img_wired()
    test_edit_mode()
    test_app_img2vid_wired()
    test_flow_url()
    test_copy_to_flow()
    test_copy_to_flow_missing_src()
    test_on_export_flow()
    test_kinolocal_url()
    test_copy_to_kinolocal()
    test_copy_to_kinolocal_missing_src()
    test_on_export_kinolocal()
    test_png_params_roundtrip()
    test_params_to_settings_merges_and_validates()
    test_unique_path()
    test_model_defaults_consistent()
    test_on_model_change_uses_table()
    test_on_reuse_params()
    test_mask_helpers()
    test_mask_undo_helpers()
    test_plan_label()
    test_mobilesam_helpers()
    test_custom_sdxl_in_menu()
    test_comfy_model_in_menu_and_normalized()
    test_app_comfy_img2img_wired()
    test_on_model_change_comfy_strips_lora()
    test_on_model_change_comfy_keeps_server_lora()
    test_on_model_change_comfy_strips_flux_lora()
    test_engine3d_setting()
    test_video_results_keep_canvas_displayable()
    test_model_menu_missing_tag()
    test_model_ready_comfy_and_missing()
    test_on_model_change_warns_missing()
    test_lora_menu_hides_epochs()
    test_gpu_job_waits_and_cancels()
    print("app logic OK")
