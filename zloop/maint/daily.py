"""매일 07:30 한 번: 지시 점검 → 트리 맞춤 → 문서 정리 → codex 정리. 하나가 실패해도 다음 것을 돌림."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..core import worklog
from ..review import clean, codex_watcher
from . import order_audit, tidy, tree_sync


def _audit(dry):
    if dry:
        print(f"지난 하루 발화 {len(order_audit.utterances(datetime.now(timezone.utc) - timedelta(hours=24)))} — dry 는 모델을 안 부름")
        return
    got = order_audit.run()
    print(f"발화 {got['utter']} · 장부에 없는 지시 후보 {len(got['added'])} · 다시 봄 {len(got['checked'])} → {got['page']}")
    if got["errors"]:
        raise ValueError("; ".join(got["errors"]))


def _codex(dry):
    try:
        runs = codex_watcher.channel_dir() / ".codex-query-watcher" / "runs"
    except ValueError:
        runs = None
    clean.run(Path.home(), runs, apply=not dry)


STEPS = [("지시 점검", _audit), ("트리 맞춤", lambda dry: tree_sync.run(dry=dry)), ("문서 정리", lambda dry: tidy.run(dry=dry)),
         ("codex 정리", _codex)]


def run(steps=None, dry=False):
    failed = 0
    for name, step in steps or STEPS:
        print(f"== {name} · {worklog.kst_now()}")
        try:
            step(dry)
        except Exception as e:  # 한 일의 실패가 나머지를 막지 않음
            failed = 1
            print(f"실패: {type(e).__name__}: {e}")
    return failed
