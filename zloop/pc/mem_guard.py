"""메모리 바닥 감시: mem_low 아래면 기록, mem_floor 아래면 작업 하나를 멈춤."""
import json
import os
import re
import signal
import subprocess
import sys
import time

from ..channel import send
from ..core import config, paths, worklog
from . import heavy
from . import host as pc_host

SLOW, FAST = 300, 30  # 평소는 드물게, 바닥 근처만 촘촘히(초)
GIB = 1024 ** 3
RUNTIME = re.compile(r"^(?:\S*/)?(?:python[\d.]*|node)(?:\s|$)", re.I)
WRAPPER = re.compile(r"zloop(?:\.cli)? pc heavy\b")


def elapsed_seconds(elapsed):
    """ps etime `[[일-]시:]분:초` → 초."""
    days, _, clock = elapsed.rpartition("-")
    total = 0
    for part in clock.split(":"):
        total = total * 60 + int(part)
    return int(days or 0) * 86400 + total


def parse_ps(text, size):
    """`ps -o pid=,ppid=,rss=,etime=,args=` → 프로세스 목록. size(pid, rss 바이트)가 메모리를 정함."""
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*(\d+)\s+(\d+)\s+(\d+)\s+([\d:-]+)\s+(.*)", line)
        if m:
            pid = int(m.group(1))
            out.append({"pid": pid, "ppid": int(m.group(2)), "bytes": size(pid, int(m.group(3)) * 1024),
                        "etime": elapsed_seconds(m.group(4)), "cmd": m.group(5)})
    return out


def pick_victim(procs, patterns, protect=()):
    """멈출 차례: 감싸개 없는 1G 넘는 python·node → heavy 작업 → mem_victims 패턴. 같은 층은 늦게 뜬 것부터."""
    by_pid = {p["pid"]: p for p in procs}
    keep = [re.compile(p) for p in protect]
    wrapped = [WRAPPER, *map(re.compile, patterns)]

    def under(proc):
        for _ in range(64):
            if not proc:
                return False
            if any(w.search(proc["cmd"]) for w in wrapped):
                return True
            proc = by_pid.get(proc["ppid"])
        return False

    def found(kind, proc):
        return {"kind": kind, "pid": proc["pid"], "cmd": worklog.mask(proc["cmd"][:160])}

    # 보호 대상(mem_protect)은 어느 층에서도 안 멈춤. 감싸개 판정에는 조상으로 남김
    stoppable = [p for p in procs if not any(k.search(p["cmd"]) for k in keep)]
    loose = [p for p in stoppable if p["bytes"] >= GIB and RUNTIME.search(p["cmd"]) and p["pid"] != os.getpid()
             and ".vscode-server" not in p["cmd"] and not under(p)]
    if loose:
        return found("loose", max(loose, key=lambda p: p["bytes"]))
    latest = sorted(stoppable, key=lambda p: p["etime"])
    for proc in latest:
        if RUNTIME.search(proc["cmd"]) and WRAPPER.search(proc["cmd"]):
            return found("heavy", proc)
    for pattern in wrapped[1:]:
        for proc in latest:
            if pattern.search(proc["cmd"]) and proc["pid"] != os.getpid():
                return found("victim", proc)
    return None


def tick(low, floor, patterns, io, protect=()):
    """한 번 보고 다음에 볼 때까지 기다릴 초를 돌려줌."""
    available = io.available()
    if not available or available >= low:  # 0 은 못 읽음 — 아무것도 안 멈춤
        return SLOW
    procs = io.processes()
    top = sorted(procs, key=lambda p: -p["bytes"])[:10]
    record = {"at": worklog.kst_now(), "avail_mb": available // 1024 ** 2,
              "top": [{"pid": p["pid"], "mb": p["bytes"] // 1024 ** 2, "cmd": worklog.mask(p["cmd"][:120])}
                      for p in top]}
    cleaned = io.clean_tmp()  # 멈추기 전에 시험 임시 폴더부터
    if cleaned:
        record = {**record, "tmp": cleaned}
        available = io.available()
    victim = pick_victim(procs, patterns, protect) if available < floor else None
    if victim:
        record = {**record, "stopped": victim, "result": io.stop(victim)}
    io.log(record)
    return FAST


def _tell_lead(record, log_path):
    victim = record["stopped"]
    try:
        note = send.create("mem-guard", "lead", f"메모리 바닥 {record['avail_mb']}MB — {victim['kind']} 정지")
        note.write_text(f"남은 메모리 {record['avail_mb']}MB 에서 멈춤({record.get('result')}): "
                        f"pid {victim['pid']} {victim['cmd']}\n많이 쓰던 프로세스: {log_path}\n", encoding="utf-8")
    except (OSError, ValueError, TimeoutError) as e:  # 알림 실패가 감시를 멈추지 않음
        print(f"mem_guard: 채널에 못 남김 — {e}", file=sys.stderr)


class _Io:
    def __init__(self, host):
        self.host, self.cleaned_at = host, 0.0

    def available(self):
        return self.host.memory()["available"]

    def processes(self):
        out = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,ppid=,rss=,etime=,args="],
                             capture_output=True, text=True, check=True).stdout
        return parse_ps(out, self.host.process_bytes)

    def clean_tmp(self):
        if time.monotonic() - self.cleaned_at < 600:  # 지울 것 없을 때 30초마다 훑지 않게
            return None
        self.cleaned_at = time.monotonic()
        return self.host.clean_tmp()

    def stop(self, victim):
        try:
            os.kill(victim["pid"], signal.SIGTERM)
            return "SIGTERM"
        except OSError as e:
            return str(e)

    def log(self, record):
        line = json.dumps(record, ensure_ascii=False)
        path = paths.state("mem_guard.jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        if "stopped" in record:
            print(f"mem_guard: {line}", file=sys.stderr)
            _tell_lead(record, path)


def main(loop=False):
    """--loop 거나 systemd 밑이면 상시 고리, 그 밖은 한 번 — 세션이 부른 것이 고리로 남지 않게."""
    host = pc_host()
    io = _Io(host)
    while True:
        places = config.places()
        low = heavy.size_bytes(places.get("mem_low", host.MEM_LOW)) or heavy.size_bytes(host.MEM_LOW)
        floor = heavy.size_bytes(places.get("mem_floor", host.MEM_FLOOR)) or heavy.size_bytes(host.MEM_FLOOR)
        wait = SLOW
        try:
            wait = tick(low, floor, places.get("mem_victims", []), io, places.get("mem_protect", []))
        except (OSError, ValueError, re.error, subprocess.SubprocessError) as e:
            print(f"mem_guard: {e}", file=sys.stderr)
        if not (loop or os.environ.get("INVOCATION_ID")):
            return
        time.sleep(wait)
