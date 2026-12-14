"""เทส audio_gen.py แบบไม่เรียก DLL (`python test_audio.py`)."""
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generate
import audio_gen as ag

N = 0


def check(name, cond):
    global N
    assert cond, f"FAIL: {name}"
    N += 1


check("task music", ag.TASK_CANDIDATES["music"] == ("gen",))
check("task tts prefers tts", ag.TASK_CANDIDATES["tts"][0] == "tts")

tmp = tempfile.mkdtemp(prefix="genjab-audio-test-")
aud = os.path.join(tmp, "models", "audio")
os.makedirs(aud)
old_app_dir = generate.app_dir
old_amuse = generate.AMUSE_MODELS
old_envs = {k: os.environ.get(k) for k in ("GENJAB_TTS_MODEL", "GENJAB_ASR_MODEL",
                                           "GENJAB_AUDIO_MODEL", "GENJAB_SFX_MODEL")}
generate.app_dir = lambda: tmp
generate.AMUSE_MODELS = os.path.join(tmp, "amuse")
for k in old_envs:
    os.environ.pop(k, None)
try:
    check("no tts", ag.tts_model() == "")
    check("no asr", ag.asr_model() == "")
    libra = os.path.join(aud, "libra-tts-q8_0.gguf")
    open(libra, "w").close()
    check("libra found", ag.tts_model() == libra)
    rev = os.path.join(aud, "reverb-tts-q8_0.gguf")
    open(rev, "w").close()
    check("tts still one hit", ag.tts_model() in (libra, rev))
    coh = os.path.join(aud, "cohere-transcribe-2.0-nano-q8_0.gguf")
    open(coh, "w").close()
    check("cohere found", ag.asr_model() == coh)
    gig = os.path.join(aud, "gigaam-multilingual-v2-rnnt-q8_0.gguf")
    open(gig, "w").close()
    os.remove(coh)
    check("gigaam fallback", ag.asr_model() == gig)
    whi = os.path.join(aud, "whisper-large-v3-turbo-q8_0.gguf")
    open(whi, "w").close()
    os.remove(gig)
    check("whisper fallback", ag.asr_model() == whi)
    ov = os.path.join(tmp, "custom-asr.gguf")
    open(ov, "w").close()
    os.environ["GENJAB_ASR_MODEL"] = ov
    check("asr env override", ag.asr_model() == ov)
    os.environ["GENJAB_ASR_MODEL"] = os.path.join(tmp, "nope.gguf")
    check("asr env missing file", ag.asr_model() == "")
finally:
    generate.app_dir = old_app_dir
    generate.AMUSE_MODELS = old_amuse
    for k, v in old_envs.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

check("hint tts has libra", "libra-tts-q8_0" in ag.TTS_HINT)
check("hint asr has cohere", "cohere-transcribe-2.0-nano-q8_0" in ag.ASR_HINT)

decl = {"voice_id": ("x", "", "", ""), "language": ("en", "", "", ""),
        "speed": ("1", "", "", ""), "duration_sec": ("5", "", "", ""),
        "seed": ("0", "", "", "")}
o = ag.pick_options(decl, {"voice": "v1", "language": "en", "speed": 1.2,
                           "duration": "5", "seed": 7})
check("pick voice_id", o.get("voice_id") == "v1")
check("pick language", o.get("language") == "en")
check("pick speed", o.get("speed") == "1.2")
check("pick duration alias", o.get("duration_sec") == "5")
check("pick seed passthrough", o.get("seed") == "7")
o2 = ag.pick_options({}, {"language": "en", "speed": 2})
check("pick unknown declared", o2 == {"language": "en", "speed": "2"})
o3 = ag.pick_options(decl, {"language": None, "speed": ""})
check("pick skips empty", o3 == {})

try:
    ag.available("nope")
    check("bad kind raises", False)
except ValueError:
    check("bad kind raises", True)

wav = os.path.join(tmp, "t.wav")
raw = struct.pack("<4f", 0.0, 0.5, -0.5, 1.0)
ag.write_wav_float(wav, raw, 16000, 1)
check("wav written", os.path.isfile(wav) and os.path.getsize(wav) > 44)
try:
    ff = generate.resolve_ffmpeg()
except (FileNotFoundError, RuntimeError, ValueError):
    ff = None
if ff is None:
    print("SKIP decode test (no ffmpeg)")
else:
    d, rate, ch = ag._decode_mono16k(wav, ff)
    check("decode rate", rate == 16000 and ch == 1)
    check("decode frames", len(d) == 16 and d == raw)

try:
    ag.transcribe(os.path.join(tmp, "nope.wav"))
    check("transcribe missing raises", False)
except FileNotFoundError:
    check("transcribe missing raises", True)

check("cli asr missing file", ag.main(["asr", os.path.join(tmp, "nope.wav")]) == 1)

print(f"{N} tests OK")
