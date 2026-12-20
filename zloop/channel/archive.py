"""14일 지난 채널 파일을 세션/지난/<월>/ 로 옮김. 지우지도 덮지도 않음."""
import re
import time

from ..core import worklog
from . import send

DAYS = 14


def archive(days=DAYS, dry=False):
    """(옮긴 이름, 같은 이름이 있어 안 옮긴 이름)."""
    base = send.root() / send.FOLDER
    cutoff = time.time() - days * 86400
    moved, clashed = [], []
    for path in sorted(base.glob("*.md")):
        if path.stat().st_mtime >= cutoff:
            continue
        dated = re.search(r"_(\d{6})\d\d_", path.name)
        month = dated.group(1) if dated else time.strftime("%Y%m", time.localtime(path.stat().st_mtime))
        target = base / "지난" / month / path.name
        if target.exists():
            clashed.append(path.name)
            continue
        moved.append(path.name)
        if not dry:
            target.parent.mkdir(parents=True, exist_ok=True)
            path.rename(target)
    if moved and not dry:
        with open(base / "지난" / "옮긴_목록.md", "a", encoding="utf-8") as f:
            f.write(f"\n## {worklog.kst_date()}\n" + "".join(f"- {name}\n" for name in moved))
    return moved, clashed
