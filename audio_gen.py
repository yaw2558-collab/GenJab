"""เพลงประกอบคลิป — เจนเพลงด้วย audio.cpp (มากับ Amuse) แล้วรวมเข้าคลิปด้วย ffmpeg.

โมเดล: Stable Audio 3 Small Music (`stable-audio-3-small-music-q8_0.gguf`) ใน models/audio/
ข้างโปรแกรม (หรือ env GENJAB_AUDIO_MODEL). ตัวรัน: audiocpp.dll ของ Amuse
(`RuntimeAudioCpp/vulkan`, หรือ env GENJAB_AUDIOCPP_DIR).

เรียก DLL ตรงผ่าน ctypes: registry → model_load → session(task, "offline", vulkan)
→ request → run → PCM float (gen/tts/clon) หรือข้อความ (asr).
task ตามชนิดงาน: music/sfx = "gen", tts = "tts" (โคลนเสียง = "clon"), asr = "asr".
ปล่อยโมเดลทิ้งหลังเจนทุกครั้ง (คืน VRAM ให้โมเดลรูป).
WAV เขียนเป็น float32 ตรง ๆ ไม่ต้องใช้ numpy — ffmpeg อ่านได้.
"""
import argparse
import ctypes
import glob
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading

AUDIOCPP_ENV = "GENJAB_AUDIOCPP_DIR"
AUDIO_MODEL_ENV = "GENJAB_AUDIO_MODEL"
SFX_MODEL_ENV = "GENJAB_SFX_MODEL"
TTS_MODEL_ENV = "GENJAB_TTS_MODEL"
AMUSE_AUDIOCPP = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Amuse", "RuntimeAudioCpp", "vulkan")
MUSIC_MODEL_GLOB = "stable-audio-3-small-music*.gguf"
MUSIC_HINT = ("ต้องมีโมเดลเพลง stable-audio-3-small-music-q8_0.gguf "
              "(huggingface.co/audio-cpp/audio.cpp-gguf โฟลเดอร์ Stable-Audio-3-Small-Music-GGUF) "
              "ใน models/audio/ ข้างโปรแกรม")
# SFX (template Amuse 4.0: AudioCpp_StableAudio3_SFX) + พากย์เสียง
# (templates: AudioCpp_ChatterboxTurbo, AudioCpp_Qwen3TTS, AudioCpp_MagpieTTS)
SFX_MODEL_GLOBS = ("stable-audio-3-small-sfx*.gguf", "stable-audio-3-sfx*.gguf",
                     "stable-audio-sfx*.gguf", "*sfx*.gguf")
SFX_HINT = ("ต้องมีโมเดล SFX stable-audio-3-small-sfx-q8_0.gguf "
            "(huggingface.co/audio-cpp/audio.cpp-gguf โฟลเดอร์ Stable-Audio-3-Small-SFX-GGUF, "
            "template AudioCpp_StableAudio3_SFX ของ Amuse 4.0) ใน models/audio/ ข้างโปรแกรม "
            "หรือตั้ง path เองผ่าน env GENJAB_SFX_MODEL")
TTS_MODEL_GLOBS = ("chatterbox-turbo*.gguf", "chatterbox*.gguf",
                     "qwen3-tts*.gguf", "qwen3tts*.gguf",
                     "magpie*.gguf", "libra-tts*.gguf",
                     "reverb-tts*.gguf", "reverb*.gguf",
                     "gigaedge*.gguf", "*tts*.gguf")
TTS_HINT = ("ต้องมีโมเดลพากย์เสียง (เช่น chatterbox-turbo-q8_0.gguf โฟลเดอร์ Chatterbox-Turbo-GGUF, "
            "qwen3-tts-12hz-0.6b-base-q8_0.gguf โฟลเดอร์ Qwen3-TTS-12Hz-0.6B-Base-GGUF, "
            "libra-tts-q8_0.gguf โฟลเดอร์ Libra-TTS-GGUF ใน huggingface.co/audio-cpp/audio.cpp-gguf, "
            "reverb-tts-q8_0.gguf ใน huggingface.co/JRufer/Reverb-TTS-GGUF) "
            "ใน models/audio/ ข้างโปรแกรม หรือตั้ง path เองผ่าน env GENJAB_TTS_MODEL")
# ถอดเสียง (templates Amuse 4.3: AudioCpp_Whisper, AudioCpp_CohereASR2, AudioCpp_GigaAM, ...)
ASR_MODEL_ENV = "GENJAB_ASR_MODEL"
ASR_MODEL_GLOBS = ("cohere-transcribe*.gguf", "gigaam*.gguf",
                     "whisper-large-v3-turbo*.gguf", "thewhisper*.gguf",
                     "crisperwhisper*.gguf", "whistle*.gguf", "*whisper*.gguf")
