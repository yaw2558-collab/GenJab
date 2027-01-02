"""เทสค้นหา/กรอง/ติดดาวแกลเลอรี — ไม่เปิดหน้าต่าง ไม่ใช้โมเดล."""
import os
import tempfile
import types

from PIL import Image

import gallery_index as gi
from appcore import save_png


def _pics(td):
    """สามรูป เก่า→ใหม่: a แมว anima, b รถ sdxl, c ไม่มีค่าที่ฝัง."""
    px = Image.new("RGB", (8, 8))
    for i, (name, p) in enumerate([
            ("a.png", {"prompt": "Orange Cat, garden", "prompt_th": "แมวส้ม", "negative": "blurry",
                       "model": "anima-turbo", "lora": "bolly-r5", "seed": "777"}),
            ("b.png", {"prompt": "red car", "model": "sdxl-turbo", "lora": "(ไม่ใช้)", "seed": "1"}),
            ("c.png", None)]):
        path = os.path.join(td, name)
        save_png(px, path, p)
        os.utime(path, (1000 + i, 1000 + i))


def _names(got):
    return [os.path.basename(p) for p in got["files"]]


def test_search_and_filters():
    with tempfile.TemporaryDirectory() as td:
        _pics(td)
        got = gi.search(td)
        assert _names(got) == ["c.png", "b.png", "a.png"] and got["total"] == 3
        assert got["models"] == ["anima-turbo", "sdxl-turbo"]
        for q, want in [("cat ORANGE", ["a.png"]), ("แมว", ["a.png"]), ("bolly", ["a.png"]),
                        ("777", ["a.png"]), ("c.png", ["c.png"]), ("cat car", []),
                        ("blurry", []), ("ไม่ใช้", []), ("  ", ["c.png", "b.png", "a.png"])]:
            assert _names(gi.search(td, q)) == want, q
        assert _names(gi.search(td, model="sdxl-turbo")) == ["b.png"]
        gone = gi.search(td, model="no-such")
        assert gone["model"] == "" and len(gone["files"]) == 3
        # เขียนทับแล้วต้องอ่านค่าใหม่ ไม่ใช่ของใน cache
        save_png(Image.new("RGB", (9, 9)), os.path.join(td, "b.png"), {"prompt": "blue boat"})
        assert _names(gi.search(td, "boat")) == ["b.png"] and not gi.search(td, "red")["files"]
    assert gi.search(os.path.join(td, "missing"))["files"] == []


def test_stars():
    with tempfile.TemporaryDirectory() as td:
        _pics(td)
        a, b = os.path.join(td, "a.png"), os.path.join(td, "b.png")
        before = open(a, "rb").read()
        gi.set_star(a, True)
        gi.set_star(b, True)
        gi.set_star(b, False)
        assert gi.load_stars(td) == {"a.png"} and open(a, "rb").read() == before
        assert _names(gi.search(td, starred=True)) == ["a.png"]
        assert gi.search(td, "car", starred=True)["files"] == []
        assert not [n for n in os.listdir(td) if n.endswith(".tmp")]


def test_broken_stars_not_overwritten():
    with tempfile.TemporaryDirectory() as td:
        _pics(td)
        sf = os.path.join(td, gi.STARS_FILE)
        for bad in ('["a.png"', '{"a": 1}'):
            with open(sf, "w") as f:
                f.write(bad)
            got = gi.search(td)
            assert len(got["files"]) == 3 and got["star_error"]
            try:
                gi.set_star(os.path.join(td, "b.png"), True)
                raise AssertionError("ต้อง raise")
            except ValueError:
                pass
            assert open(sf).read() == bad


def test_page_bounds_and_badge():
    assert gi.page_bounds(0, 3, 40) == (0, 0, 0)
    assert gi.page_bounds(95, 0, 40) == (0, 0, 40)
    assert gi.page_bounds(95, 2, 40) == (2, 80, 95)
    assert gi.page_bounds(80, 2, 40) == (1, 40, 80)
    assert gi.page_bounds(95, -1, 40)[0] == 0
    for size in ((84, 42), (84, 5), (5, 84)):
        t = Image.new("RGB", size)
        assert gi.star_badge(t).size == size and t.getbbox() is None


def test_stale_search_dropped():
    from app import App
    with tempfile.TemporaryDirectory() as td:
        _pics(td)
        ns = types.SimpleNamespace(_gallery_token=2, _gallery_pending=None)
        find = {"query": "cat", "model": "", "starred": False}
        App._gallery_work(ns, td, 1, find, 0)
        assert ns._gallery_pending is None
        App._gallery_work(ns, td, 2, find, 0)
        thumbs, token, got = ns._gallery_pending
        assert token == 2 and len(thumbs) == 1 and got["filtered"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("gallery OK")
