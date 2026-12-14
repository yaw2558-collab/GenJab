"""เทส outpaint.py แบบไม่เจนรูปจริง (`python test_outpaint.py`)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outpaint as op
from PIL import Image

N = 0


def check(name, cond):
    global N
    assert cond, f"FAIL: {name}"
    N += 1


def raises(fn):
    try:
        fn()
    except (ValueError, FileNotFoundError):
        return True
    return False


check("snap64", op.snap64(100) == 128 and op.snap64(1024) == 1024
      and op.snap64(10) == 64)

cw, ch, box = op.plan_canvas(512, 512, expand=0.25)
check("square expand", (cw, ch, box) == (768, 768, (128, 128, 640, 640)))
cw, ch, box = op.plan_canvas(512, 512, aspect="16:9", expand=0, size=1024)
check("wide canvas", (cw, ch) == (1024, 576))
check("wide box", box == (256, 32, 768, 544))
cw, ch, box = op.plan_canvas(512, 512, aspect="16:9", expand=0, size=1024,
                             position="left")
check("pos left", box == (0, 32, 512, 544))
cw, ch, box = op.plan_canvas(512, 512, aspect="16:9", expand=0, size=1024,
                             position="right")
check("pos right", box == (512, 32, 1024, 544))
cw, ch, box = op.plan_canvas(640, 480, aspect="9:16", expand=0.5, size=512,
                             position="bottom")
check("tall canvas ratio", (cw, ch) == (704, 1280))
check("tall bottom", box == (32, 800, 672, 1280))
check("full square errors",
      raises(lambda: op.plan_canvas(512, 512, expand=0)))
check("full aspect errors",
      raises(lambda: op.plan_canvas(512, 512, aspect="1:1", expand=0, size=512)))
check("bad aspect", raises(lambda: op.plan_canvas(64, 64, aspect="4:3")))
check("bad position", raises(lambda: op.plan_canvas(64, 64, position="middle")))
check("bad expand", raises(lambda: op.plan_canvas(64, 64, expand=2)))
check("bad size0", raises(lambda: op.plan_canvas(0, 64)))
check("size str ok", op.plan_canvas(64, 64, size="512")[0] % 64 == 0)
check("size bad", raises(lambda: op.plan_canvas(64, 64, size="big")))

m = Image.new("L", (7, 7), 0)
m.putpixel((3, 3), 255)
g = op.mask_grow(m, 1)
check("grow 3x3", sum(1 for x in range(7) for y in range(7)
                      if g.getpixel((x, y)) == 255) == 9)
check("grow 0 copy", op.mask_grow(m, 0).tobytes() == m.tobytes())
f = op.mask_feather(m, 2)
check("feather size/mode", f.size == (7, 7) and f.mode == "L")
check("feather spreads", f.getpixel((3, 3)) < 255 and f.getpixel((2, 3)) > 0)
check("feather keeps mass", sum(f.getpixel((x, y)) for x in range(7)
                                for y in range(7)) > 200)

tmp = tempfile.mkdtemp(prefix="genjab-outpaint-test-")
src = os.path.join(tmp, "in.png")
Image.new("RGB", (256, 256), (200, 30, 30)).save(src)
b = op.build_canvas(src, os.path.join(tmp, "o1"), expand=0.25, grow=0)
check("build size", b["size"] == (384, 384))
check("build box", b["box"] == (64, 64, 320, 320))
mc = Image.open(b["mask"]).convert("L")
check("mask corner white", mc.getpixel((0, 0)) == 255)
check("mask center black", mc.getpixel((192, 192)) == 0)
cc = Image.open(b["canvas"]).convert("RGB")
check("canvas center red", cc.getpixel((192, 192)) == (200, 30, 30))
check("canvas corner gray", cc.getpixel((0, 0)) == op.FILL)
b2 = op.build_canvas(src, os.path.join(tmp, "o2"), expand=0.25, grow=8)
m2 = Image.open(b2["mask"]).convert("L")
check("grow eats edge", m2.getpixel((64, 192)) == 255)
check("grow keeps middle", m2.getpixel((192, 192)) == 0)
check("build missing", raises(lambda: op.build_canvas(
    os.path.join(tmp, "nope.png"), tmp)))

print(f"{N} tests OK")
