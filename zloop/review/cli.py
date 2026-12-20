"""`zloop review watch|wait|queue|running|clean`."""
import sys
from pathlib import Path

from . import clean, queue, wait
from . import codex_watcher as cw

RECEIVE = "받으면: 「푸시 차단」 줄마다 실물·이번 변경·기대값을 확인한 뒤 고침"


def add(sub):
    p = sub.add_parser("review", help="codex 외부 검토(감시는 zloop review watch --help)")
    what = p.add_subparsers(dest="what", required=True)
    w = what.add_parser("wait", help="질의 하나의 회신을 기다림")
    w.add_argument("query")
    w.add_argument("--timeout", type=int, default=3900)
    q = what.add_parser("queue", help="회신 없는 질의")
    q.add_argument("--since", help="YYYYMMDD")
    what.add_parser("running", help="지금 도는 질의")
    c = what.add_parser("clean", help="옛 codex 판·실행 기록(--yes 없으면 목록만)")
    c.add_argument("--yes", action="store_true")
    c.add_argument("--days", type=int, default=14)
    what.add_parser("watch", help="감시기", add_help=False)
    p.set_defaults(func=run)


def run(args):
    if args.what == "wait":
        code, text = wait.wait(args.query, timeout=args.timeout)
        print(text)
        if code == 0:
            print(RECEIVE, file=sys.stderr)
        sys.exit(code)
    channel = cw.channel_dir()
    if args.what == "queue":
        found = queue.pending(channel, args.since)
        print("\n".join(f"- {p}" for p in found) if found else "대기 질의 없음")
    elif args.what == "running":
        found = queue.running(channel)
        for e in found:
            print(f"{e['timestamp']} · 시도 {e['attempt']} · {e['query_path']}")
        print(f"도는 질의 {len(found)}")
    else:
        clean.run(Path.home(), channel / ".codex-query-watcher" / "runs", apply=args.yes, days=args.days)
