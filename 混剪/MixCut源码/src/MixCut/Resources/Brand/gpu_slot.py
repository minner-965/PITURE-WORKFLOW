"""Cooperate with the shared workstation GPU lock while a model is loaded."""
from contextlib import contextmanager
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import uuid

from store import ROOT

# One process is one GPU owner: worker threads of a batch share the slot their process holds.
_held = {}
_held_lock = threading.RLock()


_BOOT_SLACK = 5.0     # boot time from uptime drifts by milliseconds; a lock can only predate boot by being stale
_START_SLACK = 2.0    # process creation times are compared after rounding to the millisecond


def _boot_time():
    """Seconds since the epoch when this machine last started, or None when unknown."""
    try:
        if os.name == "nt":
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetTickCount64.restype = ctypes.c_ulonglong
            return time.time() - kernel.GetTickCount64() / 1000.0
        with open("/proc/stat", encoding="ascii") as stat:
            for line in stat:
                if line.startswith("btime "):
                    return float(line.split()[1])
    except (OSError, AttributeError, ValueError):
        pass
    return None


def _process_started(pid):
    """Creation time of a live process (epoch seconds), or None when it cannot be read."""
    if type(pid) is not int or pid <= 0:
        return None
    if os.name == "nt":
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None
            ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
            return ticks / 1e7 - 11644473600.0  # FILETIME counts 100 ns from 1601-01-01
        finally:
            kernel.CloseHandle(handle)
    try:
        boot = _boot_time()
        with open(f"/proc/{pid}/stat", encoding="ascii") as stat:
            ticks = float(stat.read().rsplit(")", 1)[1].split()[19])
        return boot + ticks / os.sysconf("SC_CLK_TCK") if boot is not None else None
    except (OSError, ValueError, IndexError):
        return None


