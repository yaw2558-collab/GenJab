"""เทสส่งรูปไปทำ 3D (meshy_gen) แบบไม่เรียก meshy จริง — `python test_meshy.py`"""
import os
import subprocess
import tempfile
from unittest import mock

import meshy_gen as mg


def _dryrun_json(credits=30):
    return ('{"schema_version": "meshy.cli/v1", "command": "make", "ok": true, '
            '"result": {"estimated_credits": %d}, "error": null}' % credits)


def _make_json(glb="C:/x/out/model.glb"):
    return ('[image-to-3d] IN_PROGRESS 45%%\n[image-to-3d] SUCCEEDED 100%%\n'
            '{"schema_version": "meshy.cli/v1", "ok": true, '
            '"result": {"downloads": {"state": "completed", "files": ['
            '{"key": "model.glb", "path": "%s", "status": "written"}]}}}'
            % glb)


def _cp(cmd, code=0, out="", err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


def _png(td, name="pic.png"):
    p = os.path.join(td, name)
    with open(p, "wb") as f:
        f.write(b"fake-png-bytes")
    return p


def test_exe_found_and_missing():
    with mock.patch.object(mg.shutil, "which", return_value=r"C:\n\meshy.cmd"):
        assert mg.meshy_exe() == r"C:\n\meshy.cmd"
        assert mg.available() is True
    with mock.patch.object(mg.shutil, "which", return_value=None):
        assert mg.meshy_exe() == ""
        assert mg.available() is False


def test_estimate_ok():
    with tempfile.TemporaryDirectory() as td:
        img = _png(td)
        with mock.patch.object(mg.shutil, "which", return_value="meshy"), \
                mock.patch.object(mg.subprocess, "run",
                                  return_value=_cp([], 0, _dryrun_json(30))) as r:
            assert mg.estimate_credits(img) == 30
            assert r.call_args.args[0] == ["meshy", "make", img, "--dry-run"]


def test_estimate_auth_error_thai():
    with tempfile.TemporaryDirectory() as td:
        img = _png(td)
        bad = '{"ok": false, "error": {"message": "unauthorized (401)"}}'
        with mock.patch.object(mg.shutil, "which", return_value="meshy"), \
                mock.patch.object(mg.subprocess, "run",
                                  return_value=_cp([], 1, bad, "401")):
            try:
                mg.estimate_credits(img)
            except mg.MeshyError as e:
                assert "meshy auth login" in str(e), e
            else:
                raise AssertionError("auth error should raise MeshyError")


def test_estimate_missing_exe():
    with tempfile.TemporaryDirectory() as td:
        img = _png(td)
        with mock.patch.object(mg.shutil, "which", return_value=None):
            try:
                mg.estimate_credits(img)
            except mg.MeshyError as e:
                assert "npm install -g meshy-cli" in str(e), e
            else:
                raise AssertionError("missing exe should raise MeshyError")


def test_estimate_bad_json():
    with tempfile.TemporaryDirectory() as td:
        img = _png(td)
        with mock.patch.object(mg.shutil, "which", return_value="meshy"), \
                mock.patch.object(mg.subprocess, "run",
                                  return_value=_cp([], 0, "not json at all")):
            try:
                mg.estimate_credits(img)
            except mg.MeshyError:
                pass
            else:
                raise AssertionError("bad json should raise MeshyError")


def test_make_ok_returns_glb():
    with tempfile.TemporaryDirectory() as td:
        img = _png(td)
        out = os.path.join(td, "m")
        with mock.patch.object(mg.shutil, "which", return_value="meshy"), \
                mock.patch.object(mg.subprocess, "run",
                                  return_value=_cp([], 0, _make_json())) as r:
            assert mg.make_3d(img, out, max_credits=50) == "C:/x/out/model.glb"
            assert r.call_args.args[0] == ["meshy", "make", img, "-o", out,
                                           "--max-credits", "50"]
            assert os.path.isdir(out)


def test_make_failed_exit():
    with tempfile.TemporaryDirectory() as td:
        img = _png(td)
        with mock.patch.object(mg.shutil, "which", return_value="meshy"), \
                mock.patch.object(mg.subprocess, "run",
                                  return_value=_cp([], 2, "", "boom-trail")):
            try:
                mg.make_3d(img, os.path.join(td, "m"))
            except mg.MeshyError as e:
                assert "boom-trail" in str(e), e
            else:
                raise AssertionError("nonzero exit should raise MeshyError")


def test_make_no_glb_in_result():
    with tempfile.TemporaryDirectory() as td:
        img = _png(td)
        nofiles = '{"ok": true, "result": {"downloads": {"files": []}}}'
        with mock.patch.object(mg.shutil, "which", return_value="meshy"), \
                mock.patch.object(mg.subprocess, "run",
                                  return_value=_cp([], 0, nofiles)):
            try:
                mg.make_3d(img, os.path.join(td, "m"))
            except mg.MeshyError:
                pass
            else:
                raise AssertionError("missing glb should raise MeshyError")


def test_make_missing_src_no_run():
    with tempfile.TemporaryDirectory() as td:
        with mock.patch.object(mg.shutil, "which", return_value="meshy"), \
                mock.patch.object(mg.subprocess, "run") as r:
            try:
                mg.make_3d(os.path.join(td, "nope.png"), os.path.join(td, "m"))
            except FileNotFoundError:
                pass
            else:
                raise AssertionError("missing src should raise FileNotFoundError")
            r.assert_not_called()


def test_export_dir_unique():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        img = _png(td)
        base = os.path.join(td, mg.MESHY_EXPORT_SUBDIR)
        assert mg.export_dir(td, img) == os.path.join(base, "pic")
        os.makedirs(os.path.join(base, "pic"))
        assert mg.export_dir(td, img) == os.path.join(base, "pic_2")
        assert not os.path.exists(os.path.join(base, "pic_2"))


ALL = [test_exe_found_and_missing, test_export_dir_unique, test_estimate_ok,
       test_estimate_auth_error_thai, test_estimate_missing_exe,
       test_estimate_bad_json, test_make_ok_returns_glb, test_make_failed_exit,
       test_make_no_glb_in_result, test_make_missing_src_no_run]


if __name__ == "__main__":
    for t in ALL:
        t()
        print("PASS", t.__name__)
    print("meshy tests OK (%d)" % len(ALL))
