"""เจนจ๊าบ GenJab — หน้าต่างโปรแกรมเจนรูปจากข้อความ (รันบนเครื่อง)."""
import functools
import os
import tempfile
import threading
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image
from send2trash import send2trash

# บางชื่อ (OUT_DIR, default_settings, ...) import ไว้ให้ test_app.py / โค้ดเดิมที่เรียกผ่าน app
from appcore import (flatten_alpha, ACCENT, ACCENT_HOVER, BODY_FONT, DEFAULT_PROMPT, EXTEND_DURATIONS, FLOW_EXPORT_SUBDIR,
                     FLOW_URL, GALLERY_LIMIT, HEAD_FONT, KINOLOCAL_EXPORT_SUBDIR, KINOLOCAL_URL,
                     MISSING_TAG, MODE_CONVERT, MODE_EDIT, MODE_TXT, NO_UPSCALER,
                     MODEL_DEFAULTS, MODEL_DEFAULTS_FALLBACK, MODEL_IDS, MODEL_SIZES,
                     LOCAL_OUT_DIR, NAS_OUT_DIR, OUT_DIR, STEPS_MAX, TITLE_FONT, copy_to_flow, copy_to_kinolocal,
                     ctk_image_size, default_settings,
                     build_model_menu, engine_id, engine_label, fit_size, gen_params, load_gallery_thumbs, load_out_dir,
                     load_settings, lora_menu_names, model_id, model_label, next_path, next_paths, next_vid_path,
                     next_vid_paths, normalize_settings, params_to_settings,
                     read_params, save_out_dir, save_png, save_settings, unique_path)
from generate import (DEFAULT_ENGINE, FACE_IMG2IMG_MAX_STRENGTH, EDIT_MAX_REFS, EDIT_MODELS, edit_image, HIRES_SCALE, I2V_MODELS, supports_hires, IP_ADAPTER_MODELS, NO_STYLE, RATIOS, face_engine, supports_ip_adapter,
                      CONTROL_TYPES, CONTROLNET_HINT, list_controlnets, supports_controlnet,
                      RESTYLE_FPS_CHOICES, STYLE_PRESETS, VIDEO_MODELS, GenerationCancelled,
                      GPU_MODES, apply_gpu_mode, current_gpu_mode, gpu_id, gpu_label,
                      apply_style, available_engines, comfy_i2v, comfy_img2img, comfy_txt2img, fit_video_size, img2img, img2vid, img2vid_extend,
                      restyle_video, slideshow, slideshow_out_name,
                      UPSCALE_HINT, list_loras, list_upscalers, lora_compatible, resolve_size, txt2img,
                      txt2img_batch, txt2vid, upscale)
from mask_editor import MaskEditor, mask_coverage
from sysmon import SysMon
import comfy_client
import gallery_index
import gpu_lock
import audio_gen
import local_llm
import meshy_gen
import local3d_gen
from cloud_translate import has_thai
import sd_server

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def gpu_job(fn):
    """งานเธรดแยกที่ใช้การ์ดจอ — รอคิวร่วมกับหน้าเว็บ/MCP ก่อน (โชว์ใน status, กดยกเลิกได้)."""
    @functools.wraps(fn)
    def run(self, *args, **kw):
        waited = []

        def on_wait(info):
            waited.append(1)
            self.after(0, self._gpu_waiting, info)
        try:
            with gpu_lock.LOCK.hold("แอปบนเครื่อง", cancel_event=getattr(self, "cancel_event", None),
                                    on_wait=on_wait):
                if waited:
                    self.after(0, self._gpu_ready)
                return fn(self, *args, **kw)
        except gpu_lock.WaitCancelled:
            self.after(0, self.show_cancelled)
    return run


ALL_MODELS = "ทุกโมเดล"


def plan_label(plan):
    """ข้อความสั้นของแผนขยายขอบ เช่น '16:9 +25% ขวา' — ใช้โชว์ป้าย + ฝัง PNG."""
    aspect = plan.get("aspect") or "สัดส่วนเดิม"
    pct = f"+{round(plan.get('expand', 0.25) * 100):.0f}%"
    pos_th = {"top-left": "ซ้ายบน", "top": "บน", "top-right": "ขวาบน", "left": "ซ้าย",
              "center": "กลาง", "right": "ขวา", "bottom-left": "ซ้ายล่าง",
              "bottom": "ล่าง", "bottom-right": "ขวาล่าง"}
    return f"{aspect} {pct} {pos_th.get(plan.get('position', 'center'), '')}".strip()


class OutpaintDialog(ctk.CTkToplevel):
    """ถามสัดส่วน/ขยาย/ตำแหน่ง แล้วเรียก on_ok(plan dict)."""

    def __init__(self, master, on_ok):
        super().__init__(master)
        self.title("ขยายขอบรูป")
        self.on_ok = on_ok
        self.resizable(False, False)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(14, 6))
        ctk.CTkLabel(row, text="สัดส่วน", font=HEAD_FONT).pack(side="left")
        self.aspect = ctk.CTkSegmentedButton(row, values=["คงเดิม", "1:1", "16:9", "9:16"],
                                             font=BODY_FONT)
        self.aspect.set("คงเดิม")
        self.aspect.pack(side="right")
        row2 = ctk.CTkFrame(self, fg_color="transparent")
        row2.pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(row2, text="ขยาย", font=HEAD_FONT).pack(side="left")
        self.expand = ctk.CTkSegmentedButton(row2, values=["พอดีรูป", "+25%", "+50%"],
                                             font=BODY_FONT)
        self.expand.set("+25%")
        self.expand.pack(side="right")
        row3 = ctk.CTkFrame(self, fg_color="transparent")
        row3.pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(row3, text="ตำแหน่งรูป", font=HEAD_FONT).pack(side="left")
        self.pos = ctk.CTkOptionMenu(row3, values=["กลาง", "ซ้าย", "ขวา", "บน", "ล่าง",
                                                  "ซ้ายบน", "ขวาบน", "ซ้ายล่าง", "ขวาล่าง"],
                                     font=BODY_FONT, width=140)
        self.pos.set("กลาง")
        self.pos.pack(side="right")
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(6, 14))
        ctk.CTkButton(btns, text="ยกเลิก", width=90, fg_color="#555", hover_color="#666",
                      command=self.destroy).pack(side="right")
        ctk.CTkButton(btns, text="ตกลง", width=90, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=self._ok).pack(side="right", padx=(0, 8))
        self.transient(master)
        self.after(50, self.grab_set)

    def _ok(self):
        aspect = self.aspect.get()
        exp = {"พอดีรูป": 0.0, "+25%": 0.25, "+50%": 0.5}[self.expand.get()]
        pos = {"ซ้ายบน": "top-left", "บน": "top", "ขวาบน": "top-right", "ซ้าย": "left",
               "กลาง": "center", "ขวา": "right", "ซ้ายล่าง": "bottom-left",
               "ล่าง": "bottom", "ขวาล่าง": "bottom-right"}[self.pos.get()]
        plan = {"aspect": None if aspect == "คงเดิม" else aspect,
                "expand": exp, "position": pos}
        self.destroy()
        self.on_ok(plan)


