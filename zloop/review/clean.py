"""codex 옛 판(지금 것과 바로 앞 것은 둠)과 오래된 질의 실행 기록."""
import re
import shutil
import subprocess
import time
from pathlib import Path


def _version(name):
    found = re.match(r"(\d+)\.(\d+)\.(\d+)", name)
    return tuple(map(int, found.groups())) if found else (0, 0, 0)


def plan(home, runs=None, days=14):
    out = []
    for kind in Path(home, ".codex/packages").glob("*"):
        current = (kind / "current").resolve()
        names = [p.name for p in (kind / "releases").glob("*")]
        if current.name not in names:
            continue
        below = sorted((n for n in names if _version(n) < _version(current.name)), key=_version)
        out += [("옛 판", kind / "releases" / n) for n in below[:-1]]
    if runs:
        limit = time.time() - days * 86400
        out += [("질의 기록", p) for p in Path(runs).glob("*") if p.is_dir() and p.stat().st_mtime < limit]
    return out


def _busy(path):
    return subprocess.run(["pgrep", "-f", f"^{re.escape(str(path))}"], capture_output=True).returncode == 0


def run(home, runs=None, apply=False, days=14):
    lines = []
    for kind, path in plan(home, runs, days):
        size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())
        done = "목록만"
        if kind == "옛 판" and _busy(path):
            done = "건너뜀(쓰는 중)"
        elif apply:
            shutil.rmtree(path, ignore_errors=True)
            done = "지움" if not path.exists() else "실패"
        lines.append(f"{kind} · {path.name} · {size / 1048576:.0f}M · {done}")
    print("\n".join(lines) or "지울 것 없음")
