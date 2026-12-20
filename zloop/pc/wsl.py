"""Windows·WSL 층: /proc 읽기, /tmp(tmpfs)·inotify 경보, Windows Terminal 띄우기."""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

GIB = 1024 ** 3
DISK_FLOOR_GB = 50  # 재생 산출이 20분에 18G 였음
TMP_FLOOR_GB = 3    # 공유 tmpfs 가 차면 모든 세션이 같이 죽음
DOCS_DEFAULT = ""
SKIP_DIRS = ()
PROC = Path("/proc")
# 36GB PC 에서 실제로 돌린 값
SLOTS, HEAVY_MEM, MEM_LOW, MEM_FLOOR = 4, "3G", "4G", "2G"
SLICE = "zloop-heavy.slice"
# /tmp 청소에서 남기는 이름 · mkdtemp 꼬리(영숫자 6)만 지움 — 손으로 만든 폴더 보호
KEEP_TMP = re.compile(r"(claude-|codex-run-|node-compile-cache|pyright-|playwright|systemd-|snap|vscode|tmux-|ssh-|\.)")
TEMP_NAME = re.compile(r"[-_.][A-Za-z0-9]{6}$")


def _text(path):
    try:
        return path.read_text()
    except OSError:
        return ""


def memory(proc=PROC):
    kib = {k: int(v) * 1024 for k, v in re.findall(r"^(\w+):\s+(\d+)", _text(proc / "meminfo"), re.M)}
    psi = re.search(r"some avg10=([\d.]+)", _text(proc / "pressure" / "memory"))
    some = float(psi.group(1)) if psi else 0.0
    return {
        "total": kib.get("MemTotal", 0),
        "available": kib.get("MemAvailable", 0),
        "swap_used": kib.get("SwapTotal", 0) - kib.get("SwapFree", 0),
        "pressure": f"PSI some {some:.2f}%" if psi else "못 읽음",
        "pressed": some >= 10,  # 추측 — 10초 중 1초 넘게 메모리를 기다림
    }


def watches(proc=PROC):
    """지금 쓰는 inotify watch 합과 프로세스별 수(많은 순). 디스크는 안 훑음."""
    by = []
    for pid in (p for p in os.listdir(proc) if p.isdigit()):
        count = 0
        try:
            fds = os.listdir(proc / pid / "fd")
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(proc / pid / "fd" / fd) != "anon_inode:inotify":
                    continue
            except OSError:
                continue
            count += len(re.findall(r"^inotify wd:", _text(proc / pid / "fdinfo" / fd), re.M))
        if count:
            by.append((f"{_text(proc / pid / 'comm').strip() or '?'}({pid})", count))
    by.sort(key=lambda item: -item[1])
    return sum(n for _, n in by), by


def extra_rows(proc=PROC, tmp="/tmp"):
    free = shutil.disk_usage(tmp).free / GIB
    rows = [("/tmp 여유", f"{free:.1f} GiB", f"{TMP_FLOOR_GB}G 밑" if free < TMP_FLOOR_GB else "")]
    limit = _text(proc / "sys/fs/inotify/max_user_watches").strip()
    if not limit:
        return [*rows, ("inotify watch", "못 읽음", "")]
    used, by = watches(proc)
    # 홈 폴더가 많으면 VS Code 감시가 한도를 넘어 창이 죽음
    warn = "한도 절반 넘음: " + ", ".join(f"{k} {n}" for k, n in by[:3]) if used > int(limit) / 2 else ""
    return [*rows, ("inotify watch", f"{used} / {limit}", warn)]


def tab_command(title, line, places, distro=None):
    """Windows Terminal 새 탭. wt.exe 는 ; 를 명령 나눔으로 읽고, 로그인 셸이라야 nvm 의 claude 가 잡힘."""
    wt = places.get("wt_exe")
    if not wt:
        raise ValueError("places.toml 에 wt_exe(윈도우 wt.exe 경로)가 필요")
    distro = distro or os.environ.get("WSL_DISTRO_NAME")
    return [wt, "-w", "0", "new-tab", "--title", title, "wsl.exe",
            *(["-d", distro] if distro else []), "--", "bash", "-lic", line.replace(";", "\\;")]


def keep_awake(pid):
    return []  # 잠자기는 Windows 전원 설정이 맡음


def _systemd(*args):
    try:
        return subprocess.run(args, capture_output=True).returncode == 0
    except OSError:
        return False


def wrap(cmd, mem, cpu=None):
    """작업 하나를 systemd scope 에 넣어 메모리 상한을 커널이 지키게 함."""
    if not _systemd("systemd-run", "--user", "--scope", "--quiet", "true"):
        print("zloop heavy: systemd-run 을 못 써서 메모리 상한 없이 돌림", file=sys.stderr)
        return list(cmd)
    # 자리는 맨 위 명령만 셈 — 자식까지의 CPU 합은 slice 하나에서 막음
    sliced = cpu and _systemd("systemctl", "--user", "set-property", "--runtime", SLICE, f"CPUQuota={cpu * 100}%")
    return ["systemd-run", "--user", "--scope", "--quiet", *([f"--slice={SLICE}"] if sliced else []),
            "-p", f"MemoryMax={mem}", "-p", "MemorySwapMax=0", "--", *cmd]


def group_bytes(pgid):
    return None  # 상한은 커널이 지킴


def process_bytes(pid, rss):
    return rss


def _in_use(root, proc):
    """도는 프로세스가 cwd·연 파일·인자로 잡은 root 바로 밑 이름들. 목록을 못 읽으면 None."""
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return None
    seen = []
    for pid in pids:
        base = proc / pid
        links = [base / "cwd"]
        try:
            links += list((base / "fd").iterdir())
        except OSError:
            pass
        for link in links:
            try:
                seen.append(os.readlink(link))
            except OSError:
                pass
        seen += _text(base / "cmdline").split("\0")
    prefix = str(root) + os.sep
    return {s[len(prefix):].split(os.sep)[0] for s in seen if s.startswith(prefix)} if pids else None


def _quiet_since(folder, cutoff):
    """안의 모든 것이 cutoff 보다 오래됐을 때만 True. 못 읽는 것이 있으면 False."""
    def fail(error):
        raise error
    try:
        for current, dirs, files in os.walk(folder, onerror=fail):
            if any(os.lstat(os.path.join(current, n)).st_mtime > cutoff for n in [".", *dirs, *files]):
                return False
    except OSError:
        return False
    return True


def clean_tmp(root="/tmp", proc=PROC, minutes=30):
    """/tmp(메모리)에 남은 시험 임시 폴더를 지움: 내 것·아무도 안 씀·30분 넘게 그대로인 것만."""
    root = Path(root)
    used = _in_use(root, proc)
    if used is None:
        return None
    cutoff, removed = time.time() - minutes * 60, 0
    with os.scandir(root) as entries:
        for entry in entries:
            name = entry.name
            if (not entry.is_dir(follow_symlinks=False) or KEEP_TMP.match(name) or not TEMP_NAME.search(name)
                    or name in used or entry.stat(follow_symlinks=False).st_uid != os.getuid()
                    or not _quiet_since(entry.path, cutoff)):
                continue
            shutil.rmtree(entry.path, ignore_errors=True)
            removed += 1
    return f"임시 폴더 {removed}개 지움" if removed else None