def _epoch(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def owner_alive(record):
    """Whether the process that wrote this lock still holds it.

    A PID alone is not enough: after a reboot or a long run Windows reuses PIDs
    (2026-12-09 a lock from before a reboot pointed at the Themes svchost). The
    lock is stale when it was written before this boot, or when the PID now
    belongs to a process started at a different time than the recorded owner.
    """
    if not isinstance(record, dict):
        return False
    pid = record.get("pid", record.get("进程号"))
    if not _alive(pid):
        return False
    boot = _boot_time()
    written = _epoch(record.get("started_at"))
    recorded_boot = _epoch(record.get("boot_time"))
    if boot is not None:
        if recorded_boot is not None and recorded_boot < boot - _BOOT_SLACK:
            return False
        if written is not None and written < boot - _BOOT_SLACK:
            return False
    recorded_start = _epoch(record.get("process_started"))
    if recorded_start is not None and type(pid) is int:
        actual = _process_started(pid)
        if actual is not None and abs(actual - recorded_start) > _START_SLACK:
            return False
    return True


def _alive(pid):
    if type(pid) is not int or pid <= 0:
        return True  # An unknown owner may still be using the GPU.
    if os.name == "nt":
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            return ctypes.get_last_error() != 87  # ERROR_INVALID_PARAMETER means no such PID.
        try:
            return kernel.WaitForSingleObject(handle, 0) != 0
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


@contextmanager
def _guard(folder):
    # Serialize stale-owner recovery so two workers cannot remove one another's lock.
    with (folder / ".mixcut-gpu.guard").open("a+b") as file:
        if os.name == "nt":
            import msvcrt
            if file.seek(0, 2) == 0:
                file.write(b"0")
                file.flush()
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(file.fileno(), fcntl.LOCK_UN)


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except (ValueError, UnicodeError):
        return {}  # Another producer may be finishing its write.


class GpuBusy(Exception):
    """GPU work was skipped because another job holds the GPU; the caller queues it for later."""


def held_by_other(folder=None):
    """True while another live process (film, face swap, cleanup) holds the shared GPU lock."""
    root = Path(os.environ.get("MIXCUT_MATRIX_WORKSPACE", ROOT))
    path = Path(folder or os.environ.get("MIXCUT_GPU_BOARD", root / "矩阵制片/看板")) / "显卡占用.lock"
    current = _read(path)
    if not isinstance(current, dict): return False
    pid = current.get("pid", current.get("进程号"))
    try: pid = int(pid)
    except (TypeError, ValueError): return False
    return pid != os.getpid() and owner_alive({**current, "pid": pid})


def _queue(folder):
    return Path(folder) / "显卡排队"


def others_waiting(folder=None):
    """True while a live process other than this one is queued for the GPU lock.
    A long-running holder (the batch's shared vision model) checks this and steps aside."""
    root = Path(os.environ.get("MIXCUT_MATRIX_WORKSPACE", ROOT))
    queue = _queue(folder or os.environ.get("MIXCUT_GPU_BOARD", root / "矩阵制片/看板"))
    try:
        entries = list(queue.glob("*.json"))
    except OSError:
        return False
    for entry in entries:
        record = _read(entry)
        if not isinstance(record, dict):
            continue
        try:
            pid = int(record.get("pid"))
        except (TypeError, ValueError):
            continue
        if pid == os.getpid():
            continue
        if owner_alive({**record, "pid": pid}):
            return True
        entry.unlink(missing_ok=True)
    return False


def yield_to_gpu_jobs(on_wait=None, interval=10):
    """Background queues (material intake, reference transcription) call this between items:
    they start new work only while nobody else holds the GPU, so film and face swap go first."""
    notified = False
    while held_by_other():
        if on_wait and not notified:
            on_wait("出片或换人片正在用显卡，后台排在后面等它做完")
            notified = True
        time.sleep(interval)


@contextmanager
def gpu_slot(owner, *, folder=None, on_wait=None, interval=2, wait_seconds=None):
    root = Path(os.environ.get("MIXCUT_MATRIX_WORKSPACE", ROOT))
    folder = Path(folder or os.environ.get("MIXCUT_GPU_BOARD", root / "矩阵制片/看板")).resolve()
    held = _held
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "显卡占用.lock"
    _held_lock.acquire()
    try:
        _acquire(owner, folder, path, held, on_wait, interval, wait_seconds)
        held[path][1] += 1
    finally:
        _held_lock.release()
    try:
        yield
    finally:
        with _held_lock:
            held[path][1] -= 1
            if held[path][1] == 0:
                record, _ = held.pop(path)
                with _guard(folder):
                    current = _read(path)
                    if isinstance(current, dict) and current.get("token") == record["token"]:
                        path.unlink(missing_ok=True)


def _acquire(owner, folder, path, held, on_wait, interval, wait_seconds):
    if path not in held:
        record = {"owner": owner, "pid": os.getpid(), "started_at": datetime.now(timezone.utc).isoformat(),
                  "process_started": _process_started(os.getpid()), "boot_time": _boot_time(),
                  "token": uuid.uuid4().hex}
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, encoding="utf-8", delete=False) as stage:
            json.dump(record, stage, ensure_ascii=False)
        staged = Path(stage.name)
        marker = _queue(folder) / (record["token"] + ".json")
        try:
            notified = None
            timeout = os.environ.get("MIXCUT_GPU_WAIT_SECONDS") if wait_seconds is None else wait_seconds
            deadline = time.monotonic() + max(0, float(timeout)) if timeout not in (None,"") else None
            while True:
                with _guard(folder):
                    current = _read(path)
                    if isinstance(current, dict) and not owner_alive(current):
                        path.unlink(missing_ok=True)
                    try:
                        os.link(staged, path)  # Atomic exclusive creation, with complete metadata.
                    except FileExistsError:
                        pass
                    else:
                        held[path] = [record, 0]
                        break
                if not marker.exists() and (deadline is None or time.monotonic() < deadline):
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    marker.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
                label = current.get("owner", current.get("占用方", "其他任务")) if isinstance(current, dict) else "其他任务"
                if on_wait and label != notified:
                    on_wait(f"显卡由{label}使用，正在排队")
                    notified = label
                if deadline is not None and time.monotonic() >= deadline:
                    raise TimeoutError(f"显卡由{label}使用，任务将重新排队")
                time.sleep(interval)
        finally:
            staged.unlink(missing_ok=True)
            marker.unlink(missing_ok=True)
