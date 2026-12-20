import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime

import pytest

from zloop.core import paths
from zloop.pc import heavy

GIB = 1024 ** 3
CLI = [sys.executable, "-m", "zloop.cli", "pc", "heavy"]
QUIET = {"poll": 0.05, "log": lambda message: None}


class Host:
    SLOTS = 4
    HEAVY_MEM = "3G"

    def __init__(self, available):
        self.available = available

    def memory(self):
        return {"available": self.available}


@pytest.fixture(autouse=True)
def no_outer_slot(monkeypatch):
    for name in (heavy.HELD, "ZLOOP_HEAVY_SLOTS"):
        monkeypatch.delenv(name, raising=False)


def run(*args, **kwargs):
    return subprocess.run([*CLI, *args], capture_output=True, text=True, timeout=30, **kwargs)


def held():
    return [p.name for p in paths.state("heavy_slots").glob("*") if p.read_text()]


def take(total, **kwargs):
    got = heavy.acquire(slots=lambda: total, **{**QUIET, **kwargs})
    return got, [i for i, _ in got]


def blocked(total, **kwargs):
    """0.3초 안에 자리를 못 받으면 True."""
    class Timeout(Exception):
        pass

    def alarm(*_):
        raise Timeout

    signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, 0.3)
    try:
        heavy.release(take(total, **kwargs)[0])
        return False
    except Timeout:
        return True
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def test_size_bytes():
    assert heavy.size_bytes("3G") == 3 * GIB and heavy.size_bytes("1536M") == 1536 * 1024 ** 2
    assert heavy.size_bytes("2") == 2 * GIB and heavy.size_bytes("lots") is None


@pytest.mark.parametrize("hour,expected", [(8, 2), (19, 2), (20, 1), (3, 1)])
def test_day_slots_only_between_8_and_20(hour, expected):
    places = {"heavy_slots": 1, "heavy_slots_day": 2}
    assert heavy.slot_count(Host(64 * GIB), places, datetime(2026, 12, 14, hour)) == expected


@pytest.mark.parametrize("available,expected", [(1, 1), (5, 1), (6, 2), (9, 3), (64, 4), (0, 4)])
def test_slots_follow_available_memory(available, expected):
    assert heavy.slot_count(Host(available * GIB), {}, datetime(2026, 12, 14, 10)) == expected


def test_last_slot_is_kept_for_short_jobs():
    first, ids = take(2)
    assert ids == [0]
    assert blocked(2), "긴 일이 짧은 일 자리를 받음"
    second, ids = take(2, short=True)
    assert ids == [1]
    heavy.release(first + second)
    assert held() == []


def test_at_least_starts_with_what_is_left():
    first, _ = take(3)
    got, ids = take(3, count=3, at_least=1)
    assert ids == [1]
    heavy.release(first + got)


def test_slots_taken_before_a_shrink_still_count():
    wide, _ = take(4, count=3)
    assert blocked(1)
    heavy.release(wide)


def ticket(name, stamp, lock=True, age=0):
    queue = paths.state("heavy_queue")
    queue.mkdir(parents=True, exist_ok=True)
    path = queue / f"{stamp}-{os.getpid()}.json"
    path.write_text(json.dumps({"pid": os.getpid(), "name": name, "ts": stamp}))
    fd = None
    if lock:
        fd = os.open(path, os.O_RDWR)
        heavy.fcntl.flock(fd, heavy.fcntl.LOCK_EX)
    if age:
        os.utime(path, (time.time() - age,) * 2)
    return path, fd


def test_live_ticket_ahead_blocks_and_dead_or_stale_ones_are_removed():
    path, fd = ticket("앞", 1)
    assert blocked(1)
    os.close(fd)
    assert not blocked(1) and not path.exists()
    path, fd = ticket("멈춤", 2, age=120)
    assert not blocked(1) and not path.exists()
    os.close(fd)


