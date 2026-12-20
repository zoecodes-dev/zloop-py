"""`zloop docs new|check|impact|handoff|handoff-check|rounds`."""
import sys
from pathlib import Path

from ..core import config
from . import design_check, design_new, handoff_doc, impact_table, reader_rounds


def add(sub):
    p = sub.add_parser("docs", help="설계 문서·전달 문서")
    what = p.add_subparsers(dest="what", required=True)
    n = what.add_parser("new", help="설계 문서 틀")
    n.add_argument("role")
    n.add_argument("name", nargs="+")
    c = what.add_parser("check", help="설계 문서 검사")
    c.add_argument("file")
    c.add_argument("--repo", help="주면 영향 범위를 다시 뽑아 맞댐")
    c.add_argument("--ref", default="HEAD")
    i = what.add_parser("impact", help="영향 범위 표")
    i.add_argument("ids", nargs="+", help="식별자 또는 /정규식/")
    i.add_argument("--repo", default=".")
    i.add_argument("--ref", default="HEAD")
    h = what.add_parser("handoff", help="팀원 전달 문서 초안")
    h.add_argument("--repo", default=".")
    h.add_argument("--range", required=True, dest="commits")
    h.add_argument("--title", required=True)
    h.add_argument("--kind", required=True, choices=handoff_doc.KINDS)
    h.add_argument("--to", default="팀원")
    h.add_argument("--dir", help="기본 = places main/팀원 전달")
    k = what.add_parser("handoff-check", help="전달 문서 문체·번호 없는 넘김")
    k.add_argument("files", nargs="+")
    r = what.add_parser("rounds", help="독자 검토 회차")
    r.add_argument("action", choices=["add", "note"])
    r.add_argument("doc")
    r.add_argument("answer", nargs="?")
    p.set_defaults(func=run)


def _exit(code):
    if code:
        sys.exit(code)


def run(args):
    if args.what == "new":
        print(design_new.create(args.role, " ".join(args.name)))
    elif args.what == "check":
        _exit(design_check.run(args.file, args.repo, args.ref))
    elif args.what == "impact":
        rows = impact_table.scan(args.repo, args.ids, args.ref)
        print("\n".join(impact_table.render(rows, args.ids, args.ref)))
    elif args.what == "handoff":
        main = config.places().get("main")
        folder = args.dir or (main and Path(main).expanduser() / "팀원 전달")
        if not folder:
            raise ValueError("--dir 또는 places.toml 의 main 이 필요")
        print(handoff_doc.create(args.repo, args.commits, args.title, args.kind, folder, args.to))
    elif args.what == "handoff-check":
        count = 0
        for name in args.files:
            text = Path(name).read_text(encoding="utf-8").split("\n## 근거")[0]
            found = handoff_doc.check(text) + [f"번호 없는 넘김: {x}" for x in handoff_doc.loose(text)]
            count += len(found)
            for line in found:
                print(f"{name}: {line}")
        print(f"검사 {count} 건")
        _exit(1 if count else 0)
    elif args.action == "add":
        if not args.answer:
            raise ValueError("사용: zloop docs rounds add <본문.md> <답.txt>")
        got = reader_rounds.add(args.doc, Path(args.answer).read_text(encoding="utf-8"))
        print(got["line"])
        _exit(got["code"])
    else:
        print(reader_rounds.note(args.doc))