ASR_HINT = ("ต้องมีโมเดลถอดเสียง (เช่น cohere-transcribe-2.0-nano-q8_0.gguf "
            "โฟลเดอร์ Cohere-Transcribe-2-GGUF หรือ gigaam-multilingual-v2-rnnt-q8_0.gguf "
            "โฟลเดอร์ GigaAM-ASR-GGUF ใน huggingface.co/audio-cpp/audio.cpp-gguf, "
            "หรือโหลด Whisper Large v3 Turbo จากหน้า Models ของ Amuse) "
            "ใน models/audio/ ข้างโปรแกรม หรือตั้ง path เองผ่าน env GENJAB_ASR_MODEL")
RUNTIME_HINT = "ต้องมี audio.cpp ของ Amuse (%LOCALAPPDATA%\\Amuse\\RuntimeAudioCpp\\vulkan)"
MAX_SECS = 120  # Stable Audio 3 Small Music ยาวสุดตามค่าตั้งต้นของ Amuse
MAX_SFX_SECS = 30  # SFX สั้น — ยาวกว่านี้ใช้เพลงแทน
MAX_TTS_SECS = 120
MAX_ASR_SECS = 600  # ถอดเสียงไฟล์ยาวสุดต่อรอบ (กัน VRAM หมด)
FADE_SECS = 1.5

SCOPE_REQUEST, SCOPE_SESSION, SCOPE_LOAD = 0, 1, 2

# ชื่อ option ที่อยากตั้ง → ชื่อที่อาจใช้จริงในแต่ละตระกูล (เลือกตัวแรกที่โมเดลประกาศไว้)
OPTION_ALIASES = {
    # stable_audio (audio.cpp 0.9.6) ประกาศ duration_sec / num_inference_steps / guidance_scale / seed
    "duration": ("duration_sec", "duration", "seconds", "audio_length", "duration_seconds", "length"),
    "steps": ("num_inference_steps", "steps", "num_steps", "inference_steps", "sample_steps"),
    "seed": ("seed",),
    "cfg": ("cfg_scale", "guidance_scale", "cfg", "guidance"),
    "negative": ("negative_prompt", "negative"),
    "voice": ("voice", "speaker", "voice_id", "ref_voice", "voice_prompt"),
    "language": ("language", "lang"),
    "speed": ("speed", "speaking_rate"),
    "reference_text": ("reference_text", "ref_text", "transcript"),
}


class AudioError(RuntimeError):
    pass


def audiocpp_dir():
    env = os.environ.get(AUDIOCPP_ENV, "")
    d = env or AMUSE_AUDIOCPP
    return d if os.path.isfile(os.path.join(d, "audiocpp.dll")) else ""


def _find_audio_model(env_name, globs):
    """path โมเดลเสียงตาม env ก่อน แล้ว models/audio/ + โฟลเดอร์ audio ของ Amuse — ไม่มีคืนสตริงว่าง."""
    env = os.environ.get(env_name, "")
    if env:
        return env if os.path.isfile(env) else ""
    import generate
    # Amuse เก็บโมเดลเสียง .gguf ปนใน diffusion_models (เช่น stable-audio-3-small-sfx)
    cands = [os.path.join(generate.app_dir(), "models", "audio"),
             os.path.join(generate.AMUSE_MODELS, "audio"),
             os.path.join(generate.AMUSE_MODELS, "Audio"),
             os.path.join(generate.AMUSE_MODELS, "diffusion_models")]
    if isinstance(globs, str):
        globs = (globs,)
    for d in cands:
        for g in globs:
            hits = sorted(glob.glob(os.path.join(d, "**", g), recursive=True))
            if hits:
                return hits[0]
    return ""


def music_model():
    """path โมเดลเพลง — ไม่มีคืนสตริงว่าง."""
    return _find_audio_model(AUDIO_MODEL_ENV, MUSIC_MODEL_GLOB)


def sfx_model():
    """path โมเดล SFX — ไม่มีคืนสตริงว่าง."""
    return _find_audio_model(SFX_MODEL_ENV, SFX_MODEL_GLOBS)


def tts_model():
    """path โมเดลพากย์เสียง — ไม่มีคืนสตริงว่าง."""
    return _find_audio_model(TTS_MODEL_ENV, TTS_MODEL_GLOBS)


