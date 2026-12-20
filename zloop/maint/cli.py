"""`zloop daily|tidy|tree-sync|cleanup|timer`."""
import sys

from . import cleanup, daily, tidy, timer, tree_sync


def _exit(code):
    if code:
        sys.exit(code)


def add(sub):
    for name, text, func in [("daily", "하루 점검(지시·트리·문서·codex)", lambda a: _exit(daily.run(dry=a.dry))),
                             ("tidy", "자리 지도대로 오래된 문서 옮김", lambda a: tidy.run(dry=a.dry)),
                             ("tree-sync", "상시 작업 트리 맞춤", lambda a: tree_sync.run(dry=a.dry))]:
        p = sub.add_parser(name, help=text)
        p.add_argument("--dry", action="store_true", help="바꾸지 않고 보기만")
        p.set_defaults(func=func)
    c = sub.add_parser("cleanup", help="덧 worktree·스크래치 목록과 지우기")
    c.add_argument("--rm", metavar="경로")
    c.add_argument("--stale", action="store_true", help="7일 안 손댄 스크래치")
    c.add_argument("--yes", action="store_true")
    c.set_defaults(func=lambda a: _exit(cleanup.run(a.rm, a.stale, a.yes)))
    t = sub.add_parser("timer", help="하루 점검 타이머(--install 없으면 내용만 보임)")
    t.add_argument("--install", action="store_true")
    t.set_defaults(func=lambda a: timer.run(a.install))
