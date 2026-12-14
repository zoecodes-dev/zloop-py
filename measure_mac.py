#!/usr/bin/env python3
"""macOS 실측: 메모리·스왑·디스크 표, 또는 명령 하나의 메모리 최고치.

  python3 measure_mac.py                 # 60초 동안 2초마다 재서 최소·가운데·최대
  python3 measure_mac.py -- pytest -q    # 그 명령(프로세스 묶음)의 footprint 합 최고치
  python3 measure_mac.py --selftest
"""
import ctypes
import os
import re
import shutil
import statistics
import subprocess
import sys
import time

GIB = 1024 ** 3


def out(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def parse_vm_stat(text):
    """vm_stat 출력 → (바로 쓸 수 있는 바이트, 압축기가 차지한 바이트)."""
    page = int(re.search(r"page size of (\d+)", text).group(1))
    pages = {k: int(v) for k, v in re.findall(r'^"?([^:"]+)"?:\s+(\d+)\.', text, re.M)}
    avail = pages["Pages free"] + pages["Pages inactive"] + pages["Pages purgeable"]
    return avail * page, pages["Pages occupied by compressor"] * page


def parse_swap_used(text):
    return float(re.search(r"used = ([\d.]+)M", text).group(1)) * 1024 ** 2


def sample():
    avail, comp = parse_vm_stat(out("vm_stat"))
    return {
        "남은 메모리(free+inactive+purgeable) GiB": avail / GIB,
        "압축기 점유 GiB": comp / GIB,
        "스왑 사용 GiB": parse_swap_used(out("sysctl", "-n", "vm.swapusage")) / GIB,
        "memorystatus_level %": float(out("sysctl", "-n", "kern.memorystatus_level")),
    }


def report(samples=30, interval=2):
    rows = []
    for i in range(samples):
        rows.append(sample())
        if i < samples - 1:
            time.sleep(interval)
    total = int(out("sysctl", "-n", "hw.memsize")) / GIB
    cpu = out("sysctl", "-n", "machdep.cpu.brand_string").strip()
    cores = out("sysctl", "-n", "hw.ncpu").strip()
    print(f"{cpu} · {cores}코어 · {total:.0f} GiB · 디스크 여유 {shutil.disk_usage('/').free / GIB:.1f} GiB")
    print(f"{samples}회 × {interval}초\n\n| 값 | 최소 | 가운데 | 최대 |\n| --- | --- | --- | --- |")
    for key in rows[0]:
        v = [r[key] for r in rows]
        print(f"| {key} | {min(v):.2f} | {statistics.median(v):.2f} | {max(v):.2f} |")


def group_pids(ps_text, pgid):
    """`ps -axo pgid=,pid=` 출력에서 한 묶음의 pid 들."""
    pairs = (line.split() for line in ps_text.splitlines() if line.strip())
    return [int(pid) for g, pid in pairs if int(g) == pgid]


def footprint(pid):
    """physical footprint(바이트). RSS 와 달리 GPU(MPS)·압축된 쪽까지 셈. 이미 끝났으면 0."""
    buf = (ctypes.c_uint64 * 32)()  # rusage_info_v0: uuid 16바이트 뒤 8번째 칸이 phys_footprint
    lib = ctypes.CDLL("/usr/lib/libproc.dylib")
    return buf[9] if lib.proc_pid_rusage(pid, 0, ctypes.byref(buf)) == 0 else 0


def peak(cmd, interval=0.5):
    # shortcut: interval 사이의 순간값은 놓침, 상한을 엄격히 지켜야 하면 간격을 줄이거나 프로세스별 lifetime_max 로 교체
    proc = subprocess.Popen(cmd, start_new_session=True)
    top = 0
    try:
        while proc.poll() is None:
            pids = group_pids(out("ps", "-axo", "pgid=,pid="), proc.pid)
            top = max(top, sum(map(footprint, pids)))
            time.sleep(interval)
    finally:
        if proc.poll() is None:
            proc.terminate()
    print(f"\n최고 footprint 합 {top / GIB:.2f} GiB · exit {proc.returncode}", file=sys.stderr)
    return proc.returncode


def selftest():
    text = (
        "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
        "Pages free: 10.\nPages inactive: 20.\nPages purgeable: 2.\n"
        '"Translation faults": 5.\nPages occupied by compressor: 4.\n'
    )
    assert parse_vm_stat(text) == (32 * 16384, 4 * 16384)
    assert parse_swap_used("total = 5120.00M  used = 2.00M  free = 1.00M") == 2 * 1024 ** 2
    assert group_pids(" 7 100\n 8 999\n 7  50\n", 7) == [100, 50]
    assert footprint(os.getpid()) > 1024 ** 2
    print("ok")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--selftest"]:
        selftest()
    elif args[:1] == ["--"] and args[1:]:
        sys.exit(peak(args[1:]))
    elif not args:
        report()
    else:
        sys.exit(__doc__)
