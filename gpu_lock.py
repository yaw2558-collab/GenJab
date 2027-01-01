"""คิวการ์ดจอร่วมกันของแอป / หน้าเว็บ / MCP (คนละโปรเซส) — เจนทีละงาน ใครมาทีหลังรอ.

ใช้ล็อกไฟล์ของระบบปฏิบัติการ: โปรแกรมล้มหรือถูกปิดกลางงาน ล็อกหลุดเอง ไม่มีล็อกค้าง.
โปรแกรมที่ว่างอยู่แต่โหลดโมเดลค้างไว้ จะปิดโมเดลคืน VRAM เมื่ออีกโปรแกรมเริ่มเจน (watch).
"""
import contextlib
import json
import os
import tempfile
import threading
import time

POLL = 0.25
WATCH_SECS = 1.0
SETTLE = 1.5  # เพิ่งรับช่วงต่อจากโปรแกรมอื่น — รอให้ฝั่งนั้นเห็นแล้วคืน VRAM ก่อน

if os.name == "nt":
    import msvcrt

    def _lock(fd):
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd):
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock(fd):
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd):
        fcntl.flock(fd, fcntl.LOCK_UN)


class WaitCancelled(Exception):
    """ผู้ใช้กดยกเลิกระหว่างรอคิวการ์ดจอ."""


class GpuLock:
    def __init__(self, path=None):
        # อยู่ใน temp ของผู้ใช้ ไม่ใช่โฟลเดอร์โปรแกรม — ตัว .exe กับตัวซอร์สจะได้ใช้คิวเดียวกัน
        self.path = path or os.path.join(tempfile.gettempdir(), "genjab-gpu.lock")
        self.mutex = threading.Lock()
        self.held = 0
        self.busy = None  # โปรแกรมอื่นที่กำลังเจน (watch อัปเดตให้) — None = ไม่มี

    def _try(self):
        """จองการ์ดจอ คืน fd — ไม่ว่างคืน None."""
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT)
        try:
            _lock(fd)
            return fd
        except OSError:
            os.close(fd)
            return None

    def _free(self, fd):
        try:
            _unlock(fd)
        finally:
            os.close(fd)

    def _info(self):
        try:
            with open(self.path + ".json", encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def other(self):
        """{"who", "detail"} ของโปรแกรมอื่นที่กำลังใช้การ์ดจอ — ว่างหรือเป็นเราเองคืน None."""
        with self.mutex:
            return self._other()

    def _other(self):
        if self.held:
            return None
        fd = self._try()
        if fd is not None:
            self._free(fd)
            return None
        d = self._info()
        return {"who": str(d.get("who") or "โปรแกรมอื่น"), "detail": str(d.get("detail") or "")}

    @contextlib.contextmanager
    def hold(self, who, detail="", cancel_event=None, on_wait=None):
        """จองการ์ดจอจนจบ block — ไม่ว่างเรียก on_wait(info) ครั้งเดียวแล้วรอ; ยกเลิกได้ระหว่างรอ."""
        fd, told = None, False
        since = time.monotonic()
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise WaitCancelled()
            with self.mutex:
                fd = self._try()
                if fd is not None:
                    self.held += 1
                    break
            # watch ของอีกโปรแกรมแตะล็อกแวบเดียว — ยังไม่ต้องบอกว่ารอคิว
            if not told and on_wait is not None and time.monotonic() - since > 2 * POLL:
                told = True
                d = self._info()
                on_wait({"who": str(d.get("who") or "โปรแกรมอื่น"), "detail": str(d.get("detail") or "")})
            time.sleep(POLL)
        try:
            last = self._info().get("pid")
            try:
                tmp = f"{self.path}.{os.getpid()}.tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({"who": who, "detail": detail, "pid": os.getpid()}, f, ensure_ascii=False)
                os.replace(tmp, self.path + ".json")
            except OSError:
                pass  # เป็นแค่ข้อความบอกผู้ใช้ — ล็อกยังทำงาน
            if last not in (None, os.getpid()):
                if cancel_event is not None:
                    cancel_event.wait(SETTLE)
                else:
                    time.sleep(SETTLE)
            yield
        finally:
            with self.mutex:
                self.held -= 1
                self._free(fd)

    def watch(self, *stops):
        """เธรดเฝ้า: โปรแกรมอื่นเริ่มเจนเมื่อไหร่ เรียก stops เพื่อคืน VRAM ที่เราโหลดค้างไว้."""
        def loop():
            while True:
                try:
                    self.check(stops)
                except Exception:  # noqa: BLE001 — เธรดเฝ้าต้องไม่ตาย
                    pass
                time.sleep(WATCH_SECS)
        threading.Thread(target=loop, daemon=True).start()

    def check(self, stops=()):
        with self.mutex:  # ถือไว้ระหว่างปิด — งานใหม่ของเราเองเริ่มแทรกไม่ได้
            self.busy = self._other()
            if self.busy:
                for stop in stops:
                    stop()


LOCK = GpuLock()
