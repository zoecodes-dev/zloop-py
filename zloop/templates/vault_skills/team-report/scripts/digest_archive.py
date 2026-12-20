"""대화 다이제스트 보관소 — 두 gather 스크립트가 같이 쓴다.

원본 세션 전사는 30일 뒤 지워진다. 그래서 다이제스트를 여기 남긴다.

지난 날짜는 **다시 캐지 않고 보관본을 읽는다.** 빠르기도 하지만 그게 더 안전하다 —
전사가 지워진 뒤 다시 캐면 더 적게 나오고, 그걸 덮어쓰면 온전한 기록이 반토막 난다.
오늘 날짜만 매번 새로 캔다(하루가 아직 안 끝났으니).
"""
from datetime import date as _date, datetime
from pathlib import Path
import shutil

ARCHIVE = Path.home() / "docs" / "Day 작업 기록" / "전사"


def path_for(day, kind):
    """kind: 'parser' | 'bench'"""
    return ARCHIVE / f"{day}-{kind}.md"


def is_past(day):
    return datetime.strptime(day, "%Y-%m-%d").date() < _date.today()


def reuse(day, kind, dest, refresh=False):
    """보관본이 쓸 만하면 dest 로 복사하고 True. 아니면 False(=새로 캐야 함)."""
    src = path_for(day, kind)
    if refresh or not src.exists() or not src.stat().st_size:
        return False
    if not is_past(day):
        return False          # 오늘은 아직 안 끝났다
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return True


def keep(day, kind, digest, refresh=False):
    """새로 캔 다이제스트를 보관. (보관한 경로 또는 None, 사유) 를 준다.

    ★지난 날짜의 보관본은 새로 캔 것이 더 작으면 지키고 덮지 않는다 — 전사가 지워져
    덜 캐진 경우다. `--refresh` 로도 뚫리지 않는다. 정말 갈아치우려면 보관본 파일을
    직접 지우고 다시 돌린다. 한 번 잃으면 되찾을 수 없는 쪽이라 이렇게 막는다.
    """
    if not digest.exists() or not digest.stat().st_size:
        return None, "대화 없음"
    dst = path_for(day, kind)
    if dst.exists() and is_past(day):
        new, old = digest.stat().st_size, dst.stat().st_size
        if new < old:
            return None, (f"보관본 지킴 — 새로 캔 것이 더 작다 "
                          f"({new:,} < {old:,} bytes). 원본 전사가 지워진 것으로 보인다. "
                          f"정말 갈아치우려면 {dst.name} 을 지우고 다시 돌린다")
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    shutil.copy2(digest, dst)
    return dst, "보관"
