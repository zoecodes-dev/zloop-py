"""macOS 층: 메모리 읽기·실측, 터미널 띄우기, launchd, 잠자기 방지."""
import ctypes
import os
import plistlib
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

GIB = 1024 ** 3
DISK_FLOOR_GB = 10  # 추측 — 228GiB 맥에서 여유 15.8GiB 가 평소였음
DOCS_DEFAULT = "~/Documents/zloop"
SKIP_DIRS = ("Library",)  # 열어 볼 일 없고 접근 권한 창이 뜸
# 16GiB 맥 시작값(추측): 평소 남은 메모리 3GiB 안팎, bge-m3 적재 3.73GiB
SLOTS, HEAVY_MEM, MEM_LOW, MEM_FLOOR = 1, "4G", "2G", "1G"
PRESSURE = {1: "정상", 2: "주의", 4: "위험"}


def out(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def parse_vm_stat(text):
    """vm_stat 출력 → (바로 쓸 수 있는 바이트, 압축기가 차지한 바이트)."""
    page = int(re.search(r"page size of (\d+)", text).group(1))
    pages = {k: int(v) for k, v in re.findall(r'^"?([^:"]+)"?:\s+(\d+)\.', text, re.M)}
    avail = pages["Pages free"] + pages["Pages inactive"] + pages["Pages purgeable"]
    return avail * page, pages["Pages occupied by compressor"] * page


def parse_swap_used(text):
    return int(float(re.search(r"used = ([\d.]+)M", text).group(1)) * 1024 ** 2)


def memory(out=out):
    level = int(out("sysctl", "-n", "kern.memorystatus_vm_pressure_level"))
    return {
        "total": int(out("sysctl", "-n", "hw.memsize")),
        "available": parse_vm_stat(out("vm_stat"))[0],
        "swap_used": parse_swap_used(out("sysctl", "-n", "vm.swapusage")),
        "pressure": PRESSURE.get(level, str(level)),
        "pressed": level > 1,
    }


def extra_rows():
    return []


def group_pids(ps_text, pgid):
    """`ps -axo pgid=,pid=` 출력에서 한 묶음의 pid 들."""
    pairs = (line.split() for line in ps_text.splitlines() if line.strip())
    return [int(pid) for g, pid in pairs if int(g) == pgid]


def footprint(pid):
    """physical footprint(바이트). RSS 와 달리 GPU(MPS)·압축된 쪽까지 셈. 이미 끝났으면 0."""
    buf = (ctypes.c_uint64 * 32)()  # rusage_info_v0: uuid 16바이트 뒤 8번째 칸이 phys_footprint
    lib = ctypes.CDLL("/usr/lib/libproc.dylib")
    return buf[9] if lib.proc_pid_rusage(pid, 0, ctypes.byref(buf)) == 0 else 0


def group_bytes(pgid):
    """프로세스 묶음의 footprint 합."""
    return sum(map(footprint, group_pids(out("ps", "-axo", "pgid=,pid="), pgid)))


def process_bytes(pid, rss):
    return footprint(pid) or rss  # 남의 프로세스는 footprint 를 못 읽음


def wrap(cmd, mem, cpu=None):
    return list(cmd)  # cgroup 이 없어 상한은 group_bytes 를 재서 지킴, CPU 상한은 없음


def clean_tmp():
    return None  # /tmp 가 디스크라 메모리가 모자랄 때 지울 까닭이 없음


def peak(cmd, interval=0.5):
    """명령(프로세스 묶음)을 돌리고 footprint 합 최고치를 stderr 에 찍음."""
    # shortcut: interval 사이의 순간값은 놓침, 상한을 엄격히 지켜야 하면 간격을 줄이거나 프로세스별 lifetime_max 로 교체
    proc = subprocess.Popen(cmd, start_new_session=True)
    top = 0
    try:
        while proc.poll() is None:
            top = max(top, group_bytes(proc.pid))
            time.sleep(interval)
    finally:
        if proc.poll() is None:
            proc.terminate()
    print(f"\n최고 footprint 합 {top / GIB:.2f} GiB · exit {proc.returncode}", file=sys.stderr)
    return proc.returncode


def report(samples=30, interval=2):
    """메모리를 여러 번 재서 최소·가운데·최대 표."""
    rows = []
    for i in range(samples):
        m = memory()
        rows.append((m["available"], parse_vm_stat(out("vm_stat"))[1], m["swap_used"]))
        if i < samples - 1:
            time.sleep(interval)
    print(f"{samples}회 × {interval}초\n\n| 값(GiB) | 최소 | 가운데 | 최대 |\n| --- | --- | --- | --- |")
    for name, v in zip(("남은 메모리", "압축기 점유", "스왑 사용"), zip(*rows)):
        print(f"| {name} | {min(v) / GIB:.2f} | {statistics.median(v) / GIB:.2f} | {max(v) / GIB:.2f} |")


def tab_command(title, line, places):
    """새 터미널 창에서 line 을 돌리는 명령. 글은 인자로 넘겨 AppleScript 에 섞지 않음."""
    # shortcut: Terminal 은 탭 대신 새 창 — 탭은 손쉬운 사용 권한이 필요
    if places.get("terminal") == "iterm":
        body = ('tell application "iTerm"\n'
                "  set w to (create window with default profile)\n"
                "  tell current session of w\n"
                "    set name to item 2 of argv\n"
                "    write text (item 1 of argv)\n"
                "  end tell\n"
                "end tell")
    else:
        body = ('tell application "Terminal"\n'
                "  activate\n"
                "  set t to do script (item 1 of argv)\n"
                "  set custom title of t to (item 2 of argv)\n"
                "end tell")
    return ["osascript", "-e", f"on run argv\n{body}\nend run", line, title]


def install_daily(label, args, hour=7, minute=30, directory=None, run=subprocess.run):
    """launchd 에 매일 도는 일을 걸고 plist 자리를 돌려줌. args[0] 은 절대 경로."""
    directory = Path(directory or Path.home() / "Library" / "LaunchAgents")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{label}.plist"
    path.write_bytes(plistlib.dumps({
        "Label": label, "ProgramArguments": list(args),
        "StartCalendarInterval": {"Hour": hour, "Minute": minute}}))
    domain = f"gui/{os.getuid()}"
    run(["launchctl", "bootout", f"{domain}/{label}"], capture_output=True)  # 처음이면 실패해도 됨
    run(["launchctl", "bootstrap", domain, str(path)], check=True)
    return path


def keep_awake(pid):
    """pid 가 도는 동안 잠들지 않게 하는 곁 프로세스 명령."""
    return ["caffeinate", "-i", "-w", str(pid)]
