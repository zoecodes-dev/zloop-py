"""`zloop <명령>` 진입점."""
import argparse
import subprocess
import sys
from pathlib import Path

from . import pc
from .channel import cli as channel_cli
from .docs import cli as docs_cli
from .core import config, migrate
from .hooks import cli as hooks_cli
from .ledger import cli as ledger_cli
from .maint import cli as maint_cli
from .orders import cli as orders_cli
from .pc import check, heavy, mem_guard, sync_copies
from .review import cli as review_cli
from .review import codex_watcher
from .session import cli as session_cli
from .suite import merge as suite_merge
from .suite import runner as suite_runner


def run_migrate(args):
    try:
        written, dropped = migrate.migrate(args.source, args.force)
    except (OSError, ValueError) as e:
        sys.exit(f"zloop migrate: {e}")
    for path in written:
        print(path)
    for name in dropped:
        print(f"null 이라 뺌 — {name}", file=sys.stderr)


def run_check(args):
    print(check.table(check.rows(pc.host(), config.places(), Path.home())))


def run_sync(args):
    pairs = config.places().get("sync_pairs", [])
    if args.check:
        wrong = sync_copies.check(pairs)
        print("\n".join([f"사본 어긋남 {len(wrong)}", *map(sync_copies.line, wrong)]))
        sys.exit(1 if wrong else 0)
    try:
        done, refused = sync_copies.sync(pairs, args.overwrite_unknown)
    except (OSError, ValueError) as e:
        sys.exit(f"zloop pc sync: {e}")
    print("\n".join([f"맞춤 {len(done)} · 거부·보고 {len(refused)}",
                     *(f"- 맞춤: {x['dst']}" for x in done), *map(sync_copies.line, refused)]))
    sys.exit(1 if any(x["status"] != "extra" for x in refused) else 0)


def run_measure(args):
    host = pc.host()
    if not hasattr(host, "peak"):
        sys.exit("zloop pc measure 는 macOS 만")
    cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if cmd:
        sys.exit(host.peak(cmd))
    host.report()


def run_heavy(args):
    if args.runs:
        print(heavy.runs_table(args.runs))
        return
    cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if not cmd:
        sys.exit("사용: zloop pc heavy [--mem 3G] [--name 이름] [--slots k] [--short] -- <명령>")
    try:
        sys.exit(heavy.run(cmd, args.name, args.mem, args.slots, args.short))
    except ValueError as e:
        sys.exit(f"zloop pc heavy: {e}")


def run_mem_guard(args):
    mem_guard.main(args.loop)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="zloop")
    sub = ap.add_subparsers(dest="command", required=True)
    m = sub.add_parser("migrate", help="Node 판 places.json·roles.json 을 toml 로")
    m.add_argument("--from", dest="source", default=Path.home() / ".claude" / "zloop", type=Path,
                   help="두 json 이 든 폴더(기본 ~/.claude/zloop)")
    m.add_argument("--force", action="store_true", help="있는 toml 을 덮어씀")
    m.set_defaults(func=run_migrate)
    pcs = sub.add_parser("pc", help="PC 환경").add_subparsers(dest="action", required=True)
    pcs.add_parser("check", help="메모리·디스크·홈 폴더 수·문서 폴더 표").set_defaults(func=run_check)
    y = pcs.add_parser("sync", help="정본 → 사본 맞추기")
    y.add_argument("--check", action="store_true", help="어긋남만 보고")
    y.add_argument("--overwrite-unknown", action="store_true", help="기록 없는 사본도 덮음")
    y.set_defaults(func=run_sync)
    e = pcs.add_parser("measure", help="macOS 실측(-- <명령> 이면 그 명령의 메모리 최고치)")
    e.add_argument("cmd", nargs=argparse.REMAINDER)
    e.set_defaults(func=run_measure)
    h = pcs.add_parser("heavy", help="무거운 작업 자리를 받아 메모리 상한 안에서 명령 실행")
    h.add_argument("--mem", help="작업 메모리 상한(예 3G)")
    h.add_argument("--name", help="대기·기록에 보일 이름")
    h.add_argument("--slots", type=int, default=1, help="이 작업이 쓸 자리 수")
    h.add_argument("--short", action="store_true", help="10분 안 일 — 마지막 자리, 10분에 끊음")
    h.add_argument("--runs", nargs="?", type=int, const=20, help="지난 실행 N 줄")
    h.add_argument("cmd", nargs=argparse.REMAINDER)
    h.set_defaults(func=run_heavy)
    g = pcs.add_parser("mem-guard", help="메모리 바닥 감시")
    g.add_argument("--loop", action="store_true", help="계속 돎")
    g.set_defaults(func=run_mem_guard)
    session_cli.register(sub)
    channel_cli.register(sub)
    ledger_cli.register(sub)
    orders_cli.register(sub)
    hooks_cli.register(sub)
    review_cli.add(sub)
    docs_cli.add(sub)
    maint_cli.add(sub)
    sub.add_parser("suite", help="시험 묶음", add_help=False)
    sub.add_parser("suite-merge", help="머지 전 묶음 시험", add_help=False)
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:2] == ["review", "watch"]:
        args = argparse.Namespace(func=lambda _: sys.exit(codex_watcher.main(argv[2:])))
    elif argv[:1] in (["suite"], ["suite-merge"]):
        tool = suite_runner if argv[0] == "suite" else suite_merge
        args = argparse.Namespace(func=lambda _: sys.exit(tool.main(argv[1:])))
    else:
        args = ap.parse_args(argv)
    try:
        args.func(args)
    except (ValueError, TimeoutError, subprocess.CalledProcessError) as e:
        sys.exit(f"zloop: {e}")


if __name__ == "__main__":
    main()
