"""Stale GPU-lock recovery: reused PIDs and locks from before the last boot are released; a live owner is kept."""
import json, os, subprocess, sys, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path

import gpu_slot

HOLDER = r'''
import sys, time
sys.path.insert(0, sys.argv[1])
import gpu_slot
with gpu_slot.gpu_slot("holder-test", folder=sys.argv[2]):
    print("held", flush=True)
    time.sleep(60)
'''


class GpuSlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name); self.lock = self.folder / "显卡占用.lock"
        # A live process that is not this one: its PID is "in use" just like a recycled PID.
        self.other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: (self.other.kill(), self.other.wait()))
        time.sleep(0.3)

    def write(self, **fields):
        record = {"owner": "旧任务", "pid": self.other.pid, "token": "old",
                  "started_at": datetime.now(timezone.utc).isoformat(), **fields}
        self.lock.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    def acquire_quickly(self):
        with gpu_slot.gpu_slot("new-task", folder=self.folder, wait_seconds=1, interval=0.1):
            current = json.loads(self.lock.read_text(encoding="utf-8"))
            self.assertEqual(current["owner"], "new-task")
            self.assertIsNotNone(current["boot_time"])
            self.assertAlmostEqual(current["process_started"], gpu_slot._process_started(os.getpid()), delta=0.01)

    def test_reused_pid_is_stale(self):
        actual = gpu_slot._process_started(self.other.pid)
        self.write(process_started=actual - 3600)  # the recorded owner started an hour before this PID's process
        self.assertFalse(gpu_slot.owner_alive(json.loads(self.lock.read_text(encoding="utf-8"))))
        self.acquire_quickly()

    def test_lock_written_before_boot_is_stale(self):
        before = gpu_slot._boot_time() - 180
        self.write(started_at=datetime.fromtimestamp(before, timezone.utc).isoformat())  # legacy lock: no new fields
        self.acquire_quickly()

    def test_recorded_boot_older_than_current_boot_is_stale(self):
        self.write(boot_time=gpu_slot._boot_time() - 86400, process_started=gpu_slot._process_started(self.other.pid))
        self.assertFalse(gpu_slot.owner_alive(json.loads(self.lock.read_text(encoding="utf-8"))))

    def test_legacy_lock_of_live_owner_is_kept(self):
        self.write()  # written after boot, no start time recorded: the PID check alone decides
        self.assertTrue(gpu_slot.owner_alive(json.loads(self.lock.read_text(encoding="utf-8"))))

    def test_live_holder_is_not_removed(self):
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(Path(gpu_slot.__file__).parent), str(self.folder)],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (holder.kill(), holder.wait(), holder.stdout.close()))
        self.assertEqual(holder.stdout.readline().strip(), "held")
        record = json.loads(self.lock.read_text(encoding="utf-8"))
        self.assertTrue(gpu_slot.owner_alive(record))
        messages = []
        with self.assertRaises(TimeoutError):
            with gpu_slot.gpu_slot("waiting", folder=self.folder, wait_seconds=0.5, interval=0.1, on_wait=messages.append):
                pass
        self.assertEqual(messages, ["显卡由holder-test使用，正在排队"])
        self.assertEqual(json.loads(self.lock.read_text(encoding="utf-8"))["token"], record["token"])
        os.environ["MIXCUT_GPU_BOARD"] = str(self.folder)
        try:
            self.assertTrue(gpu_slot.held_by_other())
        finally:
            os.environ.pop("MIXCUT_GPU_BOARD")
        holder.kill(); holder.wait()
        self.acquire_quickly()  # owner gone: PID no longer exists


    def test_threads_of_one_process_share_the_slot(self):
        import threading
        entered=[]
        def inner():
            with gpu_slot.gpu_slot("worker", folder=self.folder, wait_seconds=0):
                entered.append(threading.current_thread().name)
        with gpu_slot.gpu_slot("batch", folder=self.folder):
            worker=threading.Thread(target=inner, name="w"); worker.start(); worker.join(5)
            self.assertEqual(entered, ["w"]); self.assertTrue(self.lock.exists())
        self.assertFalse(self.lock.exists())

    def test_others_waiting_sees_live_queued_processes_only(self):
        queue = self.folder / "显卡排队"; queue.mkdir()
        mine = queue / "mine.json"; mine.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
        self.assertFalse(gpu_slot.others_waiting(self.folder))
        dead = queue / "dead.json"; dead.write_text(json.dumps({"pid": 4000000}), encoding="utf-8")
        self.assertFalse(gpu_slot.others_waiting(self.folder)); self.assertFalse(dead.exists())
        (queue / "other.json").write_text(json.dumps({"pid": self.other.pid}), encoding="utf-8")
        self.assertTrue(gpu_slot.others_waiting(self.folder))

    def test_a_blocked_waiter_is_listed_until_it_gives_up(self):
        import threading
        self.write()
        errors = []
        def wait():
            try:
                with gpu_slot.gpu_slot("waiter", folder=self.folder, wait_seconds=1.5, interval=0.1): pass
            except TimeoutError as exc:
                errors.append(exc)
        waiter = threading.Thread(target=wait); waiter.start()
        queue = self.folder / "显卡排队"; listed = False
        for _ in range(50):
            if list(queue.glob("*.json")): listed = True; break
            time.sleep(0.05)
        waiter.join(5)
        self.assertTrue(listed); self.assertEqual(len(errors), 1)
        self.assertEqual(list(queue.glob("*.json")), [])

if __name__ == "__main__":
    unittest.main()