def test_queue_order_prefers_q_prefix_then_arrival():
    opened = [ticket(n, i + 1) for i, n in enumerate(["t163e", "f2_fix2", "q1_form", "q3_suite", "q1_pack"])]
    assert [t[1] for t in heavy.tickets()] == ["q1_form", "q1_pack", "q3_suite", "t163e", "f2_fix2"]
    for _, fd in opened:
        os.close(fd)


def test_short_job_goes_last_slot_when_long_job_waits():
    _, fd = ticket("긴 묶음", 1)
    got, ids = take(2, short=True)
    assert ids == [1]
    heavy.release(got)
    assert blocked(1, short=True), "자리 1 이면 짧은 일도 줄에 섬"
    os.close(fd)


def test_exit_code_passes_through_slot_is_freed_and_run_is_logged():
    assert run("--name", "a", "--", "sh", "-c", "exit 3").returncode == 3
    assert held() == []
    row = json.loads(paths.state("heavy_runs.jsonl").read_text().splitlines()[-1])
    assert (row["exit"], row["oom"], row["name"]) == (3, False, "a")
    assert "heavy 실행 1 중 마지막 1" in run("--runs", "5").stdout


def test_missing_command_is_127():
    assert run("--", "/no/such/command").returncode == 127


@pytest.mark.parametrize("total,shorts", [(2, [False, True, False, True]), (3, [False] * 4)])
def test_four_jobs_run_two_at_a_time(tmp_path, monkeypatch, total, shorts):
    monkeypatch.setenv("ZLOOP_HEAVY_SLOTS", str(total))
    log = tmp_path / "log"
    job = f"import time; f=open({str(log)!r},'a'); f.write('+'); f.flush(); time.sleep(1); f.write('-')"
    procs = [subprocess.Popen([*CLI, *(["--short"] if s else []), "--", sys.executable, "-c", job],
                              stderr=subprocess.DEVNULL) for s in shorts]
    assert [p.wait(timeout=60) for p in procs] == [0] * 4
    running = [0]
    for mark in log.read_text():
        running.append(running[-1] + (1 if mark == "+" else -1))
    assert max(running) == 2


def test_dead_owner_slot_is_reused(monkeypatch):
    monkeypatch.setenv("ZLOOP_HEAVY_SLOTS", "1")
    holder = subprocess.Popen([*CLI, "--", "sleep", "5"], stderr=subprocess.DEVNULL)
    deadline = time.time() + 10
    while not held() and time.time() < deadline:
        time.sleep(0.05)
    holder.kill()
    holder.wait()
    assert run("--", "true").returncode == 0


@pytest.mark.skipif(sys.platform != "darwin", reason="WSL 상한은 systemd-run 이 맡음")
def test_only_the_job_over_its_memory_cap_is_stopped():
    hog = "import time; b=b'x'*(400<<20); time.sleep(10)"
    big = run("--mem", "150M", "--", sys.executable, "-c", hog)
    assert big.returncode == 137 and "메모리 상한" in big.stderr
    assert run("--mem", "150M", "--", sys.executable, "-c", "b=b'x'*(20<<20)").returncode == 0


def test_job_gets_its_own_tmpdir_and_dead_ones_are_swept(tmp_path, monkeypatch):
    scratch = tmp_path / "scratch"
    dead = subprocess.Popen(["true"])
    dead.wait()
    (scratch / f"zh{dead.pid}_left").mkdir(parents=True)
    paths.places_file().write_text(f'scratch_root = "{scratch}"\n')
    monkeypatch.setenv("TMPDIR", "/tmp/")
    seen = run("--", "sh", "-c", 'echo "$TMPDIR"').stdout.strip()
    assert seen.startswith(str(scratch / "zh")) and list(scratch.iterdir()) == []
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    assert run("--", "sh", "-c", 'echo "$TMPDIR"').stdout.strip() == str(tmp_path)


def test_signal_is_forwarded_and_slot_freed():
    proc = subprocess.Popen([*CLI, "--", "sh", "-c", "echo up; exec sleep 20"],
                            stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline() == "up\n"
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=10) == 128 + signal.SIGTERM and held() == []
