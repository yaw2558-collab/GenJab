"""เทส gpu_lock.py ข้ามโปรเซสจริง ไม่ใช้การ์ดจอ (`python test_gpu_lock.py`)."""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import gpu_lock

HOLD = ("import sys, gpu_lock\n"
        "with gpu_lock.GpuLock(sys.argv[1]).hold('web', 'x'):\n"
        "    print('held', flush=True)\n"
        "    sys.stdin.readline()\n")


class GpuLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lock = gpu_lock.GpuLock(os.path.join(self.tmp.name, "gpu.lock"))

    def child(self):
        p = subprocess.Popen([sys.executable, "-c", HOLD, self.lock.path], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True,
                             cwd=os.path.dirname(os.path.abspath(gpu_lock.__file__)))
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdin.close(), p.stdout.close()))
        self.assertEqual(p.stdout.readline().strip(), "held")
        return p

    def test_other_process_blocks_until_done(self):
        p = self.child()
        self.assertEqual(self.lock.other(), {"who": "web", "detail": "x"})
        said = []
        got = threading.Event()

        def work():
            with self.lock.hold("app", on_wait=said.append):
                got.set()
        t = threading.Thread(target=work)
        t.start()
        self.assertFalse(got.wait(1))
        self.assertEqual(said, [{"who": "web", "detail": "x"}])
        p.stdin.write("\n")
        p.stdin.flush()
        self.assertTrue(got.wait(10))
        t.join()
        self.assertIsNone(self.lock.other())

    def test_crash_releases(self):
        p = self.child()
        p.kill()
        p.wait()
        end = time.time() + 5
        while self.lock.other() and time.time() < end:
            time.sleep(0.05)
        with self.lock.hold("app"):
            self.assertIsNone(self.lock.other())  # เราถือเอง ไม่นับเป็นคนอื่น

    def test_idle_side_frees_vram(self):
        stopped = []
        stops = [lambda: stopped.append(1)]
        self.lock.check(stops)
        with self.lock.hold("app"):
            self.lock.check(stops)
        self.assertEqual((stopped, self.lock.busy), ([], None))
        self.child()
        self.lock.check(stops)
        self.assertEqual((stopped, self.lock.busy["who"]), ([1], "web"))

    def test_cancel_while_waiting(self):
        self.child()
        ev = threading.Event()
        threading.Timer(0.3, ev.set).start()
        with self.assertRaises(gpu_lock.WaitCancelled):
            with self.lock.hold("app", cancel_event=ev):
                self.fail("ไม่ควรได้คิว")


if __name__ == "__main__":
    unittest.main()
