"""`zloop channel <명령>`."""
import re
import sys

from . import archive, send, watch, win


def run_new(args):
    path = send.create(args.sender, args.to, " ".join(args.topic), args.dir)
    print(path)  # stdout 은 경로 한 줄
    print(f"(상대가 메시지 없이 파일만 쓸 때만) zloop channel watch {args.sender} --until "
          f"--after {send.num_of(path.name)}", file=sys.stderr)


def run_ask_win(args):
    print(win.question(args.sender, " ".join(args.topic)))


def run_watch(args):
    try:
        watch.watch(args.me, args.sender, args.every, args.until, args.once, args.after)
    except KeyboardInterrupt:
        sys.exit(130)


def run_archive(args):
    moved, clashed = archive.archive(dry=args.dry)
    print(f"{'옮길' if args.dry else '옮긴'} 파일 {len(moved)} · 같은 이름이 있어 둔 것 {len(clashed)}")
    for name in moved:
        print(f"- {name}")


def register(sub):
    actions = sub.add_parser("channel", help="세션 채널").add_subparsers(dest="action", required=True)
    n = actions.add_parser("new", help="번호를 잡고 쓸 경로를 냄")
    n.add_argument("sender")
    n.add_argument("to", help="받는이(여럿은 · 로 이음)")
    n.add_argument("topic", nargs="+")
    n.add_argument("--dir", default=send.FOLDER)
    n.set_defaults(func=run_new)
    q = actions.add_parser("ask-win", help="Windows 세션에 물을 파일 경로")
    q.add_argument("sender")
    q.add_argument("topic", nargs="+")
    q.set_defaults(func=run_ask_win)
    w = actions.add_parser("watch", help="나에게 온 새 파일 알림")
    w.add_argument("me")
    w.add_argument("--from", dest="sender")
    w.add_argument("--every", type=float, default=5.0, help="초")
    w.add_argument("--after", type=int, help="이 번호부터 — 걸기 전에 온 답도 잡음")
    mode = w.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--until", action="store_true", help="새 파일이 오면 알리고 끝(배경 실행용)")
    w.set_defaults(func=run_watch)
    a = actions.add_parser("archive", help="14일 지난 파일을 지난/<월>/ 로")
    a.add_argument("--dry", action="store_true")
    a.set_defaults(func=run_archive)
