"""`zloop pc check` — 메모리·압박·스왑·디스크·홈 폴더 수·문서 폴더를 한 표로."""
import os
import shutil
from pathlib import Path

GIB = 1024 ** 3


def count_dirs(root, skip=()):
    """root 를 포함한 폴더 수. 링크는 안 따라가고 다른 파일시스템은 안 들어감."""
    device = os.stat(root).st_dev
    skipped = {os.path.join(root, name) for name in skip}

    def inside(path):
        try:
            return path not in skipped and os.lstat(path).st_dev == device
        except OSError:
            return False

    total = 0
    for current, dirs, _ in os.walk(root):
        dirs[:] = [d for d in dirs if inside(os.path.join(current, d))]
        total += 1
    return total


def rows(host, places, home):
    memory = host.memory()
    free = shutil.disk_usage(home).free / GIB
    floor = places.get("disk_floor_gb", host.DISK_FLOOR_GB)
    docs = places.get("vault") or host.DOCS_DEFAULT
    exists = bool(docs) and Path(docs).expanduser().is_dir()
    return [
        ("남은 메모리", f"{memory['available'] / GIB:.1f} / {memory['total'] / GIB:.1f} GiB", ""),
        ("메모리 압박", memory["pressure"], "압박" if memory["pressed"] else ""),
        ("스왑 사용", f"{memory['swap_used'] / GIB:.1f} GiB", ""),
        ("디스크 여유", f"{free:.1f} GiB", f"{floor:g}G 밑" if free < floor else ""),
        *host.extra_rows(),
        ("홈 폴더 수", str(count_dirs(str(home), host.SKIP_DIRS)), ""),
        ("문서 폴더", docs or "설정 없음", "" if exists else "없음"),
    ]


def table(items):
    return "\n".join(["| 항목 | 값 | 경보 |", "| --- | --- | --- |",
                      *(f"| {name} | {value} | {warn} |" for name, value, warn in items)])
