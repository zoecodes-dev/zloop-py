"""무거운 작업 자리: 여러 세션이 한 PC 메모리를 나눠 씀. 자리·대기표는 파일 잠금이라 주인이 죽으면 풀림."""
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from ..core import config, lock, paths, worklog
from . import host as pc_host

HELD = "ZLOOP_HEAVY_HELD"
SHORT_SECONDS = 600  # 짧은 일 자리를 긴 일이 못 쥐게 끊음
STALE_SECONDS = 60   # 살아 있어도 대기표를 안 갱신하면 치움
UNITS = {"G": 1024 ** 3, "M": 1024 ** 2}


def size_bytes(text):
    """"3G"·"1536M"·"2"(G) → 바이트. 꼴이 다르면 None."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([GM])?", str(text), re.I)
    return int(float(m.group(1)) * UNITS[(m.group(2) or "G").upper()]) if m else None


def heavy_mem(host, places):
    return places.get("heavy_mem") or host.HEAVY_MEM


def slot_count(host, places, now=None):
    if os.environ.get("ZLOOP_HEAVY_SLOTS"):
        return max(1, int(os.environ["ZLOOP_HEAVY_SLOTS"]))
    # 낮 08~20시만 heavy_slots_day — 밤엔 끊겨도 다시 켤 사람 없음
    day = 8 <= (now or datetime.now(worklog.KST)).hour < 20
    slots = int((day and places.get("heavy_slots_day")) or places.get("heavy_slots") or host.SLOTS)
    # 자리가 풀릴 때 한꺼번에 몰리지 않게 남은 메모리 몫까지만(0 은 못 읽음)
    available = host.memory()["available"]
    each = size_bytes(heavy_mem(host, places)) or size_bytes(host.HEAVY_MEM)
    return min(slots, max(1, available // each)) if available else slots


def _try_lock(path):
    """잠그면 fd, 남이 쥐고 있으면 None."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def _json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def tickets():
    """산 대기표를 차례대로 (차례, 이름, 파일). 이름 앞 q<순서>_ 가 먼저, 같으면 먼저 온 순."""
    out = []
    for path in paths.state("heavy_queue").glob("*.json"):
        fd = _try_lock(path)
        dead = fd is not None
        if dead:
            os.close(fd)
        try:
            if dead or time.time() - path.stat().st_mtime > STALE_SECONDS:
                path.unlink()
                continue
        except FileNotFoundError:
            continue
        t = _json(path)
        ranked = re.match(r"q(\d)_", t.get("name", ""))
        out.append(((int(ranked.group(1)) if ranked else 9, t.get("ts", 0), t.get("pid", 0)), t.get("name", "?"), path))
    return sorted(out)


def _take_slot(index, name):
    fd = _try_lock(paths.state("heavy_slots", str(index)))
    if fd is not None:
        os.ftruncate(fd, 0)
        os.write(fd, json.dumps({"pid": os.getpid(), "name": name}, ensure_ascii=False).encode())
    return fd


def _is_held(path):
    fd = _try_lock(path)
    if fd is None:
        return True
    os.close(fd)
    return False


def release(got):
    for _, fd in got:
        os.ftruncate(fd, 0)
        os.close(fd)


