"""Windows·WSL 층: /proc 읽기, /tmp(tmpfs)·inotify 경보, Windows Terminal 띄우기."""
import os
import re
import shutil
from pathlib import Path

GIB = 1024 ** 3
DISK_FLOOR_GB = 50  # 재생 산출이 20분에 18G 였음
TMP_FLOOR_GB = 3    # 공유 tmpfs 가 차면 모든 세션이 같이 죽음
DOCS_DEFAULT = ""
SKIP_DIRS = ()
PROC = Path("/proc")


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


def keep_awake(cmd):
    return list(cmd)  # 잠자기는 Windows 전원 설정이 맡음
