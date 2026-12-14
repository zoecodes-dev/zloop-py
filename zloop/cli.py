"""`zloop <명령>` 진입점."""
import argparse
import sys
from pathlib import Path

from . import pc
from .core import config, migrate
from .pc import check, sync_copies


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
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
