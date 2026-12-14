"""หน้าต่างระบายมาสก์สำหรับ inpaint — ขาว = เจนใหม่, ดำ = คงเดิม.

ระบายบนรูปที่ย่อให้พอดีจอ แต่เขียนลงมาสก์ขนาดเต็มของรูปต้นฉบับ (sd-cli ต้องการขนาดตรงกัน).
โหมดจิ้มวัตถุใช้ MobileSAM หาขอบให้ (คลิก = จุด, ลาก = กรอบ, Shift/คลิกขวา = ลบออก).
undo/redo เก็บมาสก์ก่อนแต่ง (grow/feather ไม่ทำลายต้นฉบับ — ปรับทีหลังได้)."""
import threading
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageChops, ImageDraw, ImageTk

from appcore import ACCENT, ACCENT_HOVER, BODY_FONT, HEAD_FONT
from outpaint import mask_feather, mask_grow

VIEW_MAX = (900, 640)
TINT = (230, 60, 60)
UNDO_CAP = 30
MODES = ("paint", "erase", "select")
MODE_LABELS = {"paint": "วาด", "erase": "ลบ", "select": "จิ้มวัตถุ"}


def view_scale(img_w, img_h, max_w=VIEW_MAX[0], max_h=VIEW_MAX[1]):
    """สเกลย่อรูปให้พอดีกล่อง (ไม่ขยายเกินขนาดจริง)."""
    return min(max_w / img_w, max_h / img_h, 1.0)


def paint_stroke(mask, p0, p1, radius, value=255):
    """ระบายเส้นจาก p0 ถึง p1 (พิกัดรูปเต็ม) หัวท้ายกลม — value 255 = ระบาย, 0 = ลบ."""
    r = max(1, int(round(radius)))
    d = ImageDraw.Draw(mask)
    d.line([p0, p1], fill=value, width=r * 2)
    for x, y in (p0, p1):
        d.ellipse([x - r, y - r, x + r, y + r], fill=value)


def mask_coverage(mask):
    """สัดส่วนพื้นที่ที่ระบาย 0..1."""
    hist = mask.convert("L").histogram()
    total = sum(hist)
    return sum(hist[128:]) / total if total else 0.0


def tinted(base, mask, alpha=0.5):
    """รูปพรีวิว: ทาสีแดงโปร่งทับส่วนที่ระบาย."""
    tint = Image.new("RGB", base.size, TINT)
    a = mask.convert("L").point(lambda v: int(v * alpha))
    return Image.composite(tint, base, a)


def push_undo(stack, mask, cap=UNDO_CAP):
    """เก็บสำเนามาสก์ลงสแตก (ตัดเก่าสุดเมื่อเกิน cap) — คืนสแตกเดิม."""
    stack.append(mask.copy())
    del stack[:-cap]
    return stack


def apply_select(base, found, subtract=False):
    """รวมมาสก์ที่จิ้มได้เข้ากับมาสก์เดิม — คืนรูปใหม่ (ไม่แตะต้นฉบับ)."""
    found = found.convert("L").resize(base.size)
    if subtract:
        return ImageChops.subtract(base, found)
    return ImageChops.add(base, found)


