"""เทสทำ 3D ในเครื่อง (local3d_gen) แบบไม่เรียก torch/Blender จริง — `python test_local3d.py`"""
import json
import os
import subprocess
import tempfile
from unittest import mock

from PIL import Image

import local3d_gen as lg


def _cp(cmd, code=0, out="", err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


def _png(path, size=10, color=(200, 30, 30)):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    Image.new("RGB", (size, size), color).save(path)
    return path


def _src_png(td, name="pic.png"):
    return _png(os.path.join(td, name))


CHECK_JSON = {"ok": True, "result": {
    "before": {"verts": 100}, "repair": {"merged_verts": 4}, "after": {"verts": 96},
    "print_mm": [100.0, 80.0, 60.0], "watertight": True,
    "files": {"glb": "model.glb", "stl": "model_print.stl"}}}


def _flag(cmd, name):
    i = list(cmd).index(name)
    return cmd[i + 1]


def _fake_run_factory():
    """_run ปลอม: สร้างไฟล์ผลลัพธ์ตามคำสั่งจริง (glb/stl/png) + คืน GENJAB_JSON ให้ Blender."""
    def _fake(cmd, timeout, cwd=None):
        joined = "|".join(cmd)
        if "check_fix_export.py" in joined:
            out = _flag(cmd, "--outdir")
            os.makedirs(out, exist_ok=True)
            for n in ("model.glb", "model_print.stl"):
                with open(os.path.join(out, n), "wb") as f:
                    f.write(b"x")
            return _cp(cmd, 0, "GENJAB_JSON " + json.dumps(CHECK_JSON) + "\n", "")
        if "render_preview.py" in joined:
            prefix = _flag(cmd, "--out")
            files = ["%s_%d.png" % (prefix, i) for i in range(4)]
            for fp in files:
                _png(fp)
            d = {"ok": True, "result": {"files": files, "engines": ["eevee"] * 4}}
            return _cp(cmd, 0, "GENJAB_JSON " + json.dumps(d) + "\n", "")
        if "run.py" in joined:
            out = _flag(cmd, "--output-dir")
            mesh = os.path.join(out, "0", "mesh.glb")
            os.makedirs(os.path.dirname(mesh), exist_ok=True)
            with open(mesh, "wb") as f:
                f.write(b"fake-glb-bytes")
            return _cp(cmd, 0, "Device used: cpu\n", "")
        raise AssertionError("unexpected cmd: %r" % (cmd,))
    return _fake


def _mock_ready():
    """ของครบพร้อมเจน — env/โมเดล/TripoSR/Blender มีหมด."""
    return (mock.patch.object(lg, "env_python", return_value=r"C:\env\python.exe"),
            mock.patch.object(lg, "weights_ok", return_value=True),
            mock.patch.object(lg, "weights_dir", return_value=r"C:\w\triposr"),
            mock.patch.object(lg, "triposr_run", return_value=r"C:\s\run.py"),
            mock.patch.object(lg, "blender_exe", return_value=r"C:\b\blender.exe"))


def test_paths_and_available():
    with mock.patch.object(lg.os.path, "isfile", return_value=True):
        assert lg.available() is True
        assert lg.missing_hint() == ""
    with mock.patch.object(lg.os.path, "isfile", return_value=False), \
            mock.patch.object(lg.shutil, "which", return_value=None):
        assert lg.available() is False
        hint = lg.missing_hint()
        assert "setup_local3d.py" in hint, hint
        assert "Blender" in hint, hint


def test_blender_exe_order():
    steam = lg.STEAM_BLENDER
    with mock.patch.dict(lg.os.environ, {"GENJAB_BLENDER": r"D:\b\blender.exe"}), \
            mock.patch.object(lg.os.path, "isfile", return_value=True):
        assert lg.blender_exe() == r"D:\b\blender.exe"
    had_env = "GENJAB_BLENDER" in os.environ
    old_env = os.environ.get("GENJAB_BLENDER")
    if had_env:
        del os.environ["GENJAB_BLENDER"]
    try:
        with mock.patch.object(lg.os.path, "isfile",
                               side_effect=lambda p: p == steam):
            assert lg.blender_exe() == steam
    finally:
        if had_env:
            os.environ["GENJAB_BLENDER"] = old_env
    with mock.patch.object(lg.os.path, "isfile", return_value=False), \
            mock.patch.object(lg.shutil, "which", return_value=r"C:\p\blender.exe"):
        assert lg.blender_exe() == r"C:\p\blender.exe"
    assert lg.PROGRAMS_BLENDER.endswith("blender.exe")
    assert lg.STEAM_BLENDER.endswith("blender.exe")


def test_export_dir_unique():
    with tempfile.TemporaryDirectory() as td:
        img = _src_png(td)
        base = os.path.join(td, lg.LOCAL3D_EXPORT_SUBDIR)
        assert lg.export_dir(td, img) == os.path.join(base, "pic")
        os.makedirs(os.path.join(base, "pic"))
        assert lg.export_dir(td, img) == os.path.join(base, "pic_2")
        assert not os.path.exists(os.path.join(base, "pic_2"))


def test_make_3d_ok():
    with tempfile.TemporaryDirectory() as td:
        img = _src_png(td)
        out = os.path.join(td, "job1")
        stages = []
        mocks = _mock_ready()
        with mocks[0], mocks[1], mocks[2], mocks[3], mocks[4], \
                mock.patch.object(lg, "_run", side_effect=_fake_run_factory()) as r:
            got = lg.make_3d(img, out, on_stage=stages.append)
        assert stages == ["gen", "check", "render", "sheet"], stages
        assert got["glb"].endswith("model.glb") and os.path.isfile(got["glb"])
        assert got["stl"].endswith("model_print.stl") and os.path.isfile(got["stl"])
        assert got["preview"].endswith("preview.png") and os.path.isfile(got["preview"])
        assert len(got["views"]) == 4 and all(os.path.isfile(v) for v in got["views"])
        assert got["report"]["watertight"] is True
        assert got["report"]["print_mm"] == [100.0, 80.0, 60.0]
        gen_cmd = r.call_args_list[0].args[0]
        assert gen_cmd[0] == r"C:\env\python.exe"
        assert gen_cmd[1] == r"C:\s\run.py"
        assert _flag(gen_cmd, "--device") == "cpu"
        assert _flag(gen_cmd, "--model-save-format") == "glb"
        assert img in gen_cmd


def test_make_3d_missing_src_no_run():
    with tempfile.TemporaryDirectory() as td:
        mocks = _mock_ready()
        with mocks[0], mocks[1], mocks[2], mocks[3], mocks[4], \
                mock.patch.object(lg, "_run") as r:
            try:
                lg.make_3d(os.path.join(td, "nope.png"), os.path.join(td, "m"))
            except FileNotFoundError:
                pass
            else:
                raise AssertionError("missing src should raise FileNotFoundError")
            r.assert_not_called()


def test_make_3d_not_ready_no_run():
    with tempfile.TemporaryDirectory() as td:
        img = _src_png(td)
        with mock.patch.object(lg, "env_python", return_value=""), \
                mock.patch.object(lg, "_run") as r:
            try:
                lg.make_3d(img, os.path.join(td, "m"))
            except lg.Local3dError as e:
                assert "setup_local3d.py" in str(e), e
            else:
                raise AssertionError("not ready should raise Local3dError")
            r.assert_not_called()


def test_make_3d_gen_failed():
    with tempfile.TemporaryDirectory() as td:
        img = _src_png(td)
        mocks = _mock_ready()
        with mocks[0], mocks[1], mocks[2], mocks[3], mocks[4], \
                mock.patch.object(lg, "_run",
                                  return_value=_cp([], 2, "", "boom-gpu")):
            try:
                lg.make_3d(img, os.path.join(td, "m"))
            except lg.Local3dError as e:
                assert "boom-gpu" in str(e), e
            else:
                raise AssertionError("failed gen should raise Local3dError")


def test_make_3d_no_mesh_file():
    with tempfile.TemporaryDirectory() as td:
        img = _src_png(td)
        mocks = _mock_ready()
        with mocks[0], mocks[1], mocks[2], mocks[3], mocks[4], \
                mock.patch.object(lg, "_run", return_value=_cp([], 0, "ok\n", "")):
            try:
                lg.make_3d(img, os.path.join(td, "m"))
            except lg.Local3dError as e:
                assert "mesh.glb" in str(e), e
            else:
                raise AssertionError("missing mesh should raise Local3dError")


def test_make_3d_bad_blender_json():
    with tempfile.TemporaryDirectory() as td:
        img = _src_png(td)
        real_fake = _fake_run_factory()

        def _bad(cmd, timeout, cwd=None):
            p = real_fake(cmd, timeout, cwd)
            if "check_fix_export.py" in "|".join(cmd):
                return _cp(cmd, 0, "no json here\n", "")
            return p

        mocks = _mock_ready()
        with mocks[0], mocks[1], mocks[2], mocks[3], mocks[4], \
                mock.patch.object(lg, "_run", side_effect=_bad):
            try:
                lg.make_3d(img, os.path.join(td, "m"))
            except lg.Local3dError:
                pass
            else:
                raise AssertionError("bad blender json should raise Local3dError")


def test_blender_json_picks_last():
    d = lg._blender_json("GENJAB_JSON {\"ok\": true, \"result\": 1}\nnoise\n"
                         "GENJAB_JSON {\"ok\": true, \"result\": 2}\n")
    assert d == {"ok": True, "result": 2}
    for bad in ("", "no marker\n", "GENJAB_JSON {oops\n"):
        try:
            lg._blender_json(bad)
        except lg.Local3dError:
            pass
        else:
            raise AssertionError("bad json should raise: %r" % bad)


def test_run_errors_thai():
    with mock.patch.object(lg.subprocess, "run",
                           side_effect=subprocess.TimeoutExpired("x", 5)):
        try:
            lg._run(["x"], 5)
        except lg.Local3dError as e:
            assert "หมดเวลา" in str(e), e
        else:
            raise AssertionError("timeout should raise Local3dError")
    with mock.patch.object(lg.subprocess, "run", side_effect=FileNotFoundError):
        try:
            lg._run(["x"], 5)
        except lg.Local3dError:
            pass
        else:
            raise AssertionError("missing exe should raise Local3dError")


def test_contact_sheet():
    with tempfile.TemporaryDirectory() as td:
        views = [_png(os.path.join(td, "v%d.png" % i), size=10) for i in range(4)]
        out = os.path.join(td, "sheet.png")
        assert lg.contact_sheet(views, out) == out
        with Image.open(out) as im:
            assert im.size == (44, 44), im.size
        try:
            lg.contact_sheet([], os.path.join(td, "x.png"))
        except ValueError:
            pass
        else:
            raise AssertionError("empty views should raise ValueError")


def test_engine3d_labels_roundtrip():
    assert lg.engine3d_id(lg.engine3d_label("local")) == "local"
    assert lg.engine3d_id(lg.engine3d_label("meshy")) == "meshy"
    assert lg.engine3d_id("ป้ายมั่ว") == "meshy"
    assert lg.engine3d_label("nope") == lg.engine3d_label("meshy")
    assert set(lg.ENGINE3D_LABELS) == set(lg.ENGINE3D_IDS)


ALL = [test_paths_and_available, test_blender_exe_order, test_export_dir_unique,
       test_make_3d_ok, test_make_3d_missing_src_no_run, test_make_3d_not_ready_no_run,
       test_make_3d_gen_failed, test_make_3d_no_mesh_file, test_make_3d_bad_blender_json,
       test_blender_json_picks_last, test_run_errors_thai, test_contact_sheet,
       test_engine3d_labels_roundtrip]


if __name__ == "__main__":
    for t in ALL:
        t()
        print("PASS", t.__name__)
    print("local3d tests OK (%d)" % len(ALL))
