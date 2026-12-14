"""`zloop <명령>` 진입점."""
import argparse
import sys
from pathlib import Path

from .core import migrate


def main(argv=None):
    ap = argparse.ArgumentParser(prog="zloop")
    sub = ap.add_subparsers(dest="command", required=True)
    m = sub.add_parser("migrate", help="Node 판 places.json·roles.json 을 toml 로")
    m.add_argument("--from", dest="source", default=Path.home() / ".claude" / "zloop", type=Path,
                   help="두 json 이 든 폴더(기본 ~/.claude/zloop)")
    m.add_argument("--force", action="store_true", help="있는 toml 을 덮어씀")
    args = ap.parse_args(argv)
    try:
        written, dropped = migrate.migrate(args.source, args.force)
    except (OSError, ValueError) as e:
        sys.exit(f"zloop migrate: {e}")
    for path in written:
        print(path)
    for name in dropped:
        print(f"null 이라 뺌 — {name}", file=sys.stderr)


if __name__ == "__main__":
    main()
