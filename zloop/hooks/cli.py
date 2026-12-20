"""`zloop hook` · `zloop plan` · `zloop push`."""
import os
import subprocess

from . import entry, pre_push, root_sweep


def register(sub):
    h = sub.add_parser("hook", help="Claude Code·git 훅 진입점")
    h.add_argument("event", choices=[*entry.EVENTS, "git-commit", "git-push", "health"])
    h.add_argument("args", nargs="*")
    h.set_defaults(func=lambda a: entry.main(a.event, a.args))
    p = sub.add_parser("plan", help="함수를 고치기 전 계획 한 줄")
    p.add_argument("key", help="'<파일#함수>'")
    p.add_argument("columns", nargs="*", help="증상 · 만든 곳 · 같은 뿌리 다른 자리 · 고칠 층")
    p.add_argument("--design", help="설계 문서 md")
    p.set_defaults(func=lambda a: print(root_sweep.plan(os.environ.get("CLAUDE_CODE_SESSION_ID"), a.key, a.columns, a.design)))
    push = sub.add_parser("push", help="push 계획 줄·위임").add_subparsers(dest="action", required=True)
    line = push.add_parser("plan", help="승인받을 때 보일 PUSH-PLAN 줄")
    line.add_argument("--remote", default="origin")
    line.set_defaults(func=lambda a: print(pre_push.plan_line(os.getcwd(), a.remote)))
    d = push.add_parser("delegate", help="계획 줄만으로 올리는 시간 창(사람 터미널에서)")
    d.add_argument("--until", help="HH:MM")
    d.add_argument("--daily", help="시작시-끝시, 예 1-7")
    d.add_argument("--off", action="store_true")
    d.set_defaults(func=run_delegate)


def run_delegate(args):
    if os.environ.get("CLAUDECODE"):
        raise ValueError("위임은 오너가 Claude 밖 터미널에서")
    print(pre_push.delegate(args.until, args.daily, args.off))
