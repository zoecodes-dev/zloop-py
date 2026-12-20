"""SessionStart: 헌장 본문. review 역할은 교정 검토 알림을 하루 한 번."""
import re
from datetime import datetime, timedelta
from pathlib import Path

from ..core import config, worklog
from ..ledger import corrections
from ..session import roles
from . import common

WARN, CUT = 7000, 9500


def text_of_charter():
    path = common.places_path("charter")
    if not path:
        return ""
    try:
        body = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return f"⚠ 헌장 파일 없음: {path} — 역할 규칙만 들어감"
    body = re.sub(r"\A---\n[\s\S]*?\n---\n", "", body.replace("\r\n", "\n")).strip()
    if not body:
        return f"⚠ 헌장 본문 비었음: {path}"
    if len(body) <= WARN:
        return body
    head = f"⚠ 헌장 본문 {len(body)}자 — 목표 {WARN} 넘음. 본문을 줄일 것.\n\n"
    return (head + body)[:CUT]


def _review_note():
    since = corrections.read_mark() or ""
    count = corrections.pending()
    if not count or str(since)[:10] == worklog.kst_date():
        return ""
    return f"⚠ 교정 검토 안 됨 — 새 재료 {count} · `zloop ledger corrections`"


def _weekly_note():
    folder = config.places().get("report_dirs", {}).get("owner_review")
    if not folder:
        return ""
    now = datetime.now(worklog.KST)
    monday = f"{now - timedelta(days=now.weekday()):%Y%m%d}"
    made = [p.name for p in Path(folder).expanduser().glob("*_반복요청_*")]
    return "" if any(n[:8] >= monday for n in made) else f"⚠ 이번 주({monday}~) 반복 요청 표 없음 — 스킬 repeat-requests"


def check(payload, role):
    conf = roles.role_conf(role)
    places = config.places()
    where = f"지금 경로 — 메인 {places['main']} · 옛 메인(읽기만) {', '.join(places.get('old_mains', []))}" if places.get("main") else ""
    parts = [_review_note() if conf.get("review") else "", _weekly_note() if conf.get("weekly") else "", where, text_of_charter()]
    text = "\n\n".join(x for x in parts if x)
    if not text:
        return None
    common.record("charter", payload, role, chars=len(text), source=payload.get("source"))
    return {"context": text}
