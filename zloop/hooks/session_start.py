"""SessionStart: 지시 목록·압축 직후 할 일·역할 규칙·감시 명령·역할 유의사항·어긋남·기억·디스크."""
import shutil
from pathlib import Path

from ..core import config, paths, worklog
from ..ledger import memory_mark
from ..orders import orders
from ..pc import sync_copies
from . import common

CAP = 9000
MEMORY_BYTES, MEMORY_LINES = 25000, 200
TEMPLATES = Path(__file__).parent.parent / "templates"
COMPACT_NOTE = "\n".join([
    "## 압축 직후 — 남길 것 먼저",
    "- 요약 속 오너 결정·교정이 기억·결정 장부·교정 기록에 안 남았으면 지금 남김",
    "- 바뀐 결정이 있으면 옛 기억에 표지: `zloop ledger mark supersede <옛> <새>` · 부딪히면 `mark contest <가> <나> --why <까닭>`",
    "- 장부 결정이 뒤집혔으면: `zloop ledger supersede <옛 번호> <새 번호>`",
    "- 옛 결정·장부 행·지시를 말하기 전에 찾음: `zloop ledger recall <낱말…>`(⤳ = 뒤집힌 행)",
    "- 요약 속 배경 작업 번호·채널 번호는 그대로 이어 씀"])


def order_brief(role, max_rows=10):
    """내 몫 지시. lead 는 전체."""
    found, _ = orders.mine(None if role == "lead" else role)
    others = sum(o["open"] for o in orders.state()) - len(found)
    rest = f"\n- 다른 역할·배정 전 {others} — `zloop order list`" if others else ""
    if not found:
        return f"## 열린 오너 지시 — 내 몫 0{rest}" if others else ""
    more = f"\n- … 그 밖 {len(found) - max_rows} — `zloop order list`" if len(found) > max_rows else ""
    return f"## 열린 오너 지시 {len(found)}(끝 조건이 확인돼야 닫힘)\n" + "\n".join(orders.line(o) for _, o in found[:max_rows]) + more + rest


def memory_brief():
    index = memory_mark.folder() / "MEMORY.md" if common.has_memory() else None
    if not index or not index.is_file():
        return ""
    text = index.read_text(encoding="utf-8", errors="replace")
    size, lines = len(text.encode()), text.count("\n")
    out = []
    if size >= MEMORY_BYTES * 0.85 or lines >= MEMORY_LINES * 0.85:
        out.append(f"⚠ 기억 색인이 상한 가까움 — {size}/{MEMORY_BYTES}B · {lines}/{MEMORY_LINES}줄")
    if pending := len(memory_mark.check()["pending"]):
        out.append(f"기억 표지 판정 대기 {pending} — `zloop ledger mark check`")
    return "\n".join(out)


def _read(path):
    try:
        return Path(path).expanduser().read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError, TypeError):
        return ""


def _watch(role):
    try:
        import tomllib
        table = tomllib.loads(paths.roles_file().read_text(encoding="utf-8")).get("watch", {})
    except (OSError, ValueError):
        return ""
    channels = common.places_path("channels") or "<채널>"
    rows = [f"- {s.replace('<channels>', channels)}" for s in [*table.get("_all", []), *table.get(role, [])]]
    return "## 이 역할의 감시 명령(세션 시작·compact 뒤 자동)\n" + "\n".join(rows) if rows else ""


def _disk():
    free = shutil.disk_usage("/tmp").free // 2 ** 30
    return f"⚠ /tmp 여유 {free}G — 3G 밑. 큰 사본·TMPDIR 은 다른 자리에" if free < 3 else ""


def check(payload, role):
    rules_file = common.places_path("rules_role") or str(TEMPLATES / "rules_role.md")
    notes_name = config.roles().get(role, {}).get("notes") or role
    notes_file = paths.roles_file().parent / "roles" / f"{notes_name}.md"
    notes = _read(notes_file)
    wrong = common.part("session_start.sync", lambda: len(sync_copies.check(config.places().get("sync_pairs", []))))
    parts = [common.part("session_start.order", lambda: order_brief(role)),
             COMPACT_NOTE if payload.get("source") == "compact" else "",
             _read(config.places().get("work_order")),
             _read(rules_file),
             common.part("session_start.watch", lambda: _watch(role)),
             f"## 이 역할의 유의사항(roles/{notes_name}.md)\n{notes}" if notes else "",
             f"사본 어긋남 {wrong} — `zloop pc sync --check`" if wrong else "",
             common.part("session_start.memory", memory_brief),
             common.part("session_start.disk", _disk)]
    text = "\n\n".join(x for x in parts if x)
    if len(text) > CAP:
        tail = f"\n\n⚠ 뒤 {len(text) - CAP} 자 잘림 — 나머지는 {' · '.join([rules_file, *([str(notes_file)] if notes else [])])} 에서 읽음"
        text = text[:CAP - len(tail)] + tail
    return {"context": text}
