"""เทส web_app.py แบบไม่ใช้โมเดล/การ์ดจอ (`python test_web.py`)."""
import http.client
import json
import os
import tempfile
import threading
import time
import unittest

from PIL import Image

import appcore
import generate
import gpu_lock
import local_llm
import web_app as w

MODEL = "anima-icebergmix-turbo"


class WebTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = os.path.join(self.tmp.name, "out")
        for obj, name, val in (
                (w, "FALLBACK_DIR", os.path.join(self.tmp.name, "fallback")), (w, "LOGIN_DELAY", 0), (w, "YIELD", 0),
                (gpu_lock, "LOCK", gpu_lock.GpuLock(os.path.join(self.tmp.name, "gpu.lock"))),
                (appcore, "model_ready", lambda m: m != "sdxl-base"),
                (generate, "txt2img", self.fake), (generate, "list_loras", lambda: {"good": "g", "bad": "b"}),
                (generate, "lora_compatible", lambda lo, m: lo != "bad"),
                (local_llm, "available", lambda: True), (local_llm, "translate", self.fake_translate),
                (local_llm.LLM, "stop", lambda: self.llm_stopped.set())):
            self.addCleanup(setattr, obj, name, getattr(obj, name))
            setattr(obj, name, val)
        self.calls, self.hold, self.boom = [], None, None
        self.llm_stopped, self.tr_hold = threading.Event(), False
        self.cfg = {"password": "รหัสลับ1", "secret": "s" * 64}
        self.jobs = w.Jobs(self.out, "amuse")
        self.srv = w.WebServer(("127.0.0.1", 0), self.cfg, self.jobs)
        self.jobs.start()
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.cookie = f"{w.COOKIE}={self.srv.token}"

    def fake(self, prompt, seed=None, cancel_event=None, **kw):
        self.calls.append((prompt, seed, kw))
        if self.boom:
            raise self.boom
        while self.hold and not self.hold.is_set():
            if cancel_event.wait(0.01):
                raise generate.GenerationCancelled()
        return Image.new("RGB", (64, 32), "blue"), 7 if seed is None else seed

    def fake_translate(self, text):
        if self.tr_hold:
            self.assertTrue(self.llm_stopped.wait(5))
            raise OSError("llama-server ปิดไปแล้ว")
        return {"แมวส้ม": "an orange cat", "เบลอ": "blurry"}.get(text, text)

    def req(self, method, path, body=None, auth=True, ctype="application/json"):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=10)
        h = {"Cookie": self.cookie} if auth else {}
        if body is not None:
            h["Content-Type"] = ctype
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
        c.request(method, path, body, h)
        r = c.getresponse()
        data, self.head = r.read(), r.headers
        c.close()
        return r.status, json.loads(data) if "json" in r.headers["Content-Type"] else data

    def wait(self, jid, status):
        end = time.time() + 5
        while time.time() < end:
            j = next(j for j in self.req("GET", "/api/state")[1]["jobs"] if j["id"] == jid)
            if j["status"] == status:
                return j
            time.sleep(0.01)
        raise AssertionError(f"{status} != {j}")

    def gen(self, **kw):
        return self.req("POST", "/api/generate", dict({"prompt": "a cat", "model": MODEL}, **kw))

    def test_auth(self):
        self.assertEqual(self.req("GET", "/", auth=False)[0], 200)
        for p in ("/api/options", "/api/state", "/api/loras", "/img/x.png", "/thumb/x.png", "/meta/x.png"):
            self.assertEqual(self.req("GET", p, auth=False)[0], 401, p)
        for p in ("/api/generate", "/api/cancel"):
            self.assertEqual(self.req("POST", p, {}, auth=False)[0], 401, p)
        self.assertEqual(self.req("POST", "/api/login", {"password": "ผิด"}, auth=False)[0], 403)
        self.assertIsNone(self.head["Set-Cookie"])
        self.assertEqual(self.req("POST", "/api/login", {"password": "รหัสลับ1"}, auth=False)[0], 200)
        c = self.head["Set-Cookie"]
        self.assertTrue(c.startswith(self.cookie) and "HttpOnly" in c and "SameSite=Strict" in c)
        self.assertNotEqual(w.session_token(self.cfg), w.session_token(dict(self.cfg, password="x")))

    def test_generate_and_read_back(self):
        jid = self.gen(count="2", seed="5", size="1024", ratio="16:9", lora="good", steps="20")[1]["id"]
        names = self.wait(jid, "done")["images"]
        self.assertEqual([c[1] for c in self.calls], [5, 6])
        kw = self.calls[0][2]
        self.assertEqual((kw["size"], kw["ratio"], kw["lora"], kw["steps"], kw["server"], kw["engine"]),
                         (1024, "16:9", "good", 20, True, "amuse"))
        self.assertEqual(sorted(names, reverse=True), self.req("GET", "/api/state")[1]["gallery"])
        self.assertTrue(self.req("GET", "/img/" + names[0])[1].startswith(b"\x89PNG"))
        self.assertTrue(self.req("GET", "/thumb/" + names[0])[1].startswith(b"\xff\xd8"))
        m = self.req("GET", "/meta/" + names[1])[1]
        self.assertEqual((m["prompt"], m["seed"], m["model"]), ("a cat", "6", MODEL))

    def test_thai_prompt(self):
        n = self.wait(self.gen(prompt="แมวส้ม", negative="เบลอ", count=2)[1]["id"], "done")["images"][0]
        self.assertEqual([(c[0], c[2]["negative"]) for c in self.calls], [("an orange cat", "blurry")] * 2)
        m = self.req("GET", "/meta/" + n)[1]
        self.assertEqual((m["prompt"], m["prompt_th"], m["negative_th"]), ("an orange cat", "แมวส้ม", "เบลอ"))
        n = self.wait(self.gen()[1]["id"], "done")["images"][0]
        self.assertNotIn("prompt_th", self.req("GET", "/meta/" + n)[1])
        self.assertTrue(self.req("GET", "/api/options")[1]["translate"])

    def test_thai_translation_problems(self):
        def boom(text):
            raise RuntimeError("แปลพัง")
        local_llm.translate = boom
        self.assertIn("แปลพัง", self.wait(self.gen(prompt="แมวส้ม")[1]["id"], "error")["error"])
        local_llm.translate = self.fake_translate
        self.tr_hold = True  # ยกเลิกระหว่างแปล = เลิกทันที ไม่ขึ้นเป็น error
        jid = self.gen(prompt="แมวส้ม")[1]["id"]
        end = time.time() + 5
        while not self.req("GET", "/api/state")[1]["jobs"][0]["translating"] and time.time() < end:
            time.sleep(0.01)
        self.req("POST", "/api/cancel", {"id": jid})
        self.assertFalse(self.wait(jid, "cancelled")["translating"])
        local_llm.available = lambda: False
        code, d = self.gen(prompt="แมวส้ม")
        self.assertEqual(code, 400)
        self.assertIn("แปลไทยไม่ได้", d["error"])
        self.assertEqual(self.gen()[0], 200)  # อังกฤษยังใช้ได้

    def test_bad_requests(self):
        for kw in ({"prompt": " "}, {"prompt": "x" * 5000}, {"model": "sdxl-base"}, {"model": "wan22-5b"},
                   {"model": ["x"]}, {"size": "99999"}, {"ratio": "5:1"}, {"ratio": ["x"]}, {"lora": "nope"},
                   {"lora": "bad"}, {"steps": 1000}, {"steps": "nan"}, {"steps": 2.5}, {"count": 99},
                   {"count": 0}, {"cfg": "inf"}, {"seed": -1}, {"seed": "abc"}):
            code, d = self.gen(**kw)
            self.assertEqual(code, 400, kw)
            self.assertTrue(d["error"], kw)
        self.assertEqual(self.req("POST", "/api/generate", b"{bad")[0], 400)
        self.assertEqual(self.req("POST", "/api/generate", b"[]")[0], 400)
        self.assertEqual(self.req("POST", "/api/generate", {}, ctype="text/plain")[0], 415)
        for n in (str(w.MAX_BODY + 1), "-1", "abc"):  # ปฏิเสธจากหัวคำสั่ง ไม่อ่านเนื้อ
            c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=10)
            c.putrequest("POST", "/api/generate")
            c.putheader("Content-Length", n)
            c.endheaders()
            self.assertEqual(c.getresponse().status, 413)
            c.close()
        self.assertEqual(self.calls, [])

    def test_only_web_images_served(self):
        os.makedirs(self.out)
        for p in (os.path.join(self.out, "private.png"), os.path.join(self.tmp.name, "secret.png")):
            Image.new("RGB", (8, 8)).save(p)
        for n in ("private.png", "../secret.png", "..%2Fsecret.png", "..\\secret.png", "%2e%2e/secret.png"):
            self.assertEqual(self.req("GET", "/img/" + n)[0], 404, n)
        self.assertEqual(self.req("GET", "/api/state")[1]["gallery"], [])

    def test_cancel_and_queue_limit(self):
        self.hold = threading.Event()
        a = self.gen()[1]["id"]
        self.wait(a, "running")
        b = self.gen()[1]["id"]
        self.assertTrue(self.req("POST", "/api/cancel", {"id": b})[1]["ok"])
        self.assertTrue(self.req("POST", "/api/cancel", {"id": a})[1]["ok"])
        self.wait(a, "cancelled")
        self.wait(b, "cancelled")
        self.assertFalse(self.req("POST", "/api/cancel", {"id": "nope"})[1]["ok"])
        self.assertEqual(len(self.calls), 1)
        ids = [self.gen()[1]["id"] for _ in range(w.MAX_PENDING)]
        self.assertEqual(self.gen()[0], 400)
        self.hold.set()
        self.wait(ids[-1], "done")

    def test_waits_for_app(self):
        app = gpu_lock.GpuLock(gpu_lock.LOCK.path)  # แทนโปรแกรมแอปอีกตัว
        said = []
        self.jobs.notify = lambda *a: said.append(a)
        with app.hold("แอปบนเครื่อง"):
            a, b = self.gen()[1]["id"], self.gen()[1]["id"]
            end = time.time() + 5
            while not self.req("GET", "/api/state")[1]["jobs"][1]["waiting"] and time.time() < end:
                time.sleep(0.01)
            self.assertEqual(self.wait(a, "running")["waiting"], "แอปบนเครื่อง")
            self.assertEqual(self.calls, [])
            self.req("POST", "/api/cancel", {"id": a})  # ยกเลิกระหว่างรอ
            self.assertEqual(self.wait(a, "cancelled")["waiting"], "")
        self.wait(b, "done")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(said), 1)  # สั่งติดกันเด้งครั้งเดียว
        self.assertIn("แอปบนเครื่อง", said[0][1])
        self.assertIn("127.0.0.1", said[0][1])

    def test_error_does_not_stop_queue(self):
        self.boom = RuntimeError("โมเดลพัง")
        self.assertIn("โมเดลพัง", self.wait(self.gen()[1]["id"], "error")["error"])
        self.boom = None
        self.wait(self.gen()[1]["id"], "done")

    def test_nas_down_keeps_image(self):
        open(self.out, "w").close()  # ที่เก็บรูปใช้ไม่ได้
        n = self.wait(self.gen()[1]["id"], "done")["images"][0]
        self.assertTrue(os.path.isfile(os.path.join(w.FALLBACK_DIR, n)))
        self.assertEqual(self.req("GET", "/img/" + n)[0], 200)

    def test_options_hide_app_prompt(self):
        d = self.req("GET", "/api/options")[1]
        ids = [m["id"] for m in d["models"]]
        self.assertIn(MODEL, ids)
        self.assertFalse({"sdxl-base", "wan22-5b"} & set(ids))
        self.assertNotIn("prompt", d["defaults"])
        self.assertEqual(self.req("GET", "/api/loras?model=" + MODEL)[1], ["good"])

    def test_config(self):
        p = os.path.join(self.tmp.name, "c.json")
        a = w.load_config(p)
        self.assertEqual(a, w.load_config(p))
        self.assertGreaterEqual(len(a["password"]), 10)
        with open(p, "w", encoding="utf-8") as f:
            f.write("{พัง")
        self.assertRaises(ValueError, w.load_config, p)
        with open(p, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{พัง")


if __name__ == "__main__":
    unittest.main()