def _new_ticket(name):
    stamp = time.time_ns()
    path = paths.state("heavy_queue", f"{stamp}-{os.getpid()}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = _try_lock(path)
    os.write(fd, json.dumps({"pid": os.getpid(), "name": name, "ts": stamp}, ensure_ascii=False).encode())
    return path, fd


def _drop(ticket):
    if ticket:
        ticket[0].unlink(missing_ok=True)
        os.close(ticket[1])


def _default_slots():
    return slot_count(pc_host(), config.places())


def acquire(count=1, name="?", short=False, at_least=None, slots=_default_slots, poll=2.0,
            log=lambda message: print(message, file=sys.stderr)):
    """자리 (번호, fd) 목록을 받을 때까지 기다림. at_least 만 차면 받은 만큼으로 출발.

    short(10분 안 일)는 마지막 자리를 받고, 자리가 둘 이상이면 줄을 안 섬.
    """
    if os.environ.get(HELD):
        return []
    paths.state("heavy_slots").mkdir(parents=True, exist_ok=True)
    ticket, said = None, 0.0
    try:
        while True:
            total = slots()  # 기다리는 동안 설정이 바뀌면 바로 닿게
            with lock.locked(paths.state("heavy.lock"), timeout=60):
                queue = tickets()
                line_up = not short or (total < 2 and bool(queue))
                top = total if short or total < 2 else total - 1
                want = min(max(1, count), top)
                need = max(1, min(at_least or want, want))
                start = total - 1 if not line_up and queue else 0
                if not line_up or not queue or (ticket and queue[0][2] == ticket[0]):
                    # 자리를 줄이기 전에 잡힌 높은 번호 자리도 셈
                    higher = sum(int(p.name) >= total and _is_held(p)
                                 for p in paths.state("heavy_slots").iterdir())
                    got = []
                    for index in range(start, top):
                        if len(got) >= min(want, total - higher):
                            break
                        fd = _take_slot(index, name)
                        if fd is not None:
                            got.append((index, fd))
                    if len(got) >= need:
                        return got
                    release(got)
                if line_up and not ticket:
                    ticket = _new_ticket(name)
                elif ticket:
                    try:
                        os.utime(ticket[0])
                    except FileNotFoundError:
                        os.close(ticket[1])
                        ticket = None
            if time.time() - said > 30:
                owners = [_json(p) for p in sorted(paths.state("heavy_slots").iterdir())]
                who = " · ".join(f"{o.get('name')}(pid {o.get('pid')})" for o in owners if o)
                log(f"무거운 작업 자리 {total} 이 다 참 — 기다림: {who}")
                said = time.time()
            time.sleep(poll)
    finally:
        _drop(ticket)


def _job_tmp(places):
    """TMPDIR 이 없거나 /tmp(WSL 은 메모리)면 일마다 디스크 자리를 만듦."""
    current = os.environ.get("TMPDIR")
    if current and os.path.realpath(current) != os.path.realpath("/tmp"):
        return None
    root = Path(places.get("scratch_root") or paths.state("tmp")).expanduser()
    try:
        root.mkdir(parents=True, exist_ok=True)
        # 감싸개째 죽은 자리
        for left in root.iterdir():
            m = re.match(r"zh(\d+)_", left.name)
            if m and not _alive(int(m.group(1))):
                shutil.rmtree(left, ignore_errors=True)
        return tempfile.mkdtemp(prefix=f"zh{os.getpid()}_", dir=root)
    except OSError:
        return None  # 스크래치를 못 만들면 그대로


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def _kill_group(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass


def _supervise(host, cmd, mem, cpu, env, limit_seconds):
    """명령을 새 프로세스 묶음으로 돌림. 상한 넘으면 137, 시간 넘으면 124."""
    try:
        proc = subprocess.Popen(host.wrap(cmd, mem, cpu), env=env, start_new_session=True)
    except OSError as e:
        print(f"zloop heavy: {e}", file=sys.stderr)
        return 127
    forwarded = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    before = [signal.signal(s, lambda number, _: _kill_group(proc, number)) for s in forwarded]
    awake = host.keep_awake(os.getpid())
    side = subprocess.Popen(awake) if awake else None
    deadline = limit_seconds and time.monotonic() + limit_seconds
    try:
        while True:
            try:
                code = proc.wait(timeout=0.5)
                return 128 - code if code < 0 else code
            except subprocess.TimeoutExpired:
                pass
            # shortcut: 0.5초 사이에 치솟는 메모리는 늦게 잡음(macOS), 엄격해야 하면 간격을 줄임
            used = host.group_bytes(proc.pid)
            if used is not None and used > mem:
                _kill_group(proc, signal.SIGKILL)
                proc.wait()
                return 137
            if deadline and time.monotonic() > deadline:
                _kill_group(proc, signal.SIGTERM)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    _kill_group(proc, signal.SIGKILL)
                    proc.wait()
                return 124
    finally:
        if proc.poll() is None:
            _kill_group(proc, signal.SIGKILL)
        if side:
            side.terminate()
        for s, handler in zip(forwarded, before):
            signal.signal(s, handler)


def _log_run(queued, started, cmd, name, mem, code):
    now = datetime.now(worklog.KST)
    stamp = "%Y-%m-%d %H:%M:%S"
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    role = _json(paths.state("sessions", f"{Path(sid).name}.json")).get("role") if sid else None
    row = {"start": (now - timedelta(seconds=time.time() - started)).strftime(stamp), "end": now.strftime(stamp),
           "sec": round(time.time() - started), "wait": round(started - queued), "role": role,
           "sid": sid[:8] or None, "name": name, "cmd": worklog.mask(" ".join(cmd)[:160]),
           "exit": code, "oom": code == 137, "mem": mem}
    try:
        with open(paths.state("heavy_runs.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as e:  # 기록 고장이 실행 결과를 바꾸지 않음
        worklog.log_error("heavy", str(e))


def runs_table(count=20):
    try:
        lines = paths.state("heavy_runs.jsonl").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    rows = [json.loads(line) for line in lines if line.startswith("{") and line.endswith("}")]
    shown = [f"{r['start']} ~ {r['end'][11:]} · {r['sec']}초 · exit {r['exit']}"
             f"{'(메모리 상한)' if r['oom'] else ''} · {r['role'] or '-'} · {r['cmd']}" for r in rows[-count:]]
    return "\n".join([f"heavy 실행 {len(rows)} 중 마지막 {len(shown)}", *shown])


def run(cmd, name=None, mem=None, count=1, short=False):
    host, places = pc_host(), config.places()
    mem = mem or heavy_mem(host, places)
    limit = size_bytes(mem)
    if limit is None:
        raise ValueError(f"메모리 크기는 3G·1536M 꼴: {mem}")
    name = name or " ".join(cmd)[:60]
    queued = time.time()
    got = acquire(count, name, short=short)
    started, tmp, code = time.time(), _job_tmp(places), 1
    try:
        env = {**os.environ, HELD: "1", **({"TMPDIR": tmp} if tmp else {})}
        code = _supervise(host, cmd, limit, places.get("heavy_cpu"), env, SHORT_SECONDS if short else None)
        if code == 137:
            print(f"zloop heavy: 메모리 상한({mem})을 넘어 이 작업만 멈춤 — --mem 을 올리거나 나눠 돌리기",
                  file=sys.stderr)
        return code
    finally:
        _log_run(queued, started, cmd, name, mem, code)
        release(got)
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