def asr_model():
    """path โมเดลถอดเสียง — ไม่มีคืนสตริงว่าง."""
    return _find_audio_model(ASR_MODEL_ENV, ASR_MODEL_GLOBS)


def available(kind="music"):
    """มีเสียงชนิดนี้ได้ไหม (มีทั้งตัวรันและโมเดล) — kind = music/sfx/tts/asr."""
    finder = {"music": music_model, "sfx": sfx_model, "tts": tts_model,
              "asr": asr_model}.get(kind)
    if finder is None:
        raise ValueError(f"ชนิดเสียงไม่รู้จัก: {kind} (มี: music, sfx, tts, asr)")
    return bool(audiocpp_dir() and finder())


# ---------------------------------------------------------------- ctypes
_LIB = None
_LIB_LOCK = threading.Lock()
_DLL_HANDLES = []


def _lib():
    """โหลด audiocpp.dll ครั้งเดียว + ประกาศชนิดฟังก์ชันที่ใช้."""
    global _LIB
    with _LIB_LOCK:
        if _LIB is not None:
            return _LIB
        d = audiocpp_dir()
        if not d:
            raise AudioError(RUNTIME_HINT)
        if hasattr(os, "add_dll_directory"):
            _DLL_HANDLES.append(os.add_dll_directory(d))
        L = ctypes.CDLL(os.path.join(d, "audiocpp.dll"))
        vp, cp, sz, i = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int
        P = ctypes.POINTER
        sig = {
            "audiocpp_abi_version": (ctypes.c_uint32, []),
            "audiocpp_last_error": (cp, []),
            "audiocpp_status_string": (cp, [i]),
            "audiocpp_options_create": (vp, []),
            "audiocpp_options_set": (i, [vp, cp, cp]),
            "audiocpp_options_free": (None, [vp]),
            "audiocpp_registry_create": (i, [cp, P(vp)]),
            "audiocpp_registry_free": (None, [vp]),
            "audiocpp_model_load": (i, [vp, cp, vp, vp, P(vp)]),
            "audiocpp_model_free": (None, [vp]),
            "audiocpp_model_family": (cp, [vp]),
            "audiocpp_model_supports": (i, [vp, cp, cp]),
            "audiocpp_model_option_count": (sz, [vp, i]),
            "audiocpp_model_option": (i, [vp, i, sz, P(cp), P(cp), P(cp), P(cp), P(cp), P(cp), P(i)]),
            "audiocpp_session_create": (i, [vp, cp, cp, vp, vp, P(vp)]),
            "audiocpp_session_free": (None, [vp]),
            "audiocpp_session_run": (i, [vp, vp, P(vp)]),
            "audiocpp_request_create": (vp, []),
            "audiocpp_request_free": (None, [vp]),
            "audiocpp_request_set_text": (i, [vp, cp, cp]),
            "audiocpp_request_set_audio": (i, [vp, P(ctypes.c_float), sz, i, i]),
            "audiocpp_request_set_voice_audio": (i, [vp, P(ctypes.c_float), sz, i, i]),
            "audiocpp_request_set_option": (i, [vp, cp, cp]),
            "audiocpp_result_free": (None, [vp]),
            "audiocpp_result_audio": (i, [vp, P(P(ctypes.c_float)), P(sz), P(i), P(i)]),
            "audiocpp_result_text": (i, [vp, P(cp), P(cp)]),
        }
        for name, (res, args) in sig.items():
            f = getattr(L, name)
            f.restype = res
            f.argtypes = args
        _LIB = L
        return L


class _Backend(ctypes.Structure):
    _fields_ = [("backend", ctypes.c_char_p), ("device", ctypes.c_int), ("threads", ctypes.c_int)]


def _check(L, status, what):
    if status != 0:
        msg = (L.audiocpp_last_error() or b"").decode("utf-8", "replace")
        name = (L.audiocpp_status_string(status) or b"").decode("utf-8", "replace")
        raise AudioError(f"audio.cpp {what} ล้มเหลว ({name}): {msg}")


def model_options(L, model, scope=SCOPE_REQUEST):
    """{ชื่อ option: (ค่าตั้งต้น, min, max, คำอธิบาย)} ที่โมเดลประกาศไว้."""
    out = {}
    n = L.audiocpp_model_option_count(model, scope)
    for k in range(n):
        name, vname, desc, dflt, lo, hi = (ctypes.c_char_p() for _ in range(6))
        req = ctypes.c_int()
        if L.audiocpp_model_option(model, scope, k, ctypes.byref(name), ctypes.byref(vname),
                                   ctypes.byref(desc), ctypes.byref(dflt), ctypes.byref(lo),
                                   ctypes.byref(hi), ctypes.byref(req)) == 0 and name.value:
            dec = lambda c: (c.value or b"").decode("utf-8", "replace")  # noqa: E731
            out[dec(name)] = (dec(dflt), dec(lo), dec(hi), dec(desc))
    return out