class MaskEditor(ctk.CTkToplevel):
    """เปิดรูปต้นฉบับให้ระบาย — กดบันทึกแล้วเรียก on_save(mask ขนาดเต็ม)."""

    def __init__(self, master, image_path, on_save, mask=None):
        super().__init__(master)
        self.title("ระบายจุดที่จะแก้ (วาด/ลบ/จิ้มวัตถุ, Shift = ทำตรงข้าม)")
        self.on_save = on_save
        self.image_path = image_path
        self.base = Image.open(image_path).convert("RGB")
        w, h = self.base.size
        if mask is not None:
            self._base = mask.convert("L").resize((w, h))
        else:
            self._base = Image.new("L", (w, h), 0)
        self.mask = self._base.copy()
        self._undo = []
        self._redo = []
        self._sam = None
        self._sam_error = ""
        self._busy = False
        self.scale = view_scale(w, h)
        self.view_size = (max(1, int(w * self.scale)), max(1, int(h * self.scale)))
        self.view_base = self.base.resize(self.view_size, Image.LANCZOS)
        self._last = None
        self._press = None
        self._photo = None
        self._stroke_pushed = False

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=10, pady=(10, 2))
        ctk.CTkLabel(bar, text="ขนาดแปรง", font=HEAD_FONT).pack(side="left")
        self.brush = ctk.CTkSlider(bar, from_=4, to=200, number_of_steps=49, width=150,
                                   command=self._on_brush)
        self.brush.set(max(8, min(200, round(max(w, h) / 16))))
        self.brush.pack(side="left", padx=6)
        self.brush_val = ctk.CTkLabel(bar, text="", font=BODY_FONT, width=48)
        self.brush_val.pack(side="left")
        self._on_brush(self.brush.get())
        self.mode_seg = ctk.CTkSegmentedButton(
            bar, values=[MODE_LABELS[m] for m in MODES],
            command=self._on_mode, font=BODY_FONT, width=230)
        self.mode_seg.pack(side="left", padx=(12, 4))
        self.mode_seg.set(MODE_LABELS["paint"])
        self.mode = "paint"
        ctk.CTkButton(bar, text="↩", width=36, command=self.on_undo).pack(side="left", padx=2)
        ctk.CTkButton(bar, text="↪", width=36, command=self.on_redo).pack(side="left", padx=2)
        ctk.CTkButton(bar, text="ยกเลิก", width=70, fg_color="#555", hover_color="#666",
                      command=self.destroy).pack(side="right", padx=(4, 0))
        ctk.CTkButton(bar, text="ใช้มาสก์นี้", width=90, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=self.on_done).pack(side="right", padx=4)

        bar2 = ctk.CTkFrame(self, fg_color="transparent")
        bar2.pack(fill="x", padx=10, pady=(0, 4))
        ctk.CTkLabel(bar2, text="ขยาย", font=HEAD_FONT).pack(side="left")
        self.grow = ctk.CTkSlider(bar2, from_=0, to=64, number_of_steps=64, width=110,
                                  command=self._on_fx)
        self.grow.set(0)
        self.grow.pack(side="left", padx=6)
        ctk.CTkLabel(bar2, text="เบลอขอบ", font=HEAD_FONT).pack(side="left", padx=(8, 0))
        self.feather = ctk.CTkSlider(bar2, from_=0, to=16, number_of_steps=32, width=110,
                                     command=self._on_fx)
        self.feather.set(0)
        self.feather.pack(side="left", padx=6)
        ctk.CTkButton(bar2, text="ล้าง", width=60, command=self.on_clear).pack(side="left", padx=(12, 4))
        ctk.CTkButton(bar2, text="กลับด้าน", width=70, command=self.on_invert).pack(side="left", padx=4)

        self.canvas = tk.Canvas(self, width=self.view_size[0], height=self.view_size[1],
                                highlightthickness=0, bg="#111", cursor="crosshair")
        self.canvas.pack(padx=10, pady=(4, 4))
        self.info = ctk.CTkLabel(self, text="", font=BODY_FONT)
        self.info.pack(pady=(0, 8))
        for btn in ("1", "3"):
            self.canvas.bind(f"<ButtonPress-{btn}>", self._start)
            self.canvas.bind(f"<B{btn}-Motion>", self._drag)
            self.canvas.bind(f"<ButtonRelease-{btn}>", lambda e: self._end(e))
        self._redraw()
        self.transient(master)
        self.after(50, self.grab_set)

    # -- state ---------------------------------------------------------
    def _push(self):
        push_undo(self._undo, self._base)
        self._redo.clear()

    def _apply_fx(self):
        self.mask = mask_feather(mask_grow(self._base, self.grow.get()),
                                 self.feather.get())

    def _on_mode(self, label):
        inv = {v: k for k, v in MODE_LABELS.items()}
        self.mode = inv.get(label, "paint")

    def _on_brush(self, v):
        self.brush_val.configure(text=f"{int(float(v))}px")

    def _on_fx(self, _v):
        self._apply_fx()
        self._redraw()

    # -- paint ---------------------------------------------------------
    def _img_xy(self, e):
        return (e.x / self.scale, e.y / self.scale)

    def _stroke_value(self, button):
        base = 255 if self.mode == "paint" else 0
        return base if button == 1 else 255 - base

    def _start(self, e):
        if self._busy:
            return
        if self.mode == "select":
            self._press = (e.x, e.y, e.num, bool(e.state & 0x1))
            return
        if not self._stroke_pushed:
            self._push()
            self._stroke_pushed = True
        self._last = self._img_xy(e)
        self._drag(e)

    def _drag(self, e):
        if self._busy or self.mode == "select":
            if self.mode == "select" and self._press and not self._busy:
                self._draw_rubber(e)
            return
        p = self._img_xy(e)
        p0 = self._last or p
        paint_stroke(self._base, p0, p, self.brush.get() / 2,
                     self._stroke_value(e.num))
        self._last = p
        # วาดเส้นชั่วคราวบน canvas ให้เห็นทันที — ภาพจริงอัปเดตตอนปล่อยเมาส์
        r = self.brush.get() / 2 * self.scale
        color = "#E63C3C" if self._stroke_value(e.num) else "#111"
        self.canvas.create_line(p0[0] * self.scale, p0[1] * self.scale, e.x, e.y,
                                fill=color, width=r * 2, capstyle="round", tags="stroke")

    def _draw_rubber(self, e):
        self.canvas.delete("rubber")
        if not self._press:
            return
        x0, y0 = self._press[0], self._press[1]
        if abs(e.x - x0) + abs(e.y - y0) > 6:
            self.canvas.create_rectangle(x0, y0, e.x, e.y, outline="#4CC3FF",
                                         width=2, tags="rubber")

    def _end(self, e):
        if self.mode == "select" and self._press and not self._busy:
            x0, y0, btn, shift = self._press
            self._press = None
            self.canvas.delete("rubber")
            if abs(e.x - x0) + abs(e.y - y0) > 6:
                xa, xb = sorted([x0 / self.scale, e.x / self.scale])
                ya, yb = sorted([y0 / self.scale, e.y / self.scale])
                self._select_box((xa, ya, xb, yb), subtract=(btn == 3 or shift))
            else:
                self._select_point((x0 / self.scale, y0 / self.scale),
                                   subtract=(btn == 3 or shift))
            return
        self._press = None
        self._last = None
        if self._stroke_pushed:
            self._stroke_pushed = False
            self._apply_fx()
        self._redraw()

    # -- select (MobileSAM) --------------------------------------------
    def _sam_or_error(self):
        if self._sam is not None:
            return self._sam
        if self._sam_error:
            return None
        try:
            import mobilesam
            if not mobilesam.available():
                raise FileNotFoundError(mobilesam.HINT)
            self._sam = mobilesam.MobileSAM(self.image_path)
            return self._sam
        except (FileNotFoundError, RuntimeError, OSError) as ex:
            self._sam_error = str(ex)
            return None

    def _select_point(self, pos, subtract=False):
        self._run_select([("point", pos, subtract)])

    def _select_box(self, box, subtract=False):
        self._run_select([("box", box, subtract)])

    def _run_select(self, ops):
        sam = self._sam_or_error()
        if sam is None:
            self.info.configure(text=self._sam_error or "จิ้มวัตถุใช้ไม่ได้")
            return
        self._busy = True
        self.info.configure(text="กำลังหาวัตถุ...")
        base = self._base.copy()

        def work():
            try:
                for kind, geom, sub in ops:
                    if kind == "point":
                        found = sam.select(points=[(geom[0], geom[1], not sub)])
                    else:
                        found = sam.select(box=geom)
                    base2 = apply_select(base, found, subtract=sub)
                    base.paste(base2)
            except (ValueError, RuntimeError, OSError) as ex:
                self.after(0, self._select_failed, str(ex))
            else:
                self.after(0, self._select_done, base)

        threading.Thread(target=work, daemon=True).start()

    def _select_done(self, base):
        self._push()
        self._base = base
        self._busy = False
        self._apply_fx()
        self._redraw()

    def _select_failed(self, msg):
        self._busy = False
        self.info.configure(text=f"จิ้มวัตถุล้มเหลว: {msg}")
        self._redraw()

    # -- edit ops ------------------------------------------------------
    def _redraw(self):
        view_mask = self.mask.resize(self.view_size)
        self._photo = ImageTk.PhotoImage(tinted(self.view_base, view_mask))
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)
        if not self._busy and not self._sam_error:
            self.info.configure(text=f"ระบายแล้ว {mask_coverage(self.mask) * 100:.0f}% ของรูป "
                                     f"({self.base.size[0]}x{self.base.size[1]})")

    def on_undo(self):
        if self._busy or not self._undo:
            return
        push_undo(self._redo, self._base)
        self._base = self._undo.pop()
        self._apply_fx()
        self._redraw()

    def on_redo(self):
        if self._busy or not self._redo:
            return
        push_undo(self._undo, self._base)
        self._base = self._redo.pop()
        self._apply_fx()
        self._redraw()

    def on_clear(self):
        if self._busy:
            return
        self._push()
        self._base = Image.new("L", self.base.size, 0)
        self._apply_fx()
        self._redraw()

    def on_invert(self):
        if self._busy:
            return
        self._push()
        self._base = self._base.point(lambda v: 255 - v)
        self._apply_fx()
        self._redraw()

    def on_done(self):
        mask = self.mask
        self.destroy()
        self.on_save(mask)