def face_img2img_note(strength):
    """ข้อความสถานะตอนคงหน้าเดิมโดยไม่มี IP-Adapter — บอกด้วยถ้าความแรงที่ตั้งถูกลดลง."""
    if round(float(strength), 2) > FACE_IMG2IMG_MAX_STRENGTH:
        return f" (คงหน้าเดิมแบบ img2img — ลดความแรงเหลือ {FACE_IMG2IMG_MAX_STRENGTH})"
    return " (คงหน้าเดิมแบบ img2img)"


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("เจนจ๊าบ GenJab")
        self.geometry("1040x720")
        self.minsize(900, 640)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.main_img = None
        self._blank_img = None  # รูปว่าง 1px ค้างจอตอนโชว์ข้อความ — กัน Tk ลบ pyimage ใต้ label
        self.current_img = None
        self._resize_job = None
        self.thumb_refs = []
        self.current_path = None
        self.current_video = None  # คลิปล่าสุดที่เจน/ใส่เพลง — ปุ่ม "ใส่เพลง" ใช้ตัวนี้
        self.mask_img = None
        self.mask_path = os.path.join(tempfile.gettempdir(), "genjab_mask.png")
        self.edit_refs = []  # รูปอ้างอิงเพิ่มของโหมดแก้รูป
        self._before_edit = None  # โมเดล/ค่าก่อนเข้าโหมดแก้รูป — ออกจากโหมดแล้วคืนให้
        self.outpaint_plan = None  # {"aspect","expand","position"} — ตั้งจากปุ่มขยายขอบ
        self.out_dir = load_out_dir()
        self.switch_requested = False  # launcher (genjab.py) อ่านหลังปิดหน้าต่าง
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        # ---- ซ้าย: แผงควบคุม (2 แท็บ: เจนรูป + ตั้งค่า) ----
        tabs = ctk.CTkTabview(self, width=320, corner_radius=0)
        tabs.grid(row=0, column=0, sticky="ns")
        tabs.add("เจนรูป")
        tabs.add("ตั้งค่า")
        side = ctk.CTkScrollableFrame(tabs.tab("เจนรูป"), width=300, corner_radius=0)
        side.pack(fill="both", expand=True)
        setup = ctk.CTkScrollableFrame(tabs.tab("ตั้งค่า"), width=300, corner_radius=0)
        setup.pack(fill="both", expand=True)


        ctk.CTkLabel(side, text="เจนจ๊าบ", font=TITLE_FONT, text_color=ACCENT).pack(anchor="w", padx=16, pady=(14, 0))
        ctk.CTkLabel(side, text="GenJab — เจนรูปฟรีบนเครื่อง", font=BODY_FONT).pack(anchor="w", padx=16, pady=(0, 6))
        ctk.CTkButton(side, text="สลับไปคลาวด์ (Cloud)", font=BODY_FONT, height=30,
                      fg_color="transparent", border_width=1,
                      command=self.on_switch_backend).pack(fill="x", padx=16, pady=(0, 10))

        self.mode_btn = ctk.CTkSegmentedButton(side, values=[MODE_TXT, MODE_CONVERT, MODE_EDIT],
                                                   font=BODY_FONT, command=self.on_mode_change)
        self.mode_btn.set(MODE_TXT)
        self.mode_btn.pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(side, text="คำบรรยายภาพ (ไทย/English)", font=HEAD_FONT).pack(anchor="w", padx=16)
        self.prompt = ctk.CTkTextbox(side, height=70, font=BODY_FONT)
        self.prompt.pack(fill="x", padx=16, pady=(0, 4))
        self.translate_local = ctk.CTkCheckBox(
            side, text="แปลไทยเป็นอังกฤษในเครื่องก่อนเจน (Qwen3 ไม่ใช้เน็ต)", font=BODY_FONT)
        self.translate_local.select()
        self.translate_local.pack(anchor="w", padx=16, pady=(0, 2))
        self.npu_translate = ctk.CTkCheckBox(
            side, text="แปลด้วย NPU ถ้ามี (ไม่แย่ง VRAM การ์ดจอ)", font=BODY_FONT,
            command=self._apply_npu_env)
        self.npu_translate.pack(anchor="w", padx=16, pady=(0, 8))
        self.prompt.insert("1.0", DEFAULT_PROMPT)

        # แผง ControlNet (โหมดเจนรูป, อยู่แท็บตั้งค่า) — คุมโครงรูปจากรูปอ้างอิง, _apply_mode โชว์/ซ่อน
        self.control_frame = ctk.CTkFrame(setup, fg_color="transparent")
        ctk.CTkLabel(self.control_frame, text="คุมโครงด้วยรูป (ControlNet · SDXL)", font=HEAD_FONT).pack(anchor="w")
        ctl_row = ctk.CTkFrame(self.control_frame, fg_color="transparent")
        ctl_row.pack(fill="x", pady=(0, 4))
        self.control_label = ctk.CTkLabel(ctl_row, text="ไม่ใช้", font=BODY_FONT, anchor="w",
                                          wraplength=150, justify="left")
        self.control_label.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(ctl_row, text="ล้าง", width=50, command=self.on_clear_control).pack(side="right")
        ctk.CTkButton(ctl_row, text="เลือก...", width=70,
                      command=self.on_pick_control).pack(side="right", padx=(0, 6))
        self.control_path = ""
        ctl_row2 = ctk.CTkFrame(self.control_frame, fg_color="transparent")
        ctl_row2.pack(fill="x", pady=(0, 4))
        self.control_type = ctk.CTkOptionMenu(ctl_row2, values=list(CONTROL_TYPES), font=BODY_FONT, width=110)
        self.control_type.set("canny")
        self.control_type.pack(side="left")
        self.control_strength_val = ctk.CTkLabel(ctl_row2, text="0.9", font=BODY_FONT, width=30)
        self.control_strength_val.pack(side="right")
        self.control_strength = ctk.CTkSlider(ctl_row2, from_=0.1, to=1.5, number_of_steps=14, width=110,
                                              command=self.on_control_strength)
        self.control_strength.set(0.9)
        self.control_strength.pack(side="right", padx=(6, 4))

        # แผงโหมดแปลงรูป/แก้รูป — สร้างไว้ก่อน ยังไม่ pack (ให้ _apply_mode โชว์/ซ่อน)
        self.convert_frame = ctk.CTkFrame(side, fg_color="transparent")
        ctk.CTkLabel(self.convert_frame, text="รูปต้นฉบับ", font=HEAD_FONT).pack(anchor="w")
        init_row = ctk.CTkFrame(self.convert_frame, fg_color="transparent")
        init_row.pack(fill="x", pady=(0, 4))
        self.init_label = ctk.CTkLabel(init_row, text="ยังไม่เลือกรูป", font=BODY_FONT, anchor="w",
                                       wraplength=180, justify="left")
        self.init_label.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(init_row, text="เลือก...", width=70, command=self.on_pick_init).pack(side="right")
        self.init_img_path = ""
        # เฉพาะโหมดแก้รูป: วิธีใช้ + รูปอ้างอิงเพิ่ม
        self.refs_frame = ctk.CTkFrame(self.convert_frame, fg_color="transparent")
        ctk.CTkLabel(self.refs_frame, text="พิมพ์คำสั่งในช่องคำบรรยาย เช่น \"ใส่ผ้าพันคอสีแดงให้แมว\" "
                                           "ส่วนที่ไม่ได้สั่งจะคงเดิม",
                     font=BODY_FONT, wraplength=260, justify="left", anchor="w").pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(self.refs_frame, text=f"รูปอ้างอิงเพิ่ม (ไม่เกิน {EDIT_MAX_REFS})",
                     font=HEAD_FONT).pack(anchor="w")
        refs_row = ctk.CTkFrame(self.refs_frame, fg_color="transparent")
        refs_row.pack(fill="x", pady=(0, 6))
        self.refs_label = ctk.CTkLabel(refs_row, text="ไม่ใช้", font=BODY_FONT, anchor="w",
                                       wraplength=130, justify="left")
        self.refs_label.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(refs_row, text="ล้าง", width=50,
                      command=lambda: self._set_refs([])).pack(side="right")
        ctk.CTkButton(refs_row, text="เพิ่ม...", width=70,
                      command=self.on_pick_refs).pack(side="right", padx=(0, 6))
        # เฉพาะโหมดแปลงรูป
        self.restyle_frame = ctk.CTkFrame(self.convert_frame, fg_color="transparent")
        ctk.CTkLabel(self.restyle_frame, text="สไตล์เทศกาล", font=HEAD_FONT).pack(anchor="w")
        self.style = ctk.CTkOptionMenu(self.restyle_frame, values=[NO_STYLE] + list(STYLE_PRESETS),
                                       font=BODY_FONT, width=268)
        self.style.set(NO_STYLE)
        self.style.pack(pady=(0, 4))
        str_row = ctk.CTkFrame(self.restyle_frame, fg_color="transparent")
        str_row.pack(fill="x")
        ctk.CTkLabel(str_row, text="ความแรงแปลงรูป (น้อย = คงเดิม)", font=HEAD_FONT).pack(side="left")
        self.strength_val = ctk.CTkLabel(str_row, text="0.6", font=BODY_FONT, width=30)
        self.strength_val.pack(side="right")
        self.strength = ctk.CTkSlider(self.restyle_frame, from_=0.1, to=0.9, number_of_steps=8,
                                      command=self.on_strength)
        self.strength.set(0.6)
        self.strength.pack(fill="x", pady=(0, 6))
        self.keep_face = ctk.CTkCheckBox(self.restyle_frame, text="คงหน้าเดิม (เฉพาะโมเดล SDXL)",
                                         font=BODY_FONT)
        self.keep_face.pack(anchor="w", pady=(0, 4))
        face_row = ctk.CTkFrame(self.restyle_frame, fg_color="transparent")
        face_row.pack(fill="x")
        ctk.CTkLabel(face_row, text="แรงคงหน้า", font=HEAD_FONT).pack(side="left")
        self.face_strength_val = ctk.CTkLabel(face_row, text="0.6", font=BODY_FONT, width=30)
        self.face_strength_val.pack(side="right")
        self.face_strength = ctk.CTkSlider(self.restyle_frame, from_=0.2, to=1.0, number_of_steps=8,
                                           command=self.on_face_strength)
        self.face_strength.set(0.6)
        self.face_strength.pack(fill="x", pady=(0, 6))
        self.mask_head = ctk.CTkLabel(self.convert_frame, text="แก้เฉพาะจุด (inpaint)", font=HEAD_FONT)
        self.mask_head.pack(anchor="w")
        mask_row = ctk.CTkFrame(self.convert_frame, fg_color="transparent")
        mask_row.pack(fill="x", pady=(0, 6))
        self.mask_label = ctk.CTkLabel(mask_row, text="ไม่ใช้ (ทั้งรูป)", font=BODY_FONT, anchor="w")
        self.mask_label.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(mask_row, text="ล้าง", width=50, command=self.on_clear_mask).pack(side="right")
        self.outpaint_btn = ctk.CTkButton(mask_row, text="ขยายขอบ...", width=80,
                                          command=self.on_outpaint)
        self.outpaint_btn.pack(side="right", padx=(0, 6))
        ctk.CTkButton(mask_row, text="ระบาย...", width=70,
                      command=self.on_paint_mask).pack(side="right", padx=(0, 6))
        self.clip_frame = ctk.CTkFrame(self.convert_frame, fg_color="transparent")  # เฉพาะโหมดแปลงรูป
        ctk.CTkLabel(self.clip_frame, text="ความยาวคลิป (วินาที)", font=HEAD_FONT).pack(anchor="w")
        self.extend_secs = ctk.CTkSegmentedButton(self.clip_frame, values=list(EXTEND_DURATIONS),
                                                  font=BODY_FONT)
        self.extend_secs.set("1")
        self.extend_secs.pack(fill="x", pady=(0, 6))
        self.animate_btn = ctk.CTkButton(self.clip_frame, text="ทำภาพขยับได้ (~2 นาที/คลิป)",
                                         font=("Segoe UI", 13, "bold"), height=36,
                                         fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                         command=self.on_animate)
        self.animate_btn.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(self.clip_frame, text="FPS restyle (ยิ่งน้อยยิ่งเร็ว)", font=HEAD_FONT).pack(anchor="w")
        self.restyle_fps = ctk.CTkSegmentedButton(self.clip_frame,
                                                 values=[str(f) for f in RESTYLE_FPS_CHOICES],
                                                 font=BODY_FONT)
        self.restyle_fps.set("8")
        self.restyle_fps.pack(fill="x", pady=(0, 6))
        self.restyle_btn = ctk.CTkButton(self.clip_frame, text="วิดีโอจริง → 3D การ์ตูน (restyle ทั้งคลิป)",
                                         font=("Segoe UI", 13, "bold"), height=36,
                                         fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                         command=self.on_restyle)
        self.restyle_btn.pack(fill="x", pady=(0, 6))

        ctk.CTkLabel(setup, text="Negative (ดัน CFG > 1 ถึงมีผล)", font=HEAD_FONT).pack(anchor="w", padx=16)
        self.negative = ctk.CTkTextbox(setup, height=44, font=BODY_FONT)
        self.negative.pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(setup, text="โมเดล", font=HEAD_FONT).pack(anchor="w", padx=16)
        self.model = ctk.CTkOptionMenu(setup, values=build_model_menu(), command=self.on_model_change,
                                       font=BODY_FONT, width=268)
        self.model.pack(padx=16, pady=(0, 8))

        ctk.CTkLabel(setup, text="Engine (sd-cli)", font=HEAD_FONT).pack(anchor="w", padx=16)
        self._engine_labels = [engine_label(e) for e in available_engines()]
        self.engine = ctk.CTkOptionMenu(setup, values=self._engine_labels,
                                        font=BODY_FONT, width=268)
        self.engine.set(engine_label(DEFAULT_ENGINE))
        self.engine.pack(padx=16, pady=(0, 8))
        ctk.CTkLabel(setup, text="การ์ดจอ", font=HEAD_FONT).pack(anchor="w", padx=16)
        self._gpu_mode = ""  # ว่าง = ยังไม่เคยเลือกเอง ใช้ตาม run.bat/env
        self.gpu = ctk.CTkOptionMenu(setup, values=[gpu_label(m) for m in GPU_MODES],
                                     command=self.on_gpu_change, font=BODY_FONT, width=268)
        self.gpu.pack(padx=16, pady=(0, 8))
        self.keep_model = ctk.CTkCheckBox(
            setup, text="โหลดโมเดลค้างไว้ (รูปถัดไปเร็วขึ้น · ไม่มีภาพระหว่างเจน)", font=BODY_FONT)
        self.keep_model.select()
        self.keep_model.pack(anchor="w", padx=16, pady=(0, 8))
        self.hires = ctk.CTkCheckBox(
            setup, text=f"hires-fix คมขึ้น ใหญ่ {HIRES_SCALE:g} เท่า (ช้าลง)", font=BODY_FONT)
        self.hires.pack(anchor="w", padx=16, pady=(0, 8))

        self.size_label = ctk.CTkLabel(setup, text="ขนาดรูป (ด้านยาว)", font=HEAD_FONT)
        self.size_label.pack(anchor="w", padx=16)
        self.size = ctk.CTkSegmentedButton(setup, values=["256", "512", "768", "1024"], font=BODY_FONT)
        self.size.set("512")
        self.size.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(setup, text="สัดส่วน (3:4/9:16 แนวตั้ง · 16:9 แนวนอน)", font=HEAD_FONT).pack(anchor="w", padx=16)
        self.ratio = ctk.CTkSegmentedButton(setup, values=sorted(RATIOS), font=BODY_FONT)
        self.ratio.set("1:1")
        self.ratio.pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(setup, text="เฟรมวิดีโอ (เฉพาะโมเดลวิดีโอ)", font=HEAD_FONT).pack(anchor="w", padx=16)
        self.frames = ctk.CTkSegmentedButton(setup, values=["9", "17", "33", "56", "81", "121"],
                                             font=BODY_FONT)
        self.frames.set("17")
        self.frames.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(setup, text="FPS วิดีโอ", font=HEAD_FONT).pack(anchor="w", padx=16)
        self.fps = ctk.CTkSegmentedButton(setup, values=["16", "24"], font=BODY_FONT)
        self.fps.set("24")
        self.fps.pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(setup, text="จำนวนรูป", font=HEAD_FONT).pack(anchor="w", padx=16)
        self.count = ctk.CTkSegmentedButton(setup, values=["1", "2", "4"], font=BODY_FONT)
        self.count.set("1")
        self.count.pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(setup, text="LoRA (ต้องตรงรุ่นโมเดล)", font=HEAD_FONT).pack(anchor="w", padx=16)
        try:
            lora_names = lora_menu_names(list_loras(), keep=load_settings().get("lora"))
        except OSError:
            lora_names = []
        self.lora = ctk.CTkOptionMenu(setup, values=["(ไม่ใช้)"] + lora_names,
                                     font=BODY_FONT, width=268)
        self.lora.pack(padx=16, pady=(0, 8))
        self._lora_names = ["(ไม่ใช้)"] + lora_names
        lora_row = ctk.CTkFrame(setup, fg_color="transparent")
        lora_row.pack(fill="x", padx=16)
        ctk.CTkLabel(lora_row, text="แรง LoRA", font=HEAD_FONT).pack(side="left")
        self.lora_val = ctk.CTkLabel(lora_row, text="1.0", font=BODY_FONT, width=30)
        self.lora_val.pack(side="right")
        self.lora_strength = ctk.CTkSlider(setup, from_=0.1, to=2.0, number_of_steps=19,
                                          command=self.on_lora)
        self.lora_strength.set(1.0)
        self.lora_strength.pack(fill="x", padx=16, pady=(0, 6))

        steps_row = ctk.CTkFrame(setup, fg_color="transparent")
        steps_row.pack(fill="x", padx=16)
        ctk.CTkLabel(steps_row, text="Steps", font=HEAD_FONT).pack(side="left")
        self.steps_val = ctk.CTkLabel(steps_row, text="4", font=BODY_FONT, width=30)
        self.steps_val.pack(side="right")
        self.steps = ctk.CTkSlider(setup, from_=1, to=STEPS_MAX, number_of_steps=STEPS_MAX - 1, command=self.on_steps)
        self.steps.set(4)
        self.steps.pack(fill="x", padx=16, pady=(0, 6))

        cfg_row = ctk.CTkFrame(setup, fg_color="transparent")
        cfg_row.pack(fill="x", padx=16)
        ctk.CTkLabel(cfg_row, text="CFG", font=HEAD_FONT).pack(side="left")
        self.cfg_val = ctk.CTkLabel(cfg_row, text="1.0", font=BODY_FONT, width=30)
        self.cfg_val.pack(side="right")
        self.cfg = ctk.CTkSlider(setup, from_=1.0, to=7.0, number_of_steps=60, command=self.on_cfg)
        self.cfg.set(1.0)
        self.cfg.pack(fill="x", padx=16, pady=(0, 6))

        ctk.CTkLabel(setup, text="Seed (ว่าง = สุ่มใหม่ทุกรูป)", font=HEAD_FONT).pack(anchor="w", padx=16)
        seed_row = ctk.CTkFrame(setup, fg_color="transparent")
        seed_row.pack(fill="x", padx=16, pady=(0, 10))
        self.seed = ctk.CTkEntry(seed_row, font=BODY_FONT, placeholder_text="ว่าง = สุ่ม")
        self.seed.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(seed_row, text="สุ่ม", width=60, command=lambda: self.seed.delete(0, tk.END)).pack(side="right")

        ctk.CTkLabel(setup, text="ที่เก็บรูป", font=HEAD_FONT).pack(anchor="w", padx=16)
        save_row = ctk.CTkFrame(setup, fg_color="transparent")
        save_row.pack(fill="x", padx=16, pady=(0, 10))
        self.out_label = ctk.CTkLabel(save_row, text=self.out_dir, font=BODY_FONT, anchor="w",
                                      wraplength=180, justify="left")
        self.out_label.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(save_row, text="เลือก...", width=70, command=self.on_pick_dir).pack(side="right")

        type_row = ctk.CTkFrame(setup, fg_color="transparent")
        type_row.pack(fill="x", padx=16, pady=(0, 10))
        self.out_entry = ctk.CTkEntry(type_row, font=BODY_FONT,
                                      placeholder_text="วาง path โฟลเดอร์ตรง ๆ ได้")
        self.out_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(type_row, text="ใช้", width=70, command=self.on_use_typed_dir).pack(side="right")

        self.btn = ctk.CTkButton(side, text="เจนรูป", font=("Segoe UI", 15, "bold"), height=42,
                                 fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self.on_generate)
        self.btn.pack(fill="x", padx=16, pady=(0, 8))

        self.cancel_btn = ctk.CTkButton(side, text="ยกเลิก",
                                        font=("Segoe UI", 13, "bold"), height=36,
                                        fg_color="#8A2E2E", hover_color="#A63A3A",
                                        command=self.on_cancel, state="disabled")
        self.cancel_btn.pack(fill="x", padx=16, pady=(0, 8))
        self.cancel_event = None

        self.progress = ctk.CTkProgressBar(side, mode="indeterminate")
        self.progress.pack(fill="x", padx=16, pady=(0, 6))
        self.progress.stop()
        self.status = ctk.CTkLabel(side, text="พร้อม — เลือกโมเดลแล้วกดเจนรูป", font=BODY_FONT,
                                   wraplength=268, justify="left")
        self.status.pack(anchor="w", padx=16, pady=(0, 10))
        self.other_note = ctk.CTkLabel(side, text="", font=BODY_FONT, text_color=ACCENT,
                                       wraplength=268, justify="left")
        gpu_lock.LOCK.watch(sd_server.SERVER.stop, local_llm.LLM.stop)
        self.after(1000, self.tick_gpu_queue)

        ctk.CTkLabel(setup, text="การใช้งานเครื่อง", font=HEAD_FONT).pack(anchor="w", padx=16)
        self.mon = SysMon()
        self.meters = {}
        for key, label in (("cpu", "CPU"), ("gpu", "GPU"), ("ram", "RAM")):
            row = ctk.CTkFrame(setup, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=(0, 2))
            ctk.CTkLabel(row, text=label, font=BODY_FONT, width=34).pack(side="left")
            bar = ctk.CTkProgressBar(row, height=8)
            bar.set(0)
            bar.pack(side="left", fill="x", expand=True, padx=(4, 4))
            val = ctk.CTkLabel(row, text="—", font=BODY_FONT, width=104, anchor="e")
            val.pack(side="right")
            self.meters[key] = (bar, val)

        self.after(2000, self.tick_mon)

        # ---- ขวา: รูป + แกลเลอรี ----
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew", padx=12, pady=12)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        # สองแถว: บน = งานกับรูปที่โชว์, ล่าง = ส่งออก/สื่อ — แถวเดียวล้นหน้าต่างขนาดเริ่ม ปุ่มซ้ายหาย
        topbar = ctk.CTkFrame(main, fg_color="transparent")
        topbar.grid(row=0, column=0, sticky="ew")
        edit_row = ctk.CTkFrame(topbar, fg_color="transparent")
        edit_row.pack(fill="x")
        send_row = ctk.CTkFrame(topbar, fg_color="transparent")
        send_row.pack(fill="x", pady=(4, 0))

        def add(row, text, width, command, **kw):
            b = ctk.CTkButton(row, text=text, font=BODY_FONT, width=width, command=command, **kw)
            b.pack(side="right", padx=(6, 0))
            return b

        add(edit_row, "ลบรูปนี้", 80, self.on_delete, fg_color="#8A2E2E", hover_color="#A63A3A")
        self.bg_btn = add(edit_row, "ตัดพื้นหลัง", 90, self.on_remove_bg)
        self.upscale_btn = add(edit_row, "ขยายรูป", 76, self.on_upscale)
        self.upscaler_menu = ctk.CTkOptionMenu(edit_row, values=self._upscaler_names(),
                                               font=BODY_FONT, width=170, dynamic_resizing=False)
        self.upscaler_menu.pack(side="right", padx=(6, 0))
        add(edit_row, "ใช้ค่ารูปนี้", 86, self.on_reuse_params)
        self.star_btn = ctk.CTkButton(edit_row, text="☆", font=("Segoe UI", 16), width=32,
                                      fg_color="transparent", command=self.on_star)
        self.star_btn.pack(side="left", padx=(0, 4))
        self.img_name = ctk.CTkLabel(edit_row, text="—", font=HEAD_FONT)
        self.img_name.pack(side="left")

        add(send_row, "ส่งไป Flow", 80, self.on_export_flow)
        add(send_row, "ส่งไป KinoLocal", 110, self.on_export_kinolocal)
        self.music_btn = add(send_row, "ใส่เพลง", 66, self.on_add_music)
        self.asr_btn = add(send_row, "ถอดเสียง", 70, self.on_transcribe)
        self.slideshow_btn = add(send_row, "สไลด์โชว์", 76, self.on_slideshow)
        self.meshy_btn = add(send_row, "ส่งไปทำ 3D", 86, self.on_make_3d)
        self._engine3d_labels = [local3d_gen.ENGINE3D_LABELS[e] for e in local3d_gen.ENGINE3D_IDS]
        self.engine3d_menu = ctk.CTkOptionMenu(send_row, values=self._engine3d_labels,
                                               font=BODY_FONT, width=130, dynamic_resizing=False)
        self.engine3d_menu.set(local3d_gen.engine3d_label("meshy"))
        self.engine3d_menu.pack(side="right", padx=(6, 0))
        self.canvas = ctk.CTkLabel(main, text="กด \"เจนรูป\" เพื่อเริ่มต้น", font=("Segoe UI", 14))
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", self.on_canvas_resize)

        find_row = ctk.CTkFrame(main, fg_color="transparent")
        find_row.grid(row=2, column=0, sticky="ew", pady=(8, 4))
        ctk.CTkLabel(find_row, text="รูปที่เคยเจน", font=HEAD_FONT).pack(side="left")
        self.older_btn = ctk.CTkButton(find_row, text="▶", font=BODY_FONT, width=28,
                                       command=lambda: self.turn_gallery_page(1))
        self.older_btn.pack(side="right", padx=(4, 0))
        self.gallery_count = ctk.CTkLabel(find_row, text="", font=BODY_FONT)
        self.gallery_count.pack(side="right", padx=(4, 0))
        self.newer_btn = ctk.CTkButton(find_row, text="◀", font=BODY_FONT, width=28,
                                       command=lambda: self.turn_gallery_page(-1))
        self.newer_btn.pack(side="right", padx=(6, 0))
        self.only_stars = ctk.CTkCheckBox(find_row, text="★ เท่านั้น", font=BODY_FONT, width=80,
                                          checkbox_width=18, checkbox_height=18, command=self.refresh_gallery)
        self.only_stars.pack(side="right", padx=(6, 0))
        self._gallery_models = {ALL_MODELS: ""}
        self.find_model = ctk.CTkOptionMenu(find_row, values=[ALL_MODELS], font=BODY_FONT, width=130,
                                            dynamic_resizing=False, command=lambda _v: self.refresh_gallery())
        self.find_model.pack(side="right", padx=(6, 0))
        self.find_entry = ctk.CTkEntry(find_row, font=BODY_FONT, width=80,
                                       placeholder_text="ค้นหา prompt / LoRA / seed")
        self.find_entry.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.find_entry.bind("<KeyRelease>", self.on_find_key)
        self.find_entry.bind("<Escape>", self.on_find_clear)
        self._find_after = None
        self._find_last = ""
        self._gallery_page = 0
        self._gallery_files = []
        self._stars = set()
        self.gallery = ctk.CTkScrollableFrame(main, orientation="horizontal", height=110)
        self.gallery.grid(row=3, column=0, sticky="ew")
        self._gallery_pending = None
        self.after(100, self._gallery_poll)
        self.refresh_gallery()

        self._restore_settings()
        saved_up = load_settings().get("upscaler", "")
        if saved_up in self._upscaler_names():
            self.upscaler_menu.set(saved_up)

    @staticmethod
    def _upscaler_names():
        return list(list_upscalers()) or [NO_UPSCALER]

    def collect_settings(self):
        """อ่านค่าปัจจุบันจากวิดเจ็ตเป็น dict — ตรงกับค่าที่ใช้เจนจริง."""
        return {
            "prompt": self.prompt.get("1.0", "end").strip(),
            "negative": self.negative.get("1.0", "end").strip(),
            "model": model_id(self.model.get()),
            "size": self.size.get(),
            "ratio": self.ratio.get(),
            "count": self.count.get(),
            "lora": self.lora.get(),
            "lora_strength": round(float(self.lora_strength.get()), 2),
            "steps": int(round(self.steps.get())),
            "cfg": round(float(self.cfg.get()), 1),
            "seed": self.seed.get().strip(),
            "out_dir": self.out_dir,
            "mode": self.mode_btn.get(),
            "init_img": self.init_img_path,
            "style": self.style.get(),
            "strength": round(float(self.strength.get()), 2),
            "keep_face": bool(self.keep_face.get()),
            "face_strength": round(float(self.face_strength.get()), 2),
            "upscaler": self.upscaler_menu.get(),
            "extend_secs": self.extend_secs.get(),
            "engine": engine_id(self.engine.get()),
            "engine3d": local3d_gen.engine3d_id(self.engine3d_menu.get()),
            "keep_model": bool(self.keep_model.get()),
            "translate_local": bool(self.translate_local.get()),
            "npu_translate": bool(self.npu_translate.get()),
            "hires": bool(self.hires.get()),
            "gpu": self._gpu_mode,
        }

    def save_current_settings(self):
        save_settings(self.collect_settings())

    def _restore_settings(self, s=None):
        """ใส่ค่าลงวิดเจ็ต — ไม่ส่ง s = ค่าที่จำไว้ล่าสุด (ตอนเปิดโปรแกรม), ส่ง s = ค่าจากรูป."""
        s = normalize_settings(load_settings() if s is None else s)
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", s["prompt"])
        self.negative.delete("1.0", "end")
        self.negative.insert("1.0", s["negative"])
        self.model.set(model_label(s["model"]))
        self.size.configure(values=MODEL_SIZES[s["model"]])
        self.size.set(s["size"])
        self.ratio.set(s["ratio"])
        self.count.set(s["count"])
        self.lora.set(s["lora"] if s["lora"] in self._lora_names else "(ไม่ใช้)")
        self.lora_strength.set(s["lora_strength"])
        self.lora_val.configure(text=f"{s['lora_strength']:.1f}")
        self.steps.set(s["steps"])
        self.steps_val.configure(text=str(s["steps"]))
        self.cfg.set(s["cfg"])
        self.cfg_val.configure(text=f"{s['cfg']:.1f}")
        self.seed.delete(0, tk.END)
        self.seed.insert(0, s["seed"])
        self.mode_btn.set(s["mode"])
        self.init_img_path = s["init_img"] if s["init_img"] and os.path.isfile(s["init_img"]) else ""
        self.init_label.configure(
            text=os.path.basename(self.init_img_path) if self.init_img_path else "ยังไม่เลือกรูป")
        self.style.set(s["style"])
        self.strength.set(s["strength"])
        self.strength_val.configure(text=f"{s['strength']:.1f}")
        if s["keep_face"]:
            self.keep_face.select()
        else:
            self.keep_face.deselect()
        self.face_strength.set(s["face_strength"])
        self.face_strength_val.configure(text=f"{s['face_strength']:.1f}")
        self.extend_secs.set(s["extend_secs"] if s["extend_secs"] in EXTEND_DURATIONS else "1")
        eng = engine_label(s["engine"])
        self.engine.set(eng if eng in self._engine_labels else engine_label(DEFAULT_ENGINE))
        self._restore_engine3d(s)
        self._restore_gpu(s)
        if s.get("keep_model", True):
            self.keep_model.select()
        else:
            self.keep_model.deselect()
        if s.get("translate_local", True):
            self.translate_local.select()
        else:
            self.translate_local.deselect()
        if s.get("npu_translate", False):
            self.npu_translate.select()
        else:
            self.npu_translate.deselect()
        if s.get("hires", False):
            self.hires.select()
        else:
            self.hires.deselect()
        self._apply_npu_env()
        self._apply_mode()

    def _restore_engine3d(self, s):
        """ตั้งเมนู engine ทำ 3D จาก settings — ค่าพังกลับ local."""
        label = local3d_gen.engine3d_label(s.get("engine3d", "meshy"))
        self.engine3d_menu.set(label if label in self._engine3d_labels
                               else local3d_gen.engine3d_label("meshy"))

    def _restore_gpu(self, s):
        """ตั้งเมนูการ์ดจอ — เคยเลือกไว้ใช้ค่านั้น (ชนะ run.bat), ไม่เคยเลือกโชว์ตาม env ไม่แตะค่า."""
        self._gpu_mode = s.get("gpu", "")
        if self._gpu_mode:
            apply_gpu_mode(self._gpu_mode)
        mode = current_gpu_mode()
        self.gpu.set(gpu_label(mode) if mode else "ตาม GENJAB_BACKEND ที่ตั้งเอง")

    def on_gpu_change(self, choice):
        """เลือกการ์ดจอในเมนู — มีผลกับรูปถัดไป (sd-server เปิดใหม่เองเพราะ argv เปลี่ยน)."""
        self._gpu_mode = apply_gpu_mode(gpu_id(choice))
        self.save_current_settings()
        self.status.configure(text=f"การ์ดจอ: {choice} — ใช้กับรูปถัดไป")

    def on_close(self):
        try:
            self.save_current_settings()
        finally:
            sd_server.SERVER.stop()  # ปิด sd-server ที่โหลดโมเดลค้างไว้ คืน VRAM
            self.destroy()

    def on_switch_backend(self):
        """ปุ่มสลับ backend — บอก launcher (genjab.py) ให้เปิดฝั่งคลาวด์ต่อ."""
        self.switch_requested = True
        self.on_close()

    def on_steps(self, v):
        self.steps_val.configure(text=str(int(round(float(v)))))

    def on_cfg(self, v):
        self.cfg_val.configure(text=f"{float(v):.1f}")

    def on_model_change(self, choice):
        mid = model_id(choice)
        if str(choice).endswith(MISSING_TAG):
            self.status.configure(text="โมเดลนี้ไฟล์ยังไม่ครบ — โหลดใน Amuse หรือวางไฟล์ใน models/ "
                                       "ก่อน ไม่งั้นกดเจนจะ error")
        self.size.configure(values=MODEL_SIZES[mid])
        d = MODEL_DEFAULTS.get(mid, MODEL_DEFAULTS_FALLBACK)
        self.steps.set(d["steps"])
        self.steps_val.configure(text=str(d["steps"]))
        self.size.set(d["size"])
        if "cfg" in d:
            self.cfg.set(d["cfg"])
            self.cfg_val.configure(text=f"{d['cfg']:.1f}")
        for key in ("ratio", "frames", "fps"):
            if key in d:
                getattr(self, key).set(d[key])
        lora = self.lora.get()
        if lora != "(ไม่ใช้)" and not lora_compatible(lora, mid):
            self.lora.set("(ไม่ใช้)")
            self.status.configure(text=f"เอา LoRA {lora} ออกให้แล้ว — ไม่ตรงรุ่นกับโมเดลนี้ (รูปจะเพี้ยน)")
        if mid.startswith("comfy-") and self.lora.get() != "(ไม่ใช้)" \
                and not comfy_client.resolve_comfy_lora(self.lora.get()):
            bad = self.lora.get()
            self.lora.set("(ไม่ใช้)")
            self.status.configure(text=f"เอา LoRA {bad} ออกให้แล้ว — ฝั่ง ComfyUI ใช้ได้เฉพาะ LoRA SDXL ที่มีไฟล์คู่บน server")
        # ชื่อปุ่มเจนตั้งใน _apply_mode()
        if mid in VIDEO_MODELS:
            self.size_label.configure(text="ขนาดวิดีโอ (ด้านยาว)")
        else:
            self.size_label.configure(text="ขนาดรูป (ด้านยาว)")
        self._apply_mode()

    def set_meter(self, key, pct, text):
        bar, val = self.meters[key]
        bar.set(max(0.0, min(1.0, (pct or 0) / 100)))
        val.configure(text=text)

    def tick_gpu_queue(self):
        """ป้ายใต้ status: หน้าเว็บ/MCP กำลังเจนอยู่ — หายเองเมื่อการ์ดจอว่าง."""
        busy = gpu_lock.LOCK.busy
        text = f"● {busy['who']}กำลังเจน {busy['detail']}".strip() if busy else ""
        if text != self.other_note.cget("text"):
            self.other_note.configure(text=text)
            if text:
                self.other_note.pack(anchor="w", padx=16, pady=(0, 10), after=self.status)
            else:
                self.other_note.pack_forget()
        self.after(1000, self.tick_gpu_queue)

    def _gpu_waiting(self, info):
        self._status_before_wait = self.status.cget("text")
        self.status.configure(text=f"รอคิว — {info['who']}กำลังเจนอยู่ เสร็จแล้วเริ่มให้เอง")

    def _gpu_ready(self):
        self.status.configure(text=self._status_before_wait)

    def tick_mon(self):
        try:
            s = self.mon.sample()
        except Exception:  # noqa: BLE001
            s = {}
        cpu, gpu, ram = s.get("cpu"), s.get("gpu"), s.get("ram")
        self.set_meter("cpu", cpu, "—" if cpu is None else f"{cpu:.0f}%")
        if gpu is None:
            self.set_meter("gpu", None, "—")
        elif s.get("vram_total_mb"):
            used = (s.get("vram_used_mb") or 0) / 1024
            self.set_meter("gpu", gpu, f"{gpu:.0f}% {used:.1f}/{s['vram_total_mb'] / 1024:.0f}G")
        else:
            self.set_meter("gpu", gpu, f"{gpu:.0f}%")
        if ram is None:
            self.set_meter("ram", None, "—")
        else:
            used = (s.get("ram_used_mb") or 0) / 1024
            self.set_meter("ram", ram, f"{ram:.0f}% {used:.1f}/{s['ram_total_mb'] / 1024:.0f}G")
        self.after(2000, self.tick_mon)

    def on_canvas_resize(self, event):
        if self.current_img is None:
            return
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(200, self._refit)

    def _refit(self):
        self._resize_job = None
        if self.current_img is not None:
            self.display(self.current_img, self.img_name.cget("text"))

    def on_mode_change(self, choice):
        """เข้าโหมดแก้รูป = สลับไปโมเดลที่แก้รูปได้ให้เอง, ออกจากโหมด = คืนโมเดล/ค่าเดิม."""
        mid = model_id(self.model.get())
        if choice == MODE_EDIT and mid not in EDIT_MODELS:
            self._before_edit = {k: getattr(self, k).get() for k in ("model", "size", "steps", "cfg", "lora")}
            self.lora.set("(ไม่ใช้)")
            label = model_label(EDIT_MODELS[0])
            self.model.set(label)
            self.status.configure(text=f"โหมดแก้รูปใช้โมเดล {label} — สลับให้แล้ว")
            self.on_model_change(label)
        elif choice != MODE_EDIT and self._before_edit:
            old, self._before_edit = self._before_edit, None
            if mid in EDIT_MODELS:
                self.model.set(old["model"])
                self.on_model_change(old["model"])
                for k in ("size", "steps", "cfg", "lora"):
                    getattr(self, k).set(old[k])
                self.on_steps(old["steps"])
                self.on_cfg(old["cfg"])
        self._apply_mode()

    def _apply_mode(self):
        """โชว์/ซ่อนแผงแปลงรูป + เปลี่ยนชื่อปุ่มตามโหมด — ปุ่มโหมดกับ restore ใช้ร่วมกัน."""
        mode = self.mode_btn.get()
        edit = mode == MODE_EDIT
        convert = mode == MODE_CONVERT
        if edit:
            self.restyle_frame.pack_forget()
            self.clip_frame.pack_forget()
            self.refs_frame.pack(fill="x", before=self.mask_head)
        else:
            self.refs_frame.pack_forget()
            self.restyle_frame.pack(fill="x", before=self.mask_head)
            self.clip_frame.pack(fill="x")
        self.outpaint_btn.configure(state="disabled" if edit else "normal")
        if convert or edit:
            self.control_frame.pack_forget()
            self.convert_frame.pack(fill="x", padx=16, pady=(0, 8), before=self.btn)
        else:
            self.convert_frame.pack_forget()
            self.control_frame.pack(fill="x", padx=16, pady=(0, 8), before=self.size_label)
        mid = model_id(self.model.get())
        if mid in VIDEO_MODELS:
            self.btn.configure(text="เจนวิดีโอ")
        else:
            self.btn.configure(text=mode if convert or edit else MODE_TXT)

    def on_strength(self, v):
        self.strength_val.configure(text=f"{float(v):.1f}")

    def on_face_strength(self, v):
        self.face_strength_val.configure(text=f"{float(v):.1f}")

    def on_control_strength(self, v):
        self.control_strength_val.configure(text=f"{float(v):.1f}")

    def on_pick_control(self):
        """เลือกรูปคุมโครง (ControlNet) — canny ใช้รูปถ่ายได้เลย, scribble ใช้ภาพวาดเส้น."""
        if not list_controlnets():
            messagebox.showinfo("ControlNet", f"ยังไม่มีไฟล์ ControlNet — {CONTROLNET_HINT}")
            return
        p = filedialog.askopenfilename(
            parent=self, title="เลือกรูปคุมโครง (ControlNet)",
            filetypes=[("รูปภาพ", "*.png *.jpg *.jpeg *.webp *.bmp"), ("ทั้งหมด", "*.*")])
        if p:
            self.control_path = p
            self.control_label.configure(text=os.path.basename(p))

    def on_clear_control(self):
        self.control_path = ""
        self.control_label.configure(text="ไม่ใช้")

    def on_pick_init(self):
        p = filedialog.askopenfilename(
            parent=self, title="เลือกรูปต้นฉบับ",
            filetypes=[("รูปภาพ", "*.png *.jpg *.jpeg *.webp *.bmp"), ("ทั้งหมด", "*.*")])
        if not p:
            return
        try:
            img = Image.open(p).convert("RGB")
        except Exception as e:  # noqa: BLE001
            self.status.configure(text=f"เปิดรูปไม่ได้: {e}")
            return
        self.init_img_path = p
        self.init_label.configure(text=os.path.basename(p))
        self.on_clear_mask()  # มาสก์เก่าระบายไว้กับรูปอื่น
        self.current_path = None  # กันปุ่มลบไปลบรูปต้นฉบับของ user
        self.display(img, os.path.basename(p))

    def on_pick_refs(self):
        """เลือกรูปอ้างอิงเพิ่มของโหมดแก้รูป (เลือกทีเดียวหลายรูปได้)."""
        ps = filedialog.askopenfilenames(
            parent=self, title="เลือกรูปอ้างอิงเพิ่ม",
            filetypes=[("รูปภาพ", "*.png *.jpg *.jpeg *.webp *.bmp"), ("ทั้งหมด", "*.*")])
        if ps:
            self._set_refs(self.edit_refs + [p for p in ps if p not in self.edit_refs])

    def _set_refs(self, paths):
        if len(paths) > EDIT_MAX_REFS:
            self.status.configure(text=f"รูปอ้างอิงเพิ่มได้ไม่เกิน {EDIT_MAX_REFS} รูป — ใช้ {EDIT_MAX_REFS} รูปแรก")
        self.edit_refs = list(paths)[:EDIT_MAX_REFS]
        self.refs_label.configure(
            text="\n".join(os.path.basename(p) for p in self.edit_refs) or "ไม่ใช้")

    def on_lora(self, v):
        self.lora_val.configure(text=f"{float(v):.1f}")

    def apply_out_dir(self, d):
        """ตรวจแล้วใช้โฟลเดอร์เก็บรูป คืน True ถ้าสำเร็จ — ปุ่มเลือก/พิมพ์เองใช้ร่วมกัน."""
        d = os.path.normpath(d)
        if not os.path.isdir(d):
            self.status.configure(text="โฟลเดอร์นี้ไม่มี — ตรวจ path อีกครั้ง")
            return False
        self.out_dir = d
        save_out_dir(self.out_dir)
        self.out_label.configure(text=self.out_dir)
        self.status.configure(text=f"ที่เก็บรูป: {self.out_dir}")
        self.refresh_gallery()
        return True

    def on_pick_dir(self):
        start = self.out_dir if os.path.isdir(self.out_dir) else None
        d = filedialog.askdirectory(parent=self, initialdir=start,
                                    title="เลือกที่เก็บรูป", mustexist=True)
        if not d:
            return
        self.apply_out_dir(d)

    def on_use_typed_dir(self):
        d = self.out_entry.get().strip().strip('"')
        if not d:
            self.status.configure(text="วาง path โฟลเดอร์ก่อนแล้วกด ใช้")
            return
        if self.apply_out_dir(d):
            self.out_entry.delete(0, tk.END)

    def on_generate(self):
        prompt = self.prompt.get("1.0", "end").strip()
        if not prompt:
            messagebox.showwarning("เตือน", "พิมพ์คำบรรยายก่อน")
            return
        negative_raw = self.negative.get("1.0", "end").strip()
        if (self.translate_local.get() and (has_thai(prompt) or has_thai(negative_raw))
                and self.btn.cget("state") != "disabled"):
            # แปลในเธรดแยก แล้วใส่คำแปลกลับช่องเดิม จากนั้นเรียกเจนซ้ำ (รอบนั้นไม่มีอักษรไทยแล้ว)
            if not local_llm.available():
                messagebox.showwarning("เตือน", f"{local_llm.missing_hint()} — หรือเอาติ๊กแปลไทยออกแล้วพิมพ์อังกฤษเอง")
                return
            self.btn.configure(state="disabled")
            self.status.configure(text="กำลังแปลไทย→อังกฤษในเครื่อง...")
            self.progress.start()
            threading.Thread(target=self.work_translate, args=(prompt, negative_raw), daemon=True).start()
            return
        steps = int(round(self.steps.get()))
        try:
            size = int(self.size.get())
        except ValueError:
            size = 512
        cfg = round(float(self.cfg.get()), 1)
        seed_txt = self.seed.get().strip()
        seed = int(seed_txt) if seed_txt.lstrip("-").isdigit() else None
        negative = self.negative.get("1.0", "end").strip()
        model = model_id(self.model.get())
        engine = engine_id(self.engine.get())
        face_note = ""
        ratio = self.ratio.get()
        if ratio not in RATIOS:
            ratio = "1:1"
        lora = self.lora.get()
        if lora == "(ไม่ใช้)":
            lora = None
        lora_strength = round(float(self.lora_strength.get()), 2)
        if lora and not lora_compatible(lora, model):
            messagebox.showwarning("เตือน", f"LoRA {lora} ไม่ตรงรุ่นกับโมเดลนี้ — ใส่ไปรูปจะเพี้ยน "
                                            "เลือก (ไม่ใช้) หรือ LoRA ของรุ่นนี้ก่อน")
            return
        convert = self.mode_btn.get() == MODE_CONVERT
        edit = self.mode_btn.get() == MODE_EDIT
        init_path = self.init_img_path.strip() if convert or edit else ""
        keep_face = bool(self.keep_face.get()) if convert else False
        if convert:
            if model in VIDEO_MODELS:
                messagebox.showwarning("เตือน", "โหมดแปลงรูปใช้กับโมเดลรูปเท่านั้น — เปลี่ยนโมเดลก่อน")
                return
            if keep_face and not supports_ip_adapter(model):
                messagebox.showwarning("เตือน", "คงหน้าเดิมใช้ได้กับโมเดล SDXL เท่านั้น — เปลี่ยนเป็น SDXL-Turbo/Base หรือเอาติ๊กออก")
                return
            if keep_face and not model.startswith("comfy-"):
                # Amuse 4.0 ถอด --ip-adapter ออก → สลับไป engine ที่ยังมี (เช่น 1106) ให้เอง;
                # ถ้าไม่มีเลย img2img จะคงหน้าแบบ strength ต่ำด้วยบิลด์ที่เลือกแทน
                try:
                    face_eng, _ = face_engine(engine, model)
                except FileNotFoundError as e:
                    messagebox.showwarning("เตือน", str(e))
                    return
                except RuntimeError as e:
                    if "sdcli-1106" in str(e):
                        face_note = face_img2img_note(self.strength.get())
                    else:
                        messagebox.showwarning("เตือน", str(e))
                        return
                else:
                    if face_eng != engine:
                        face_note = f" (คงหน้าเดิมใช้ {engine_label(face_eng)})"
                        engine = face_eng
            if not init_path or not os.path.isfile(init_path):
                messagebox.showwarning("เตือน", "เลือกรูปต้นฉบับก่อน (ปุ่ม เลือก...)")
                return
        if edit:
            if model not in EDIT_MODELS:
                names = ", ".join(model_label(m) for m in EDIT_MODELS)
                messagebox.showwarning("เตือน", f"โหมดแก้รูปใช้ได้กับ {names} — เปลี่ยนโมเดลก่อน")
                return
            if lora:
                messagebox.showwarning("เตือน", "โหมดแก้รูปยังใช้ LoRA ไม่ได้ — เลือก (ไม่ใช้) ก่อน")
                return
            if not init_path or not os.path.isfile(init_path):
                messagebox.showwarning("เตือน", "เลือกรูปต้นฉบับก่อน (ปุ่ม เลือก...)")
                return
        try:
            count = int(self.count.get())
        except ValueError:
            count = 1
        control = None
        use_control = (not convert and not edit and getattr(self, "control_path", "")
                       and model not in VIDEO_MODELS and not model.startswith("comfy-"))
        if use_control:
            if not supports_controlnet(model):
                messagebox.showwarning("เตือน", "ControlNet ใช้ได้กับโมเดล SDXL เท่านั้น — "
                                                "เปลี่ยนเป็น SDXL-Turbo/Base หรือกด ล้าง")
                return
            control = {"image": self.control_path, "type": self.control_type.get(),
                       "strength": round(float(self.control_strength.get()), 2)}
        meta = self.collect_settings()
        save_settings(meta)  # จำ engine ที่ผู้ใช้เลือก ไม่ใช่ตัวที่สลับให้ตอนคงหน้าเดิม
        hires = HIRES_SCALE if meta["hires"] and not convert and not edit and supports_hires(model) else None
        hires_note = " (โมเดล/โหมดนี้ใช้ hires-fix ไม่ได้ — ข้ามให้)" if meta["hires"] and not hires else ""
        meta["hires"] = bool(hires)  # PNG ฝังตามที่ใช้จริง
        meta["engine"] = engine  # PNG ฝัง engine ที่เจนจริง
        th_prompt, en_prompt = getattr(self, "_last_translation", ("", ""))
        if th_prompt and en_prompt == meta["prompt"]:
            meta["prompt_th"] = th_prompt  # ค้นหาในแกลเลอรีด้วยคำไทยที่พิมพ์ไว้ได้
        self.cancel_event = threading.Event()
        self.cancel_btn.configure(state="normal")
        try:
            frames = int(self.frames.get())
        except ValueError:
            frames = 17
        try:
            fps = int(self.fps.get())
        except ValueError:
            fps = 24
        if model in VIDEO_MODELS:
            if lora:
                messagebox.showwarning("เตือน", "โมเดลวิดีโอไม่รองรับ LoRA — เลือก (ไม่ใช้) ก่อน")
                return
            w, h = resolve_size(size, ratio)
            self.btn.configure(state="disabled")
            self.status.configure(text="กำลังเจนวิดีโอ..." if count <= 1 else f"กำลังเจน {count} คลิป...")
            self.progress.start()
            threading.Thread(target=self.work_video,
                             args=(prompt, steps, seed, w, h, frames, fps, cfg, negative, model, count,
                                             self.cancel_event),
                             kwargs={"engine": engine},
                             daemon=True).start()
            return
        if model.startswith("comfy-"):
            if lora and not comfy_client.resolve_comfy_lora(lora):
                messagebox.showwarning("เตือน", f"LoRA {lora} ยังใช้กับ ComfyUI ไม่ได้ — เลือก LoRA SDXL ที่มีไฟล์คู่บน server หรือ (ไม่ใช้)")
                return
            self.btn.configure(state="disabled")
            if convert:
                styled_prompt, styled_negative = apply_style(prompt, negative, self.style.get())
                strength = round(float(self.strength.get()), 2)
                mask = self.mask_path if self.mask_img is not None else None
                if mask:
                    self.mask_img.save(mask)
                    meta["inpaint"] = True
                self.status.configure(text="กำลังแปลงรูปผ่าน ComfyUI..." if count <= 1 else f"กำลังแปลง {count} รูปผ่าน ComfyUI...")
                self.progress.start()
                threading.Thread(target=self.work_comfy_img2img,
                                 args=(init_path, styled_prompt, strength, steps, seed, size,
                                       cfg, styled_negative, model, count,
                                       lora, lora_strength, mask, self.cancel_event),
                                 kwargs={"meta": meta}, daemon=True).start()
                return
            self.status.configure(text="กำลังเจนผ่าน ComfyUI..." if count <= 1 else f"กำลังเจน {count} รูปผ่าน ComfyUI...")
            self.progress.start()
            threading.Thread(target=self.work_comfy,
                             args=(prompt, steps, seed, size, cfg, negative, model, count, ratio,
                                   lora, lora_strength, self.cancel_event),
                             kwargs={"meta": meta}, daemon=True).start()
            return
        self.btn.configure(state="disabled")
        if edit:
            mask = self.mask_path if self.mask_img is not None else None
            if mask:
                self.mask_img.save(mask)
                meta["inpaint"] = True
            refs = list(self.edit_refs)
            if refs:
                meta["edit_refs"] = refs
            self.status.configure(text=("กำลังแก้รูป..." if count <= 1 else f"กำลังแก้ {count} รูป...")
                                  + hires_note)
            self.progress.start()
            threading.Thread(target=self.work_edit,
                             args=(init_path, prompt, refs, mask, steps, seed, size, cfg,
                                   negative, model, count, self.cancel_event),
                             kwargs={"meta": meta, "engine": engine}, daemon=True).start()
            return
        if convert:
            strength = round(float(self.strength.get()), 2)
            styled_prompt, styled_negative = apply_style(prompt, negative, self.style.get())
            face_ref = init_path if keep_face else None
            face_strength = round(float(self.face_strength.get()), 2)
            mask = self.mask_path if self.mask_img is not None else None
            if mask:
                self.mask_img.save(mask)
                meta["inpaint"] = True
            plan = self.outpaint_plan if self.mask_img is None else None
            if plan:
                if face_ref:
                    messagebox.showwarning("เตือน", "ขยายขอบใช้พร้อมคงหน้าเดิมไม่ได้ — เอาติ๊กออกก่อน")
                    self.btn.configure(state="normal")
                    return
                if strength == 0.6:  # ค่าเริ่มอ่อนไปสำหรับเติมพื้นที่ใหม่
                    strength = 0.9
                meta["outpaint"] = plan_label(plan)
            verb = "ขยายขอบ" if plan else ("แก้เฉพาะจุด" if mask else "แปลง")
            self.status.configure(text=(f"กำลัง{verb}รูป..." if count <= 1 else f"กำลัง{verb} {count} รูป...")
                                  + face_note + hires_note)
            self.progress.start()
            threading.Thread(target=self.work_img2img,
                             args=(init_path, styled_prompt, steps, seed, size, strength, cfg,
                                   styled_negative, model, count, lora, lora_strength,
                                   face_ref, face_strength,
                                   self.cancel_event),
                             kwargs={"mask": mask, "meta": meta, "engine": engine,
                                     "outpaint": plan},
                             daemon=True).start()
            return
        self.status.configure(text=("กำลังเจน..." if count <= 1 else f"กำลังเจน {count} รูป...")
                              + (" (hires สองรอบ)" if hires else hires_note))
        self.progress.start()
        if control:
            meta["controlnet"] = f"{control['type']} {control['strength']:g}"
        threading.Thread(target=self.work, args=(prompt, steps, seed, size, cfg, negative, model, count, ratio,
                                                 lora, lora_strength, self.cancel_event),
                         kwargs={"meta": meta, "engine": engine, "control": control,
                                 "hires": hires}, daemon=True).start()

    def on_animate(self):
        prompt = self.prompt.get("1.0", "end").strip()
        if not prompt:
            messagebox.showwarning("เตือน", "พิมพ์คำบรรยายก่อน (บอกด้วยว่าอยากให้อะไรขยับ)")
            return
        model = model_id(self.model.get())
        if model not in I2V_MODELS:
            messagebox.showwarning("เตือน", "ทำภาพขยับได้เฉพาะโมเดลวิดีโอ (Wan2.2 5B / Wan2.2 14B ComfyUI) — เปลี่ยนโมเดลก่อน")
            return
        init_path = self.init_img_path.strip()
        if not init_path or not os.path.isfile(init_path):
            messagebox.showwarning("เตือน", "เลือกรูปต้นฉบับก่อน (ปุ่ม เลือก...)")
            return
        steps = int(round(self.steps.get()))
        try:
            size = int(self.size.get())
        except ValueError:
            size = 512
        cfg = round(float(self.cfg.get()), 1)
        seed_txt = self.seed.get().strip()
        seed = int(seed_txt) if seed_txt.lstrip("-").isdigit() else None
        negative = self.negative.get("1.0", "end").strip()
        try:
            frames = int(self.frames.get())
        except ValueError:
            frames = 17
        try:
            fps = int(self.fps.get())
        except ValueError:
            fps = 16
        try:
            target_secs = int(self.extend_secs.get())
        except ValueError:
            target_secs = 1
        styled_prompt, styled_negative = apply_style(prompt, negative, self.style.get())
        engine = engine_id(self.engine.get())
        self.save_current_settings()
        self.cancel_event = threading.Event()
        self.cancel_btn.configure(state="normal")
        self.btn.configure(state="disabled")
        self.animate_btn.configure(state="disabled")
        self.restyle_btn.configure(state="disabled")
        if target_secs > 1:
            self.status.configure(text=f"กำลังทำภาพขยับยาว ~{target_secs} วิ (หลายท่อน นานหลายนาที)...")
        else:
            self.status.configure(text="กำลังทำภาพขยับ...")
        self.progress.start()
        threading.Thread(target=self.work_animate,
                         args=(init_path, styled_prompt, steps, seed, size, frames, fps,
                               cfg, styled_negative, model, target_secs, self.cancel_event),
                         kwargs={"engine": engine},
                         daemon=True).start()

    def _seg_progress(self, i, n):
        self.status.configure(text=f"กำลังเจนท่อน {i}/{n}...")

    @gpu_job
    def work_animate(self, init_path, prompt, steps, seed, size, frames, fps, cfg,
                     negative, model, target_secs=1, cancel_event=None, engine=None):
        path = None
        try:
            out_dir = self.out_dir
            os.makedirs(out_dir, exist_ok=True)
            with Image.open(init_path) as im:
                w, h = fit_video_size(im.size[0], im.size[1], size)
            path = next_vid_path(out_dir)
            if target_secs > 1:
                out, seeds = img2vid_extend(
                    init_path, prompt, model=model, size=size, frames=frames, fps=fps,
                    steps=steps, guidance=cfg, seed=seed, negative=negative,
                    target_secs=target_secs, output=path,
                    on_segment=lambda i, n: self.after(0, self._seg_progress, i, n),
                    cancel_event=cancel_event, engine=engine)
                self.after(0, self.show_video_result, [(out, seeds[-1])], w, h, frames,
                           f"ยาว ~{target_secs} วิ {len(seeds)} ท่อน (seed {seeds[0]}–{seeds[-1]})")
                return
            if model == "wan22-14b-comfy":
                path = os.path.splitext(path)[0] + ".mp4"
                out, used_seed = comfy_i2v(
                    init_path, prompt, model=model, size=size,
                    frames=frames, fps=fps, steps=steps, guidance=cfg,
                    seed=seed, negative=negative, output=path,
                    cancel_event=cancel_event)
            else:
                out, used_seed = img2vid(init_path, prompt, model=model, size=size,
                                         frames=frames, fps=fps, steps=steps, guidance=cfg,
                                         seed=seed, negative=negative, output=path,
                                         cancel_event=cancel_event, engine=engine)
            self.after(0, self.show_video_result, [(out, used_seed)], w, h, frames)
        except GenerationCancelled:
            if path:
                try:
                    if os.path.isfile(path):
                        os.remove(path)
                except OSError:
                    pass
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def on_restyle(self):
        prompt = self.prompt.get("1.0", "end").strip()
        model = model_id(self.model.get())
        if model in VIDEO_MODELS or model.startswith("comfy-"):
            messagebox.showwarning("เตือน", "restyle ใช้โมเดลรูปเท่านั้น — เปลี่ยนเป็น SD-Turbo/SDXL/Anima ก่อน")
            return
        src = filedialog.askopenfilename(
            title="เลือกวิดีโอต้นฉบับ",
            filetypes=[("วิดีโอ", "*.mp4 *.avi *.webm *.mov *.mkv"), ("ทั้งหมด", "*.*")])
        if not src:
            return
        steps = int(round(self.steps.get()))
        try:
            size = int(self.size.get())
        except ValueError:
            size = 512
        try:
            fps = int(self.restyle_fps.get())
        except ValueError:
            fps = 8
        cfg = round(float(self.cfg.get()), 1)
        seed_txt = self.seed.get().strip()
        seed = int(seed_txt) if seed_txt.lstrip("-").isdigit() else None
        negative = self.negative.get("1.0", "end").strip()
        strength = round(float(self.strength.get()), 2)
        styled_prompt, styled_negative = apply_style(prompt, negative, self.style.get())
        est = max(1, round(120 * fps))
        if not messagebox.askokcancel(
                "ยืนยัน restyle",
                f"คลิป 2 นาทีที่ {fps}fps ≈ {est} เฟรม (หลายชั่วโมง)\n"
                "แนะนำลองคลิปสั้น 5 วิก่อน — กด OK เพื่อเริ่ม"):
            return
        self.save_current_settings()
        self.cancel_event = threading.Event()
        self.cancel_btn.configure(state="normal")
        self.btn.configure(state="disabled")
        self.animate_btn.configure(state="disabled")
        self.restyle_btn.configure(state="disabled")
        self.status.configure(text="กำลังแตกเฟรมวิดีโอ...")
        self.progress.start()
        threading.Thread(target=self.work_restyle,
                         args=(src, styled_prompt, steps, seed, size, fps, strength,
                               cfg, styled_negative, model, self.cancel_event),
                         daemon=True).start()

    def _restyle_progress(self, i, n):
        self.status.configure(text=f"กำลัง restyle เฟรม {i}/{n}...")

    @gpu_job
    def work_restyle(self, src, prompt, steps, seed, size, fps, strength, cfg,
                     negative, model, cancel_event=None):
        path = None
        try:
            out_dir = self.out_dir
            os.makedirs(out_dir, exist_ok=True)
            path = next_vid_path(out_dir)
            out, used_seed, n = restyle_video(
                src, prompt, model=model, size=size, fps=fps, strength=strength,
                steps=steps, guidance=cfg, seed=seed, negative=negative,
                output=path,
                on_frame=lambda i, total: self.after(0, self._restyle_progress, i, total),
                cancel_event=cancel_event)
            self.after(0, self.show_restyle_result, out, used_seed, n)
        except GenerationCancelled:
            if path:
                try:
                    if os.path.isfile(path):
                        os.remove(path)
                except OSError:
                    pass
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def show_restyle_result(self, path, used_seed, nframes):
        name = os.path.basename(path)
        self.show_canvas_text(f"วิดีโอ restyle เสร็จแล้ว\n{name}\nเปิดด้วย player ดูได้เลย", name)
        self.status.configure(text=f"เสร็จ! {name} {nframes} เฟรม (seed {used_seed})")
        self.seed.delete(0, tk.END)
        self._gen_done()
        self.progress.stop()

    def on_cancel(self):
        """User pressed cancel - tell the worker to kill sd-cli and end as cancelled."""
        if self.cancel_event is None:
            return
        self.cancel_event.set()
        self.status.configure(text="กำลังยกเลิก...")


    @gpu_job
    def work_translate(self, prompt, negative):
        """แปลไทย→อังกฤษ (เธรดแยก) แล้วส่งผลกลับเธรด Tk."""
        try:
            en_p = local_llm.translate(prompt)
            en_n = local_llm.translate(negative) if negative else ""
            self.after(0, self._translated, prompt, en_p, en_n)
        except Exception as e:  # noqa: BLE001
            self.after(0, self._translate_failed, str(e))

    def _translated(self, th_prompt, en_prompt, en_negative):
        """ใส่คำแปลแทนข้อความไทยในช่อง แล้วเจนต่อทันที — ต้นฉบับไทยโชว์ใน status."""
        self.progress.stop()
        self.btn.configure(state="normal")
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", en_prompt)
        if en_negative:
            self.negative.delete("1.0", "end")
            self.negative.insert("1.0", en_negative)
        self._last_translation = (th_prompt.strip(), en_prompt.strip())
        self.on_generate()
        st = self.status.cget("text")
        self.status.configure(text=f"แปลแล้ว: {th_prompt[:40]} → {en_prompt[:60]} · {st}")

    def _translate_failed(self, msg):
        self.progress.stop()
        self.btn.configure(state="normal")
        self.status.configure(text="แปลไม่สำเร็จ")
        messagebox.showerror("แปลไม่สำเร็จ", msg)

    def on_add_music(self):
        """ใส่เพลงประกอบให้คลิป — ใช้คลิปล่าสุด ไม่มีให้เลือกไฟล์, ถามคำบรรยายเพลง แล้วเจนในเธรดแยก."""
        if self.btn.cget("state") == "disabled":
            self.status.configure(text="รองานที่ทำอยู่เสร็จก่อน")
            return
        if not audio_gen.available():
            hint = audio_gen.MUSIC_HINT if audio_gen.audiocpp_dir() else audio_gen.RUNTIME_HINT
            messagebox.showinfo("ใส่เพลง", hint)
            return
        video = self.current_video if self.current_video and os.path.isfile(self.current_video) else ""
        if not video:
            video = filedialog.askopenfilename(
                parent=self, title="เลือกคลิปที่จะใส่เพลง",
                filetypes=[("วิดีโอ", "*.webm *.mp4"), ("ทั้งหมด", "*.*")])
            if not video:
                return
        dlg = ctk.CTkInputDialog(
            title="ใส่เพลงประกอบคลิป",
            text=f"คลิป: {os.path.basename(video)}\nบรรยายเพลง (ไทยหรืออังกฤษ)\n"
                 "เช่น เพลงไทยเดิม ระนาด สนุกสนาน / calm lofi piano")
        desc = (dlg.get_input() or "").strip()
        if not desc:
            return
        if has_thai(desc) and not self.translate_local.get():
            messagebox.showwarning("เตือน", "คำบรรยายเพลงเป็นภาษาไทย — ติ๊ก \"แปลไทยเป็นอังกฤษในเครื่อง\" "
                                            "หรือพิมพ์เป็นภาษาอังกฤษ")
            return
        self.btn.configure(state="disabled")
        self.music_btn.configure(state="disabled")
        self.cancel_event = threading.Event()
        self.cancel_btn.configure(state="normal")
        self.status.configure(text=f"กำลังเจนเพลงให้ {os.path.basename(video)}... (ยกเลิกได้หลังเพลงเสร็จ)")
        self.progress.start()
        threading.Thread(target=self.work_music, args=(video, desc, self.cancel_event),
                         daemon=True).start()

    @gpu_job
    def work_music(self, video, desc, cancel_event=None):
        try:
            prompt = local_llm.translate(desc) if has_thai(desc) else desc
            out, secs = audio_gen.add_music_to_clip(video, prompt, cancel_event=cancel_event)
            self.after(0, self.show_music_result, out, secs, prompt)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def show_music_result(self, out, secs, prompt):
        name = os.path.basename(out)
        self.current_video = out
        self.show_canvas_text(f"ใส่เพลงแล้ว\n{name}\nเปิดด้วย player ฟังได้เลย", name)
        self.status.configure(text=f"เสร็จ! {name} ({secs:.1f} วิ) เพลง: {prompt[:70]}")
        self._gen_done()
        self.progress.stop()

    def on_slideshow(self):
        """ทำสไลด์โชว์จากรูปหลายใบ — เลือกไฟล์หลายรูป ถามวินาทีต่อรูป แล้วทำในเธรดแยก."""
        if self.btn.cget("state") == "disabled":
            self.status.configure(text="รองานที่ทำอยู่เสร็จก่อน")
            return
        files = filedialog.askopenfilenames(
            parent=self, title="เลือกรูปทำสไลด์โชว์ (หลายรูปได้)",
            filetypes=[("รูป", "*.png *.jpg *.jpeg *.webp *.bmp"), ("ทั้งหมด", "*.*")])
        if not files:
            return
        dlg = ctk.CTkInputDialog(title="สไลด์โชว์",
                                 text=f"{len(files)} รูป\nวินาทีต่อรูป (0.5-30)")
        secs_txt = (dlg.get_input() or "").strip() or "3"
        try:
            secs = float(secs_txt)
        except ValueError:
            messagebox.showwarning("เตือน", f"วินาทีต่อรูปต้องเป็นตัวเลข (ได้ {secs_txt})")
            return
        if not 0.5 <= secs <= 30:
            messagebox.showwarning("เตือน", f"วินาทีต่อรูปต้องอยู่ 0.5..30 (ได้ {secs_txt})")
            return
        self.btn.configure(state="disabled")
        self.slideshow_btn.configure(state="disabled")
        self.cancel_event = threading.Event()
        self.status.configure(text=f"กำลังทำสไลด์โชว์ {len(files)} รูป...")
        self.progress.start()
        threading.Thread(target=self.work_slideshow,
                         args=(list(files), secs, self.cancel_event), daemon=True).start()

    def work_slideshow(self, images, secs, cancel_event=None):
        try:
            out_dir = self.out_dir
            os.makedirs(out_dir, exist_ok=True)
            try:
                size = int(self.size.get())
            except ValueError:
                size = 1024
            out = slideshow(images, output=unique_path(out_dir, slideshow_out_name(images[0])),
                            secs_per_image=secs, size=size)
            self.after(0, self.show_slideshow_result, out, len(images), secs)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def show_slideshow_result(self, out, n, secs):
        name = os.path.basename(out)
        self.current_video = out
        self.show_canvas_text(f"สไลด์โชว์เสร็จ\n{name}\nกดใส่เพลงเพิ่มเสียงได้", name)
        self.status.configure(text=f"เสร็จ! {name} ({n} รูป รูปละ {secs:g} วิ)")
        self._gen_done()
        self.progress.stop()

    def _preview_cb(self, job_event):
        """callback ดูรูประหว่างเจน (เรียกจากเธรดเจน) — ส่งต่อให้เธรด Tk วาด เฉพาะงานที่ยังรันอยู่."""
        def cb(img):
            self.after(0, self._show_preview, img, job_event)
        return cb

    def _show_preview(self, img, job_event):
        """วาดรูประหว่างเจนบนจอใหญ่ — งานจบ/ยกเลิกแล้ว (cancel_event เปลี่ยน) ไม่วาดทับรูปผลลัพธ์;
        ไม่แตะ current_img/current_path (ปุ่มลบ/ส่งต่อยังชี้รูปเดิม)."""
        if job_event is None or self.cancel_event is not job_event:
            return
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if cw < 50 or ch < 50:
            cw, ch = 560, 560
        try:
            scaling = ctk.ScalingTracker.get_widget_scaling(self.canvas)
        except Exception:  # noqa: BLE001
            scaling = 1.0
        self.preview_img = ctk.CTkImage(light_image=img, dark_image=img,
                                        size=ctk_image_size(img.size[0], img.size[1], cw, ch, scaling))
        self.canvas.configure(image=self.preview_img, text="")
        self.img_name.configure(text="กำลังเจน... (ภาพตัวอย่างระหว่างทาง)")

    def _gen_done(self):
        """Restore buttons after finish/fail/cancel - gen back on, cancel off."""
        self.btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.animate_btn.configure(state="normal")
        self.restyle_btn.configure(state="normal")
        self.upscale_btn.configure(state="normal")
        if hasattr(self, "music_btn"):
            self.music_btn.configure(state="normal")
        if hasattr(self, "slideshow_btn"):
            self.slideshow_btn.configure(state="normal")
        if hasattr(self, "meshy_btn"):
            self.meshy_btn.configure(state="normal")
        if hasattr(self, "bg_btn"):
            self.bg_btn.configure(state="normal")
        if hasattr(self, "asr_btn"):
            self.asr_btn.configure(state="normal")
        self.cancel_event = None
        self.progress.stop()


    def show_cancelled(self):
        """Job was cancelled - show status instead of error popup."""
        self.status.configure(text="ยกเลิกแล้ว")
        self._gen_done()


    @gpu_job
    def work_video(self, prompt, steps, seed, width, height, frames, fps, cfg, negative, model,
                   count=1, cancel_event=None, engine=None):
        try:
            out_dir = self.out_dir
            os.makedirs(out_dir, exist_ok=True)
            paths = next_vid_paths(out_dir, count)
            saved = []
            for i, path in enumerate(paths):
                s = (seed + i) % 2**31 if seed is not None else None
                out, used_seed = txt2vid(prompt, model=model, seed=s, width=width, height=height,
                                         frames=frames, fps=fps, steps=steps, guidance=cfg,
                                         negative=negative, output=path, cancel_event=cancel_event,
                                         engine=engine)
                saved.append((out, used_seed))
            self.after(0, self.show_video_result, saved, width, height, frames)
        except GenerationCancelled:
            for p in paths:
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except OSError:
                    pass
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def show_video_result(self, saved, width, height, frames, extra=""):
        path, used_seed = saved[0]
        self.current_video = saved[-1][0]
        name = os.path.basename(path)
        self.show_canvas_text(f"วิดีโอเซฟแล้ว\n{name}\nเปิดด้วย player ดูได้เลย", name)
        if len(saved) > 1:
            self.status.configure(
                text=f"เสร็จ! {len(saved)} คลิป {width}x{height} {frames}f (seed {saved[0][1]}–{saved[-1][1]})")
        else:
            self.status.configure(text=f"เสร็จ! {name} {width}x{height} {frames}f (seed {used_seed})" + (f" {extra}" if extra else ""))
        # ล้างช่อง seed ทุกครั้งหลังเจน — กดครั้งต่อไปสุ่มใหม่เสมอ (ดู seed ที่ใช้ใน status เอา)
        self.seed.delete(0, tk.END)
        self._gen_done()
        self.progress.stop()

    @gpu_job
    def work_img2img(self, init_path, prompt, steps, seed, size, strength, cfg, negative, model,
                     count=1, lora=None, lora_strength=1.0, face_ref=None,
                     face_strength=0.6, cancel_event=None, mask=None, meta=None, engine=None,
                     outpaint=None):
        try:
            out_dir = self.out_dir
            os.makedirs(out_dir, exist_ok=True)
            paths = next_paths(out_dir, count)
            saved = []
            with tempfile.TemporaryDirectory() as otd:
                w = h = None
                if outpaint:
                    import outpaint as _op
                    b = _op.build_canvas(init_path, otd, size=size, **outpaint)
                    init_path, mask = b["canvas"], b["mask"]
                    w, h = b["size"]
                for i, path in enumerate(paths):
                    s = (seed + i) % 2**31 if seed is not None else None
                    img, used_seed = img2img(
                        init_path, prompt, strength=strength, steps=steps, seed=s,
                        size=size, guidance=cfg, negative=negative, model=model,
                        width=w, height=h, lora=lora, lora_strength=lora_strength,
                        face_ref=face_ref, face_strength=face_strength,
                        mask=mask, cancel_event=cancel_event, engine=engine,
                        on_preview=App._preview_cb(self, cancel_event),
                        server=bool(meta and meta.get("keep_model")) and not outpaint)
                    save_png(img, path, gen_params(meta, used_seed) if meta else None)
                    saved.append((img, path, used_seed))
                if len(saved) > 1:
                    self.after(0, self.show_batch_result, saved)
                else:
                    img, path, used_seed = saved[0]
                    self.after(0, self.show_result, img, path, used_seed)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    @gpu_job
    def work_edit(self, init_path, prompt, refs, mask, steps, seed, size, cfg, negative, model,
                  count=1, cancel_event=None, meta=None, engine=None):
        """แก้รูปตามคำสั่ง (เธรดแยก)."""
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            saved = []
            for i, path in enumerate(next_paths(self.out_dir, count)):
                s = (seed + i) % 2**31 if seed is not None else None
                img, used_seed = edit_image(
                    init_path, prompt, refs=refs, mask=mask, steps=steps, guidance=cfg,
                    size=size, seed=s, negative=negative, model=model,
                    cancel_event=cancel_event, engine=engine,
                    on_preview=App._preview_cb(self, cancel_event))
                save_png(img, path, gen_params(meta, used_seed) if meta else None)
                saved.append((img, path, used_seed))
            if len(saved) > 1:
                self.after(0, self.show_batch_result, saved)
            else:
                self.after(0, self.show_result, *saved[0])
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    @gpu_job
    def work_comfy_img2img(self, init_path, prompt, strength, steps, seed, size, cfg,
                           negative, model, count=1, lora=None, lora_strength=1.0,
                           mask=None, cancel_event=None, meta=None):
        """แปลงรูปผ่าน ComfyUI server — ปลายทางโชว์ผลเดียวกับ work_img2img()."""
        try:
            out_dir = self.out_dir
            os.makedirs(out_dir, exist_ok=True)
            paths = next_paths(out_dir, count)
            saved = []
            for i, path in enumerate(paths):
                s = (seed + i) % 2**31 if seed is not None else None
                img, used_seed = comfy_img2img(init_path, prompt, strength=strength, steps=steps,
                                              seed=s, size=size, guidance=cfg, negative=negative,
                                              ckpt=model, lora=lora, lora_strength=lora_strength,
                                              mask=mask, cancel_event=cancel_event)
                save_png(img, path, gen_params(meta, used_seed) if meta else None)
                saved.append((img, path, used_seed))
            if len(saved) > 1:
                self.after(0, self.show_batch_result, saved)
            else:
                img, path, used_seed = saved[0]
                self.after(0, self.show_result, img, path, used_seed)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    @gpu_job
    def work_comfy(self, prompt, steps, seed, size, cfg, negative, model, count=1,
                   ratio="1:1", lora=None, lora_strength=1.0, cancel_event=None, meta=None):
        """เจนผ่าน ComfyUI server ทีละรูป (server คิวเร็ว) — ปลายทางโชว์ผลเดียวกับ work()."""
        try:
            out_dir = self.out_dir
            os.makedirs(out_dir, exist_ok=True)
            paths = next_paths(out_dir, count)
            saved = []
            for i, path in enumerate(paths):
                s = (seed + i) % 2**31 if seed is not None else None
                img, used_seed = comfy_txt2img(prompt, steps=steps, seed=s, size=size,
                                              guidance=cfg, negative=negative,
                                              ckpt=model, ratio=ratio, lora=lora,
                                              lora_strength=lora_strength,
                                              cancel_event=cancel_event)
                save_png(img, path, gen_params(meta, used_seed) if meta else None)
                saved.append((img, path, used_seed))
            if len(saved) > 1:
                self.after(0, self.show_batch_result, saved)
            else:
                img, path, used_seed = saved[0]
                self.after(0, self.show_result, img, path, used_seed)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    @gpu_job
    def work(self, prompt, steps, seed, size, cfg, negative, model, count=1, ratio="1:1",
             lora=None, lora_strength=1.0, cancel_event=None, meta=None, engine=None, control=None,
             hires=None):
        try:
            out_dir = self.out_dir
            os.makedirs(out_dir, exist_ok=True)
            if count > 1:
                results = txt2img_batch(prompt, n=count, steps=steps, seed=seed, size=size, ratio=ratio,
                                        lora=lora, lora_strength=lora_strength,
                                        guidance=cfg, negative=negative, model=model,
                                        cancel_event=cancel_event, engine=engine,
                                        server=bool(meta and meta.get("keep_model")), control=control, hires=hires)
                paths = next_paths(out_dir, len(results))
                saved = []
                for (img, used_seed), path in zip(results, paths):
                    save_png(img, path, gen_params(meta, used_seed) if meta else None)
                    saved.append((img, path, used_seed))
                self.after(0, self.show_batch_result, saved)
                return
            img, used_seed = txt2img(prompt, steps=steps, seed=seed, size=size, ratio=ratio, guidance=cfg,
                                     lora=lora, lora_strength=lora_strength,
                                     negative=negative, model=model, cancel_event=cancel_event,
                                     engine=engine, on_preview=App._preview_cb(self, cancel_event),
                                     server=bool(meta and meta.get("keep_model")), control=control, hires=hires)
            path = next_path(out_dir)
            save_png(img, path, gen_params(meta, used_seed) if meta else None)
            self.after(0, self.show_result, img, path, used_seed)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def show_result(self, img, path, used_seed):
        self.current_path = path
        self.display(img, os.path.basename(path))
        self.status.configure(text=f"เสร็จ! {os.path.basename(path)} {img.size[0]}x{img.size[1]} (seed {used_seed})")
        # ล้างช่อง seed ทุกครั้งหลังเจน — กดครั้งต่อไปสุ่มใหม่เสมอ (ดู seed ที่ใช้ใน status เอา)
        self.seed.delete(0, tk.END)
        self._gen_done()
        self.progress.stop()
        self.refresh_gallery()

    def show_batch_result(self, saved):
        img, path, used_seed = saved[0]
        self.current_path = path
        self.display(img, os.path.basename(path))
        last_seed = saved[-1][2]
        self.status.configure(text=f"เสร็จ! {len(saved)} รูป {img.size[0]}x{img.size[1]} (seed {used_seed}–{last_seed})")
        # ล้างช่อง seed ทุกครั้งหลังเจน — กดครั้งต่อไปสุ่มใหม่เสมอ (ดู seed ที่ใช้ใน status เอา)
        self.seed.delete(0, tk.END)
        self._gen_done()
        self.progress.stop()
        self.refresh_gallery()

    def show_error(self, msg):
        self.status.configure(text="เกิดข้อผิดพลาด")
        self._gen_done()
        self.progress.stop()
        messagebox.showerror("ผิดพลาด", msg[:500])

    def show_canvas_text(self, text, name):
        """โชว์ข้อความบนจอใหญ่แทนรูป (ผลวิดีโอ/เพลง/สไลด์โชว์/restyle/3D/ลบรูปหมด) —
        ใช้รูปว่าง 1px ที่สร้างครั้งเดียวค้างไว้แทน image=None เพราะ customtkinter
        ล้างรูปเก่าออกจาก label ไม่หมด: ถ้าทิ้ง main_img=None Tk จะลบ pyimage ทิ้ง
        แต่ label ยังชี้ชื่อเดิมอยู่ แล้ว display ครั้งถัดไปจะพังด้วย
        TclError: image "pyimageN" doesn't exist (ต้องปิดแล้วเปิดใหม่)."""
        if self._blank_img is None:
            px = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
            self._blank_img = ctk.CTkImage(light_image=px, dark_image=px, size=(1, 1))
        self.current_img = None
        self.main_img = self._blank_img
        self.canvas.configure(image=self.main_img, text=text)
        self.img_name.configure(text=name)
        self._show_star()

    def display(self, img, name):
        self.current_img = img
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if cw < 50 or ch < 50:  # ยังจัด layout ไม่เสร็จ ใช้ค่าเดิม
            cw, ch = 560, 560
        try:
            scaling = ctk.ScalingTracker.get_widget_scaling(self.canvas)
        except Exception:  # noqa: BLE001
            scaling = 1.0
        self.main_img = ctk.CTkImage(light_image=img, dark_image=img,
                                     size=ctk_image_size(img.size[0], img.size[1], cw, ch, scaling))
        self.canvas.configure(image=self.main_img, text="")
        self.img_name.configure(text=name)
        self._show_star()

    def view_image(self, path):
        try:
            img = flatten_alpha(Image.open(path))
            self.current_path = path  # ก่อน display — ปุ่มดาวดูจากรูปนี้
            self.display(img, os.path.basename(path))
        except Exception as e:  # noqa: BLE001
            self.status.configure(text=f"เปิดรูปไม่ได้: {e}")

    def on_delete(self):
        if not self.current_path or not os.path.isfile(self.current_path):
            self.status.configure(text="ไม่มีรูปให้ลบ")
            return
        gone = self.current_path
        name = os.path.basename(gone)
        if not messagebox.askyesno("ยืนยัน", f"ลบ {name} ไปถังขยะ?"):
            return
        try:
            send2trash(self.current_path)
        except Exception as e:  # noqa: BLE001
            self.status.configure(text=f"ลบไม่ได้: {e}")
            return
        self.current_path = None
        self.status.configure(text=f"ลบ {name} แล้ว (กู้ได้จากถังขยะ)")
        # ไปรูปถัดไปในผลค้นหาเดิม (ไล่คัดรูปเก่าแล้วไม่เด้งกลับรูปใหม่สุด)
        at = self._gallery_files.index(gone) if gone in self._gallery_files else 0
        files = [p for p in self._gallery_files if p != gone and os.path.isfile(p)] or self.recent_files()
        self.refresh_gallery(self._gallery_page)
        if files:
            self.view_image(files[min(at, len(files) - 1)])
        else:
            self.show_canvas_text("กด \"เจนรูป\" เพื่อเริ่มต้น", "—")

    def on_export_flow(self):
        if not self.current_path or not os.path.isfile(self.current_path):
            self.status.configure(text="ไม่มีรูปให้ส่ง")
            return
        try:
            dest = copy_to_flow(self.current_path, self.out_dir)
        except OSError as e:  # noqa: BLE001
            self.status.configure(text=f"ส่งไป Flow ไม่ได้: {e}")
            return
        webbrowser.open(FLOW_URL)
        self.status.configure(text=f"ก๊อป {os.path.basename(dest)} ไปโฟลเดอร์ flow แล้ว — ลากเข้า Flow ได้เลย")

    def on_export_kinolocal(self):
        if not self.current_path or not os.path.isfile(self.current_path):
            self.status.configure(text="ไม่มีรูปให้ส่ง")
            return
        try:
            dest = copy_to_kinolocal(self.current_path, self.out_dir)
        except OSError as e:  # noqa: BLE001
            self.status.configure(text=f"ส่งไป KinoLocal ไม่ได้: {e}")
            return
        webbrowser.open(KINOLOCAL_URL)
        self.status.configure(text=f"ก๊อป {os.path.basename(dest)} ไปโฟลเดอร์ kinolocal แล้ว — ลากเข้า KinoLocal ได้เลย")

    def on_make_3d(self):
        """ส่งรูปที่โชว์อยู่ไปขึ้นโมเดล 3D — local ฟรีหรือ meshy-cli ตามเมนู, ทำในเธรดแยก."""
        if self.btn.cget("state") == "disabled":
            self.status.configure(text="รองานที่ทำอยู่เสร็จก่อน")
            return
        if local3d_gen.engine3d_id(self.engine3d_menu.get()) == "local":
            self._make_3d_local()
        else:
            self._make_3d_meshy()

    def _make_3d_meshy(self):
        """ทาง Meshy API — เช็คราคาก่อนถามยืนยัน แล้วทำในเธรดแยก."""
        if not meshy_gen.available():
            messagebox.showinfo("ส่งไปทำ 3D", meshy_gen.INSTALL_HINT)
            return
        if not self.current_path or not os.path.isfile(self.current_path):
            self.status.configure(text="ไม่มีรูปให้ส่ง")
            return
        self.btn.configure(state="disabled")
        self.meshy_btn.configure(state="disabled")
        self.status.configure(text="กำลังเช็คราคา Meshy...")
        self.progress.start()
        threading.Thread(target=self.work_meshy, args=(self.current_path,),
                         daemon=True).start()

    def _make_3d_local(self):
        """ทาง local ฟรี — TripoSR + Blender ทำงานในเธรดแยก."""
        if not local3d_gen.available():
            messagebox.showinfo("ส่งไปทำ 3D", local3d_gen.missing_hint())
            return
        if not self.current_path or not os.path.isfile(self.current_path):
            self.status.configure(text="ไม่มีรูปให้ส่ง")
            return
        self.save_current_settings()
        self.btn.configure(state="disabled")
        self.meshy_btn.configure(state="disabled")
        self.status.configure(text="กำลังทำ 3D ในเครื่อง...")
        self.progress.start()
        threading.Thread(target=self.work_local3d, args=(self.current_path,),
                         daemon=True).start()

    def work_meshy(self, image):
        try:
            credits = meshy_gen.estimate_credits(image)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))
            return
        go, done = [], threading.Event()
        self.after(0, self._ask_meshy_confirm, credits,
                   os.path.basename(image), go, done)
        done.wait()
        if not go or not go[0]:
            self.after(0, self.show_cancelled)
            return
        self.after(0, self._meshy_status, credits)
        try:
            out_dir = meshy_gen.export_dir(self.out_dir, image)
            glb = meshy_gen.make_3d(image, out_dir, max_credits=credits)
            self.after(0, self.show_meshy_result, glb, credits)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def _ask_meshy_confirm(self, credits, name, go, done):
        try:
            go.append(messagebox.askyesno(
                "ส่งไปทำ 3D",
                "ส่ง %s ไปทำโมเดล 3D?\nใช้ประมาณ %d credits (หลายนาที)" % (name, credits)))
        finally:
            done.set()

    def _meshy_status(self, credits):
        self.status.configure(text="กำลังทำ 3D ผ่าน Meshy... (~%d credits)" % credits)

    def show_meshy_result(self, glb, credits):
        name = os.path.basename(glb)
        self.show_canvas_text("ทำ 3D เสร็จแล้ว\n%s\nเปิดดูในแอป Meshy ได้เลย" % name, name)
        self.status.configure(text="เสร็จ! %s (~%d credits)" % (name, credits))
        try:
            os.startfile(glb)  # เปิดด้วยแอปที่ผูก .glb ไว้ (Meshy Desktop)
        except OSError:
            pass
        self._gen_done()
        self.progress.stop()

    def work_local3d(self, image):
        """เจน 3D ในเครื่อง (เธรดแยก) — รายงานขั้นผ่าน status แล้วโชว์พรีวิวบนจอ."""
        try:
            out_dir = local3d_gen.export_dir(self.out_dir, image)
            got = local3d_gen.make_3d(
                image, out_dir,
                on_stage=lambda s: self.after(0, self._local3d_status, s))
            self.after(0, self.show_local3d_result, got)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def _local3d_status(self, stage):
        self.status.configure(text={
            "gen": "กำลังเจน mesh จากรูป (TripoSR หลายนาที)...",
            "check": "กำลังตรวจ/ซ่อมโมเดลด้วย Blender...",
            "render": "กำลังเรนเดอร์พรีวิว 4 มุม...",
            "sheet": "กำลังรวมรูปพรีวิว...",
        }.get(stage, "กำลังทำ 3D ในเครื่อง..."))

    def show_local3d_result(self, got):
        """โชว์พรีวิว 4 มุมบนจอใหญ่ — ไม่แตะ current_path (แบบเดียวกับผล Meshy)."""
        try:
            img = Image.open(got["preview"]).convert("RGB")
        except Exception as e:  # noqa: BLE001
            self.show_error(f"เปิดรูปพรีวิวไม่ได้: {e}")
            return
        self.display(img, os.path.basename(got["preview"]))
        rep = got.get("report") or {}
        mm = rep.get("print_mm") or []
        size_txt = "%.0fx%.0fx%.0f มม" % tuple(mm) if len(mm) == 3 else ""
        holes = (rep.get("after") or {}).get("hole_edges", "?")
        tight = "ตันพร้อมพิมพ์" if rep.get("watertight") else ("รูรั่ว %s จุด" % holes)
        self.status.configure(text="เสร็จ! %s + %s (%s %s)" % (
            os.path.basename(got["glb"]), os.path.basename(got["stl"]), size_txt, tight))
        self._gen_done()
        self.progress.stop()

    def on_reuse_params(self):
        """ดึงพรอม/โมเดล/seed ที่ฝังไว้ในรูปที่โชว์อยู่กลับมาใส่แผงซ้าย."""
        if not self.current_path or not os.path.isfile(self.current_path):
            self.status.configure(text="ไม่มีรูปให้ดึงค่า")
            return
        params = read_params(self.current_path)
        if params is None:
            self.status.configure(text="รูปนี้ไม่มีค่าที่บันทึกไว้ (เจนก่อนมีฟีเจอร์นี้ หรือมาจากที่อื่น)")
            return
        self._restore_settings(params_to_settings(params, self.collect_settings()))
        if params.get("mode") == MODE_EDIT:
            self._set_refs([r for r in params.get("edit_refs") or [] if os.path.isfile(str(r))])
        if params.get("inpaint"):
            self.status.configure(text=f"ดึงค่าจาก {os.path.basename(self.current_path)} แล้ว "
                                       "— รูปนี้แก้เฉพาะจุด ต้องระบายมาสก์ใหม่")
        else:
            self.status.configure(text=f"ดึงค่าจาก {os.path.basename(self.current_path)} แล้ว "
                                       f"(seed {params.get('seed', '?')}) — กดเจนซ้ำได้เลย")

    def on_upscale(self):
        if not self.current_path or not os.path.isfile(self.current_path):
            self.status.configure(text="ไม่มีรูปให้ขยาย")
            return
        found = list_upscalers()
        if not found:
            messagebox.showwarning("ยังไม่มีโมเดลขยายรูป", "ไม่พบโมเดลขยายรูป — " + UPSCALE_HINT)
            return
        name = self.upscaler_menu.get()
        if name not in found:  # ไฟล์ถูกลบ/เพิ่มระหว่างเปิดโปรแกรม — อัปเดตเมนูแล้วใช้ตัวแรก
            self.upscaler_menu.configure(values=list(found))
            name = next(iter(found))
            self.upscaler_menu.set(name)
        engine = engine_id(self.engine.get())
        self.save_current_settings()
        self.cancel_event = threading.Event()
        self.cancel_btn.configure(state="normal")
        self.btn.configure(state="disabled")
        self.upscale_btn.configure(state="disabled")
        self.status.configure(text=f"กำลังขยาย {os.path.basename(self.current_path)} ด้วย {name}...")
        self.progress.start()
        threading.Thread(target=self.work_upscale, args=(self.current_path, self.cancel_event, name),
                         kwargs={"engine": engine},
                         daemon=True).start()

    @gpu_job
    def work_upscale(self, src, cancel_event=None, upscaler=None, engine=None):
        try:
            img = upscale(src, upscaler=upscaler, cancel_event=cancel_event, engine=engine)
            base = os.path.splitext(os.path.basename(src))[0]
            path = unique_path(self.out_dir, f"{base}_up.png")
            params = read_params(src)
            if params is not None:
                params["upscaled_from"] = os.path.basename(src)
            save_png(img, path, params)
            self.after(0, self.show_upscale_result, img, path)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def show_upscale_result(self, img, path):
        self.current_path = path
        self.display(img, os.path.basename(path))
        self.status.configure(text=f"ขยายเสร็จ! {os.path.basename(path)} {img.size[0]}x{img.size[1]}")
        self._gen_done()
        self.refresh_gallery()

    def on_remove_bg(self):
        """ตัดพื้นหลังรูปที่โชว์อยู่ (BiRefNet บน CPU) — เซฟเป็นไฟล์ใหม่ _nobg.png พื้นโปร่งใส."""
        if not self.current_path or not os.path.isfile(self.current_path):
            self.status.configure(text="ไม่มีรูปให้ตัดพื้นหลัง")
            return
        try:
            import bg_remove
        except ImportError as e:
            messagebox.showwarning("ตัดพื้นหลัง", f"ขาดไลบรารี: {e} (pip install -r requirements.txt)")
            return
        if not bg_remove.birefnet_model():
            messagebox.showwarning("ตัดพื้นหลัง", bg_remove.HINT)
            return
        self.cancel_event = threading.Event()
        self.cancel_btn.configure(state="normal")
        self.btn.configure(state="disabled")
        self.bg_btn.configure(state="disabled")
        self.status.configure(text=f"กำลังตัดพื้นหลัง {os.path.basename(self.current_path)}...")
        self.progress.start()
        threading.Thread(target=self.work_remove_bg, args=(self.current_path, self.cancel_event),
                         daemon=True).start()

    def work_remove_bg(self, src, cancel_event=None):
        try:
            import bg_remove
            img = bg_remove.remove_bg(src)
            if cancel_event is not None and cancel_event.is_set():  # หยุดกลางโมเดลไม่ได้ — ทิ้งผลแทน
                raise GenerationCancelled()
            base = os.path.splitext(os.path.basename(src))[0]
            path = unique_path(self.out_dir, f"{base}_nobg.png")
            save_png(img, path, read_params(src))
            self.after(0, self.show_remove_bg_result, img, path)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def show_remove_bg_result(self, img, path):
        self.current_path = path
        self.display(flatten_alpha(img), os.path.basename(path))
        self.status.configure(text=f"ตัดพื้นหลังเสร็จ! {os.path.basename(path)} (ไฟล์จริงพื้นโปร่งใส)")
        self._gen_done()
        self.refresh_gallery()

    def on_paint_mask(self):
        init = self.init_img_path.strip()
        if not init or not os.path.isfile(init):
            messagebox.showwarning("เตือน", "เลือกรูปต้นฉบับก่อน (ปุ่ม เลือก...) แล้วค่อยระบาย")
            return
        try:
            MaskEditor(self, init, self._set_mask, mask=self.mask_img)
        except Exception as e:  # noqa: BLE001
            self.status.configure(text=f"เปิดหน้าระบายไม่ได้: {e}")

    def _set_mask(self, mask):
        if mask_coverage(mask) <= 0:
            self.on_clear_mask()
            return
        self.mask_img = mask
        self.outpaint_plan = None  # มาสก์มือชนะแผนขยายขอบ
        self.mask_label.configure(text=f"ระบายแล้ว {mask_coverage(mask) * 100:.0f}% — แก้เฉพาะจุดนั้น")
        if self.mode_btn.get() == MODE_EDIT:
            self.status.configure(text="ตั้งมาสก์แล้ว — กดแก้รูปเพื่อแก้เฉพาะส่วนที่ระบาย นอกนั้นคงเดิม")
        else:
            self.status.configure(text="ตั้งมาสก์แล้ว — กดแปลงรูปเพื่อเจนใหม่เฉพาะส่วนที่ระบาย "
                                       "(ความแรงสูง ~0.8 เปลี่ยนชัดกว่า)")

    def on_clear_mask(self):
        self.mask_img = None
        self.outpaint_plan = None
        self.mask_label.configure(text="ไม่ใช้ (ทั้งรูป)")

    def on_outpaint(self):
        """ตั้งแผนขยายขอบ — เปิดไดอะล็อกถามสัดส่วน/ขยาย/ตำแหน่ง แล้วตรวจว่าเติมได้จริง."""
        init = self.init_img_path.strip()
        if not init or not os.path.isfile(init):
            messagebox.showwarning("เตือน", "เลือกรูปต้นฉบับก่อน (ปุ่ม เลือก...) แล้วค่อยขยายขอบ")
            return
        try:
            OutpaintDialog(self, self._set_outpaint)
        except Exception as e:  # noqa: BLE001
            self.status.configure(text=f"เปิดหน้าขยายขอบไม่ได้: {e}")

    def _set_outpaint(self, plan):
        import outpaint as _op
        from PIL import Image
        init = self.init_img_path.strip()
        try:
            with Image.open(init) as im:
                _op.plan_canvas(im.size[0], im.size[1], **plan)
        except (ValueError, FileNotFoundError, OSError) as e:
            messagebox.showwarning("เตือน", str(e))
            return
        self.outpaint_plan = plan
        self.mask_img = None  # แผนขยายขอบสร้างมาสก์เอง
        self.mask_label.configure(text=f"ขยายขอบ {plan_label(plan)}")
        self.status.configure(text="ตั้งขยายขอบแล้ว — กดแปลงรูปเพื่อเติมพื้นที่รอบนอก")

    def _apply_npu_env(self):
        """ติ๊ก NPU → ให้ local_llm ใช้ NPU ถ้ามี (auto) ไม่งั้นกลับ llama."""
        try:
            use = bool(self.npu_translate.get())
        except (tk.TclError, RuntimeError, AttributeError):
            return
        os.environ[local_llm.LLM_BACKEND_ENV] = "auto" if use else "llama"

    def on_transcribe(self):
        """ถอดเสียงไฟล์เป็นข้อความ — เลือกไฟล์แล้วถอดในเธรดแยก."""
        if self.btn.cget("state") == "disabled":
            self.status.configure(text="รองานที่ทำอยู่เสร็จก่อน")
            return
        if not audio_gen.available("asr"):
            hint = audio_gen.ASR_HINT if audio_gen.audiocpp_dir() else audio_gen.RUNTIME_HINT
            messagebox.showinfo("ถอดเสียง", hint)
            return
        src = filedialog.askopenfilename(
            parent=self, title="เลือกไฟล์เสียงที่จะถอด",
            filetypes=[("เสียง", "*.wav *.mp3 *.m4a *.ogg *.flac"), ("ทั้งหมด", "*.*")])
        if not src:
            return
        self.btn.configure(state="disabled")
        self.asr_btn.configure(state="disabled")
        self.cancel_event = threading.Event()
        self.status.configure(text=f"กำลังถอดเสียง {os.path.basename(src)}...")
        self.progress.start()
        threading.Thread(target=self.work_transcribe, args=(src, self.cancel_event),
                         daemon=True).start()

    @gpu_job
    def work_transcribe(self, src, cancel_event=None):
        try:
            d = audio_gen.transcribe(src, cancel_event=cancel_event)
            self.after(0, self.show_transcript_result, src, d)
        except GenerationCancelled:
            self.after(0, self.show_cancelled)
        except Exception as e:  # noqa: BLE001
            self.after(0, self.show_error, str(e))

    def show_transcript_result(self, src, d):
        self.progress.stop()
        self.btn.configure(state="normal")
        self.asr_btn.configure(state="normal")
        self.status.configure(text=f"ถอดเสียงเสร็จ: {os.path.basename(src)}")
        dlg = ctk.CTkToplevel(self)
        dlg.title("คำถอดเสียง")
        dlg.geometry("560x320")
        box = ctk.CTkTextbox(dlg, font=BODY_FONT)
        box.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        box.insert("1.0", d["text"] or "(ไม่ได้ยินเสียงพูด)")
        box.configure(state="disabled")
        ctk.CTkButton(dlg, text="ปิด", width=90, command=dlg.destroy).pack(pady=(0, 12))
        dlg.transient(self)
        dlg.after(50, dlg.grab_set)

    def recent_files(self):
        try:
            return sorted((os.path.join(self.out_dir, f) for f in os.listdir(self.out_dir) if f.endswith(".png")),
                           key=os.path.getmtime, reverse=True)
        except FileNotFoundError:
            return []

    def refresh_gallery(self, page=0):
        """ค้น+ย่อรูปใน worker ตามช่องค้นหา/ตัวกรองตอนนี้ — ไม่ระบุหน้า = กลับหน้าแรก (รูปใหม่สุด)."""
        self._gallery_token = getattr(self, "_gallery_token", 0) + 1
        find = {"query": self.find_entry.get(), "model": self._gallery_models.get(self.find_model.get(), ""),
                "starred": bool(self.only_stars.get())}
        threading.Thread(target=self._gallery_work,
                         args=(self.out_dir, self._gallery_token, find, page), daemon=True).start()

    def turn_gallery_page(self, step):
        self.refresh_gallery(self._gallery_page + step)

    def on_find_key(self, _event=None):
        """รอหยุดพิมพ์ก่อนค่อยค้น — ปุ่มลูกศร/Shift ที่ข้อความไม่เปลี่ยนไม่ต้องค้นใหม่."""
        text = self.find_entry.get()
        if text == self._find_last:
            return
        self._find_last = text
        if self._find_after is not None:
            self.after_cancel(self._find_after)
        self._find_after = self.after(300, self._find_now)

    def _find_now(self):
        self._find_after = None
        self.refresh_gallery()

    def on_find_clear(self, _event=None):
        self.find_entry.delete(0, tk.END)
        self.on_find_key()

    def _starred(self, path):
        """ดาวที่โหลดไว้เป็นของ out_dir — รูปจากโฟลเดอร์อื่น (ก่อนเปลี่ยนที่เก็บ) ไม่นับ."""
        return os.path.dirname(path) == self.out_dir and os.path.basename(path) in self._stars

    def _show_star(self):
        on = bool(self.current_path) and self._starred(self.current_path)
        self.star_btn.configure(text="★" if on else "☆",
                                text_color="#FFC83C" if on else ("gray40", "gray70"))

    def on_star(self):
        """ติด/ถอดดาวรูปที่โชว์อยู่."""
        path = self.current_path
        if not path or not os.path.isfile(path):
            self.status.configure(text="ไม่มีรูปให้ติดดาว")
            return
        if os.path.dirname(path) != self.out_dir:
            self.status.configure(text="รูปนี้ไม่ได้อยู่ในที่เก็บรูปปัจจุบัน — เลือกรูปจากแกลเลอรีก่อน")
            return
        name, on = os.path.basename(path), not self._starred(path)
        try:
            gallery_index.set_star(path, on)
        except (OSError, ValueError) as e:
            self.status.configure(text=f"บันทึกดาวไม่ได้: {e}")
            return
        (self._stars.add if on else self._stars.discard)(name)
        self._show_star()
        self.status.configure(text=f"{'ติดดาว' if on else 'ถอดดาว'} {name} แล้ว")
        self.refresh_gallery(self._gallery_page)

    def _gallery_work(self, out_dir, token, find, page):
        def stale():
            return token != self._gallery_token
        got = gallery_index.search(out_dir, cancelled=stale, **find)
        if stale():
            return
        page, start, end = gallery_index.page_bounds(len(got["files"]), page, GALLERY_LIMIT)
        thumbs = [(p, gallery_index.star_badge(t) if os.path.basename(p) in got["stars"] else t)
                  for p, t in load_gallery_thumbs(got["files"][start:end])]
        got.update(page=page, start=start, end=end, filtered=bool(find["query"].strip() or got["model"]
                                                                  or find["starred"]))
        if not stale():
            self._gallery_pending = (thumbs, token, got)

    def _gallery_poll(self):
        pending = self._gallery_pending
        if pending is not None:
            self._gallery_pending = None
            self._gallery_done(*pending)
        self.after(100, self._gallery_poll)

    def _gallery_done(self, thumbs, token, got):
        if token != getattr(self, "_gallery_token", 0):
            return  # ผลจากรอบเก่า ทิ้งไป
        self._gallery_files, self._gallery_page, self._stars = got["files"], got["page"], got["stars"]
        self._gallery_models = {ALL_MODELS: "", **{m: m for m in got["models"]}}
        self.find_model.configure(values=list(self._gallery_models))
        self.find_model.set(got["model"] or ALL_MODELS)
        n = len(got["files"])
        self.gallery_count.configure(text=f"{got['start'] + 1}–{got['end']} / {n}" if n else "0 รูป")
        self.newer_btn.configure(state="normal" if got["page"] else "disabled")
        self.older_btn.configure(state="normal" if got["end"] < n else "disabled")
        self._show_star()
        if got["star_error"]:
            self.status.configure(text=f"อ่านไฟล์ดาวไม่ได้: {got['star_error']}")
        for w in self.gallery.winfo_children():
            w.destroy()
        self.thumb_refs = []
        if not thumbs:
            text = "ไม่เจอรูปที่ตรงกับที่ค้นหา/กรอง" if got["filtered"] else "ยังไม่มีรูป — กดเจนรูปเลย"
            ctk.CTkLabel(self.gallery, text=text, font=BODY_FONT).pack(padx=8, pady=30)
            return
        for path, thumb in thumbs:
            cimg = ctk.CTkImage(light_image=thumb, dark_image=thumb,
                                size=fit_size(thumb.size[0], thumb.size[1], 84, 84))
            self.thumb_refs.append(cimg)
            ctk.CTkButton(self.gallery, image=cimg, text="", width=88, height=88,
                          fg_color="transparent", command=lambda p=path: self.view_image(p)).pack(
                              side="left", padx=4, pady=4)
        self.gallery._parent_canvas.xview_moveto(0)


def log_startup_error():
    """เขียน traceback ตอนเปิดโปรแกรมพังลง error.log — ใช้ตอนรันแบบไม่มีคอนโซล."""
    import traceback
    try:
        with open("error.log", "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
    except OSError:
        pass


if __name__ == "__main__":
    try:
        App().mainloop()
    except Exception:
        log_startup_error()
        raise