def pick_options(declared, wanted):
    """จับคู่ค่าที่อยากตั้ง ({duration, steps, seed, cfg, negative}) กับชื่อที่โมเดลประกาศจริง.
    ไม่รู้ว่าโมเดลประกาศอะไร (declared ว่าง) ใช้ชื่อแรกของแต่ละตัว."""
    out = {}
    for key, value in wanted.items():
        if value is None or value == "":
            continue
        names = OPTION_ALIASES.get(key, (key,))
        name = next((n for n in names if n in declared), None) if declared else names[0]
        if name:
            out[name] = str(value)
    return out


# task ที่ลองตามลำดับ — tts รุ่นใหม่ใช้ "tts" (รุ่นเก่าอาจมีแค่ "gen"),
# โคลนเสียง (มีคลิปอ้างอิง) ใช้ "clon" ก่อน
TASK_CANDIDATES = {"music": ("gen",), "sfx": ("gen",), "tts": ("tts", "gen")}


def _run_gen(kind, prompt, secs, out_wav, seed=None, steps=None, cfg=None,
             negative="", voice=None, model_path=None, backend="vulkan",
             cancel_event=None, language=None, speed=None, voice_audio=None,
             voice_text=None):
    """รัน audio.cpp session หนึ่งงาน — kind = music/sfx/tts.

    secs = None ได้เฉพาะ tts (ยาวตามข้อความ) — คืน (out_wav, sample_rate, channels).
    voice_audio = path คลิปเสียงอ้างอิงสำหรับโคลนเสียง (+ voice_text คำถอดเสียงของคลิป)."""
    if kind == "music":
        finder, hint, label = music_model, MUSIC_HINT, "เพลง"
    elif kind == "sfx":
        finder, hint, label = sfx_model, SFX_HINT, "SFX"
    elif kind == "tts":
        finder, hint, label = tts_model, TTS_HINT, "เสียงพากย์"
    else:
        raise ValueError(f"ชนิดเสียงไม่รู้จัก: {kind} (มี: music, sfx, tts)")
    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError(f"พิมพ์คำบรรยาย{label}ก่อน (ภาษาอังกฤษ)")
    if secs is None:
        if kind != "tts":
            raise ValueError(f"{label} ต้องระบุความยาววินาที")
    else:
        limit = {"music": MAX_SECS, "sfx": MAX_SFX_SECS, "tts": MAX_TTS_SECS}[kind]
        secs = float(secs)
        if not 0 < secs <= limit:
            raise ValueError(f"ความยาว{label}ต้องอยู่ระหว่าง 0..{limit} วินาที (ได้ {secs})")
    path = model_path or finder()
    if not path:
        raise FileNotFoundError(hint)
    if cancel_event is not None and cancel_event.is_set():
        from generate import GenerationCancelled
        raise GenerationCancelled()
    _free_gpu()
    L = _lib()
    reg, model, sess, req, res = (ctypes.c_void_p() for _ in range(5))
    try:
        _check(L, L.audiocpp_registry_create(None, ctypes.byref(reg)), "สร้าง registry")
        _check(L, L.audiocpp_model_load(reg, os.fsencode(path), None, None, ctypes.byref(model)),
               "โหลดโมเดล")
        cands = (("clon", "tts", "gen") if (kind == "tts" and voice_audio)
                 else TASK_CANDIDATES[kind])
        task = next((t for t in cands
                     if L.audiocpp_model_supports(model, t.encode(), b"offline")), None)
        if task is None:
            fam = (L.audiocpp_model_family(model) or b"?").decode()
            raise AudioError(f"โมเดล {fam} ทำงาน{label} ไม่ได้ (task ที่ลอง: {', '.join(cands)})")
        be = _Backend(backend.encode(), 0, max(1, min(8, os.cpu_count() or 4)))  # threads ต้อง > 0
        _check(L, L.audiocpp_session_create(model, task.encode(), b"offline", ctypes.byref(be),
                                            None, ctypes.byref(sess)), "สร้าง session")
        req = ctypes.c_void_p(L.audiocpp_request_create())
        _check(L, L.audiocpp_request_set_text(req, prompt.encode("utf-8"), None), "ใส่คำบรรยาย")
        vbuf = None
        if voice_audio:
            vbuf, vrate, vch = _decode_mono16k(voice_audio)
            va = (ctypes.c_float * (len(vbuf) // 4)).from_buffer_copy(vbuf)
            _check(L, L.audiocpp_request_set_voice_audio(req, va, len(vbuf) // 4, vrate, vch),
                   "ใส่เสียงอ้างอิง")
        declared = model_options(L, model)
        opts = pick_options(declared, {"duration": f"{secs:g}" if secs is not None else None,
                                       "steps": steps, "seed": seed, "cfg": cfg,
                                       "negative": negative, "voice": voice,
                                       "language": language, "speed": speed,
                                       "reference_text": voice_text})
        for k, v in opts.items():
            _check(L, L.audiocpp_request_set_option(req, k.encode(), v.encode()), f"ตั้งค่า {k}")
        _check(L, L.audiocpp_session_run(sess, req, ctypes.byref(res)), f"เจน{label}")
        samples = ctypes.POINTER(ctypes.c_float)()
        frames, rate, ch = ctypes.c_size_t(), ctypes.c_int(), ctypes.c_int()
        _check(L, L.audiocpp_result_audio(res, ctypes.byref(samples), ctypes.byref(frames),
                                          ctypes.byref(rate), ctypes.byref(ch)), "อ่านเสียง")
        n = frames.value * ch.value
        if n <= 0:
            raise AudioError("audio.cpp ไม่ได้ส่งเสียงกลับมา")
        raw = ctypes.string_at(samples, n * 4)
        write_wav_float(out_wav, raw, rate.value, ch.value)
        return out_wav, rate.value, ch.value
    finally:
        if res:
            L.audiocpp_result_free(res)
        if req:
            L.audiocpp_request_free(req)
        if sess:
            L.audiocpp_session_free(sess)
        if model:
            L.audiocpp_model_free(model)
        if reg:
            L.audiocpp_registry_free(reg)


def generate_music(prompt, seconds, out_wav, seed=None, steps=None, cfg=None, negative="",
                   model_path=None, backend="vulkan", cancel_event=None):
    """เจนเพลงจากคำบรรยาย ยาว seconds วิ เขียน WAV (float32) คืน (out_wav, sample_rate, channels).

    เรียก DLL ตรง ๆ (ctypes ปล่อย GIL ระหว่างรัน) — ยกเลิกกลางคันไม่ได้ เช็คก่อน/หลังเท่านั้น."""
    return _run_gen("music", prompt, seconds, out_wav, seed=seed, steps=steps, cfg=cfg,
                    negative=negative, model_path=model_path, backend=backend,
                    cancel_event=cancel_event)


def generate_sfx(prompt, seconds, out_wav, seed=None, steps=None, cfg=None, negative="",
                 model_path=None, backend="vulkan", cancel_event=None):
    """เจนเสียงเอฟเฟกต์ (เช่น 'thunder strike, heavy rain') ยาว seconds วิ (ไม่เกิน 30 วิ).

    ต้องมีโมเดล SFX (template AudioCpp_StableAudio3_SFX ของ Amuse 4.0) — ไม่มี raise พร้อมบอกที่โหลด."""
    return _run_gen("sfx", prompt, seconds, out_wav, seed=seed, steps=steps, cfg=cfg,
                    negative=negative, model_path=model_path, backend=backend,
                    cancel_event=cancel_event)


def generate_tts(text, out_wav, voice=None, seconds=None, seed=None, steps=None, cfg=None,
                 model_path=None, backend="vulkan", cancel_event=None, language=None,
                 speed=None, voice_audio=None, voice_text=None):
    """พากย์เสียงจากข้อความ เขียน WAV — voice = ชื่อเสียง (ถ้าโมเดลรองรับ).

    seconds ว่าง = ยาวตามข้อความ; ต้องมีโมเดล TTS (เช่น Libra/Reverb/Chatterbox/Qwen3TTS).
    voice_audio (+ voice_text) = คลิปอ้างอิงสำหรับโคลนเสียง (ถ้าโมเดลรองรับ task clon)."""
    return _run_gen("tts", text, seconds, out_wav, seed=seed, steps=steps, cfg=cfg,
                    negative="", voice=voice, model_path=model_path, backend=backend,
                    cancel_event=cancel_event, language=language, speed=speed,
                    voice_audio=voice_audio, voice_text=voice_text)


def _decode_mono16k(path, ffmpeg=None):
    """ถอดไฟล์เสียงเป็น PCM float32 mono 16kHz ผ่าน ffmpeg — คืน (ไบต์, 16000, 1)."""
    import generate
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"ไม่พบไฟล์เสียง: {path}")
    ff = ffmpeg or generate.resolve_ffmpeg()
    p = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", path,
                        "-ac", "1", "-ar", "16000", "-f", "f32le",
                        "-acodec", "pcm_f32le", "pipe:1"],
                       capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode != 0 or not p.stdout or len(p.stdout) % 4:
        raise AudioError(f"ถอดเสียงไม่ได้: {path}")
    return bytes(p.stdout), 16000, 1


def transcribe(src, language=None, model_path=None, backend="vulkan", cancel_event=None):
    """ถอดเสียงไฟล์ (wav/mp3/m4a/...) เป็นข้อความ — คืน {"text": ..., "language": ...}.

    ต้องมีโมเดล ASR (เช่น Cohere Transcribe 2.0 / GigaAM / Whisper-Large-v3-Turbo)."""
    import generate
    if not src or not os.path.isfile(src):
        raise FileNotFoundError(f"ไม่พบไฟล์เสียง: {src}")
    path = model_path or asr_model()
    if not path:
        raise FileNotFoundError(ASR_HINT)
    if cancel_event is not None and cancel_event.is_set():
        raise generate.GenerationCancelled()
    _free_gpu()
    raw, rate, ch = _decode_mono16k(src)
    secs = len(raw) / 4 / rate
    if secs > MAX_ASR_SECS:
        raise ValueError(f"ไฟล์เสียงยาว {secs:.0f} วิ เกิน {MAX_ASR_SECS} วิ ต่อรอบ")
    L = _lib()
    reg, model, sess, req, res = (ctypes.c_void_p() for _ in range(5))
    try:
        _check(L, L.audiocpp_registry_create(None, ctypes.byref(reg)), "สร้าง registry")
        _check(L, L.audiocpp_model_load(reg, os.fsencode(path), None, None, ctypes.byref(model)),
               "โหลดโมเดล")
        if not L.audiocpp_model_supports(model, b"asr", b"offline"):
            fam = (L.audiocpp_model_family(model) or b"?").decode()
            raise AudioError(f"โมเดล {fam} ถอดเสียง (asr) ไม่ได้")
        be = _Backend(backend.encode(), 0, max(1, min(8, os.cpu_count() or 4)))
        _check(L, L.audiocpp_session_create(model, b"asr", b"offline", ctypes.byref(be), None,
                                            ctypes.byref(sess)), "สร้าง session")
        req = ctypes.c_void_p(L.audiocpp_request_create())
        buf = (ctypes.c_float * (len(raw) // 4)).from_buffer_copy(raw)
        _check(L, L.audiocpp_request_set_audio(req, buf, len(raw) // 4, rate, ch), "ใส่เสียง")
        declared = model_options(L, model)
        for k, v in pick_options(declared, {"language": language}).items():
            _check(L, L.audiocpp_request_set_option(req, k.encode(), v.encode()), f"ตั้งค่า {k}")
        _check(L, L.audiocpp_session_run(sess, req, ctypes.byref(res)), "ถอดเสียง")
        text, lang = ctypes.c_char_p(), ctypes.c_char_p()
        _check(L, L.audiocpp_result_text(res, ctypes.byref(text), ctypes.byref(lang)),
               "อ่านคำถอดเสียง")
        return {"text": (text.value or b"").decode("utf-8", "replace"),
                "language": (lang.value or b"").decode("utf-8", "replace")}
    finally:
        if res:
            L.audiocpp_result_free(res)
        if req:
            L.audiocpp_request_free(req)
        if sess:
            L.audiocpp_session_free(sess)
        if model:
            L.audiocpp_model_free(model)
        if reg:
            L.audiocpp_registry_free(reg)


def write_wav_float(path, raw, rate, channels):
    """WAV แบบ IEEE float 32 bit (format 3) จากไบต์ PCM แบบ interleaved."""
    data_len = len(raw)
    hdr = (b"RIFF" + struct.pack("<I", 36 + 14 + data_len) + b"WAVE"
           + b"fmt " + struct.pack("<IHHIIHHH", 18, 3, channels, rate,
                                   rate * channels * 4, channels * 4, 32, 0)
           + b"fact" + struct.pack("<II", 4, data_len // (4 * channels))
           + b"data" + struct.pack("<I", data_len))
    # fmt chunk ขนาด 18 (มี cbSize) + fact chunk — แบบที่ WAV float มาตรฐานใช้
    with open(path, "wb") as f:
        f.write(hdr)
        f.write(raw)
    return path


def _free_gpu():
    """คืน VRAM ก่อนเจนเพลง — ปิด sd-server และตัวแปลไทยที่เปิดค้างอยู่."""
    import sys
    for mod, attr in (("sd_server", "SERVER"), ("local_llm", "LLM")):
        m = sys.modules.get(mod)
        if m is not None:
            getattr(m, attr).stop()


# ---------------------------------------------------------------- ffmpeg
_DUR = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def media_seconds(path, ffmpeg=None):
    """ความยาวคลิป (วินาที) จาก ffmpeg -i — อ่านไม่ได้ raise."""
    import generate
    ff = ffmpeg or generate.resolve_ffmpeg()
    p = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True,
                       errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    m = _DUR.search(p.stderr or "")
    if not m:
        raise AudioError(f"อ่านความยาวคลิปไม่ได้: {path}")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def mux_args(ffmpeg, video, audio, out, secs, volume=1.0):
    """argv ffmpeg ใส่เพลงเข้าคลิป: ภาพเดิม (copy) + เพลงเฟดเข้า/ออก ตัดยาวเท่าคลิป."""
    ext = os.path.splitext(out)[1].lower()
    acodec = ["-c:a", "libopus", "-b:a", "160k"] if ext == ".webm" else ["-c:a", "aac", "-b:a", "192k"]
    fade_out_start = max(0.0, secs - FADE_SECS)
    af = (f"volume={volume:g},afade=t=in:st=0:d=0.5,"
          f"afade=t=out:st={fade_out_start:.2f}:d={FADE_SECS:g}")
    return [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", video, "-i", audio,
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"] + acodec + [
            "-af", af, "-t", f"{secs:.3f}", out]


def music_out_path(video):
    """ชื่อไฟล์ผลลัพธ์ — ชื่อเดิม_music นามสกุลเดิม ไม่ทับของเดิม (ชนเติม _2, _3)."""
    base, ext = os.path.splitext(video)
    cand = f"{base}_music{ext}"
    k = 2
    while os.path.exists(cand):
        cand = f"{base}_music_{k}{ext}"
        k += 1
    return cand


def add_music_to_clip(video, prompt, seed=None, steps=None, cfg=None, negative="",
                      volume=1.0, cancel_event=None, out=None):
    """เจนเพลงยาวเท่าคลิปแล้วรวมเป็นไฟล์ใหม่ (ชื่อเดิม_music) คืน (path ผลลัพธ์, วินาที)."""
    import generate
    if not video or not os.path.isfile(video):
        raise FileNotFoundError(f"ไม่พบคลิป: {video}")
    ff = generate.resolve_ffmpeg()
    secs = media_seconds(video, ff)
    gen_secs = min(MAX_SECS, max(1.0, secs + 0.5))  # เผื่อปลายนิดหน่อยก่อนเฟด
    out = out or music_out_path(video)
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "music.wav")
        generate_music(prompt, gen_secs, wav, seed=seed, steps=steps, cfg=cfg,
                       negative=negative, cancel_event=cancel_event)
        if cancel_event is not None and cancel_event.is_set():
            raise generate.GenerationCancelled()
        p = subprocess.run(mux_args(ff, video, wav, out, min(secs, gen_secs), volume),
                           capture_output=True, text=True, errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if p.returncode != 0 or not os.path.isfile(out):
            raise AudioError(f"ffmpeg รวมเพลงเข้าคลิปไม่สำเร็จ:\n{(p.stderr or '')[-600:]}")
    return out, secs


def _add_gen_args(p, with_negative=True):
    p.add_argument("-o", "--output", required=True, help="ไฟล์ WAV ปลายทาง")
    p.add_argument("--seconds", type=float, required=True, help="ความยาววินาที")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--steps", type=int, default=None)
    p.add_argument("--cfg", type=float, default=None)
    if with_negative:
        p.add_argument("-n", "--negative", default="")
    p.add_argument("--model", default=None, help="path โมเดล .gguf (ค่าเริ่มหาเอง)")
    p.add_argument("--backend", default="vulkan")


def main(argv=None):
    """CLI บางๆ ห่อ library — GUI เดิมเรียก generate_*/add_music_to_clip เหมือนเดิม."""
    ap = argparse.ArgumentParser(description="เจนเพลง/SFX/พากย์เสียง (audio.cpp + Amuse runtime)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_m = sub.add_parser("music", help="เจนเพลงยาวตามวินาทีเป็น WAV")
    p_m.add_argument("prompt", help="คำบรรยายเพลงภาษาอังกฤษ")
    _add_gen_args(p_m)
    p_s = sub.add_parser("sfx", help="เจนเสียงเอฟเฟกต์ (ไม่เกิน 30 วิ) เป็น WAV")
    p_s.add_argument("prompt", help="คำบรรยายเสียงภาษาอังกฤษ")
    _add_gen_args(p_s)
    p_t = sub.add_parser("tts", help="พากย์เสียงจากข้อความเป็น WAV")
    p_t.add_argument("text", help="ข้อความที่จะพากย์")
    p_t.add_argument("-o", "--output", required=True)
    p_t.add_argument("--voice", default=None, help="ชื่อเสียง (ถ้าโมเดลรองรับ)")
    p_t.add_argument("--language", default=None, help="รหัสภาษา เช่น en (ถ้าโมเดลรองรับ)")
    p_t.add_argument("--speed", type=float, default=None, help="ความเร็วเสียง (ถ้าโมเดลรองรับ)")
    p_t.add_argument("--voice-audio", default=None, help="คลิปอ้างอิงสำหรับโคลนเสียง")
    p_t.add_argument("--voice-text", default=None, help="คำถอดเสียงของคลิปอ้างอิง")
    p_t.add_argument("--seconds", type=float, default=None, help="ว่าง = ยาวตามข้อความ")
    p_t.add_argument("--seed", type=int, default=None)
    p_t.add_argument("--steps", type=int, default=None)
    p_t.add_argument("--cfg", type=float, default=None)
    p_t.add_argument("--model", default=None)
    p_t.add_argument("--backend", default="vulkan")
    p_a = sub.add_parser("asr", help="ถอดเสียงไฟล์เป็นข้อความ")
    p_a.add_argument("input", help="ไฟล์เสียง (wav/mp3/m4a/...)")
    p_a.add_argument("--language", default=None, help="รหัสภาษา เช่น en/th (ถ้าโมเดลรองรับ)")
    p_a.add_argument("--model", default=None)
    p_a.add_argument("--backend", default="vulkan")
    p_x = sub.add_parser("mux", help="เจนเพลงยาวเท่าคลิปแล้วรวมเป็นไฟล์ใหม่")
    p_x.add_argument("video", help="คลิปต้นฉบับ")
    p_x.add_argument("prompt", help="คำบรรยายเพลงภาษาอังกฤษ")
    p_x.add_argument("-o", "--output", default=None, help="ไฟล์ปลายทาง (ค่าเริ่ม <ชื่อ>_music<สกุล>)")
    p_x.add_argument("--seed", type=int, default=None)
    p_x.add_argument("--steps", type=int, default=None)
    p_x.add_argument("--cfg", type=float, default=None)
    p_x.add_argument("-n", "--negative", default="")
    p_x.add_argument("--volume", type=float, default=1.0)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "music":
            out, rate, ch = generate_music(args.prompt, args.seconds, args.output,
                                           seed=args.seed, steps=args.steps, cfg=args.cfg,
                                           negative=args.negative, model_path=args.model,
                                           backend=args.backend)
            print("saved: %s (%d Hz, %d ch)" % (out, rate, ch))
        elif args.cmd == "sfx":
            out, rate, ch = generate_sfx(args.prompt, args.seconds, args.output,
                                         seed=args.seed, steps=args.steps, cfg=args.cfg,
                                         negative=args.negative, model_path=args.model,
                                         backend=args.backend)
            print("saved: %s (%d Hz, %d ch)" % (out, rate, ch))
        elif args.cmd == "tts":
            out, rate, ch = generate_tts(args.text, args.output, voice=args.voice,
                                         seconds=args.seconds, seed=args.seed,
                                         steps=args.steps, cfg=args.cfg,
                                         model_path=args.model, backend=args.backend,
                                         language=args.language, speed=args.speed,
                                         voice_audio=args.voice_audio,
                                         voice_text=args.voice_text)
            print("saved: %s (%d Hz, %d ch)" % (out, rate, ch))
        elif args.cmd == "asr":
            d = transcribe(args.input, language=args.language,
                           model_path=args.model, backend=args.backend)
            print("[%s] %s" % (d["language"] or "?", d["text"]))
        else:
            out, secs = add_music_to_clip(args.video, args.prompt, seed=args.seed,
                                          steps=args.steps, cfg=args.cfg,
                                          negative=args.negative, volume=args.volume,
                                          out=args.output)
            print("saved: %s (%.2f s)" % (out, secs))
        return 0
    except (AudioError, FileNotFoundError, ValueError) as e:
        print("ผิดพลาด: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
