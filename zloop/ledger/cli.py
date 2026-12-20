"""`zloop ledger <명령>`."""
import sys

from . import corrections, decisions, memory_index, memory_mark, rec, recall


def run_add(a):
    r = decisions.add(a.role, a.what, a.why, a.options, a.recommend, a.separate)
    print(f"장부 {r['n']} 번 → {r['file']}")
    if r["archive"]["done"]:
        print(f"  닫힌 지 {decisions.SAME_DAYS}일 지난 행 {r['archive']['moved']} 을 보관으로 옮김")
    if r["dups"]:
        print(f"  겹친 옛 번호 {'·'.join(map(str, r['dups']))}")
    for x in r["related"]:
        print(f"  같은 대상: {decisions.brief(x)}")
    if r["related"]:
        print(f"  옛 결정을 뒤집는 행이면: zloop ledger supersede <옛 번호> {r['n']} [까닭]")


def run_open(a):
    found = decisions.open_rows()
    print(f"열린 행 {len(found)}" + (f" — {' '.join(str(r['n']) for r in found)}" if found else ""))


def run_close(a):
    r = decisions.close(a.number, a.by, " ".join(a.answer), a.same or ())
    merged = f" · 합침 {'·'.join(str(x['n']) for x in r['merged'])}" if r["merged"] else ""
    print(f"장부 {r['row']['n']} 닫음{merged}")
    if r["channel"]:
        print(f"채널 {r['channel']}\n  SendMessage 대상: {', '.join(r['to'])}")
    else:
        print(f"  {r['error'] or '알릴 다른 역할 없음'}")


def run_supersede(a):
    r = decisions.supersede(a.old, a.new, " ".join(a.why))
    print(f"장부 {r['old']} " + ("이미 뒤집힘 표지" if r["already"] else f"⤳ 뒤집힘(→ {r['new']})"))


def run_tidy(a):
    found = decisions.tidy(a.dry)
    print(f"머리만 열림인 닫힌 행 {len(found)}{'(안 씀)' if a.dry else ' 고침'} {' '.join(map(str, found))}".rstrip())


def run_archive(a):
    r = decisions.archive(a.dry, a.force)
    print(f"본 장부 {r['size'] // 1000}KB(상한 {r['max'] // 1000}KB) · 옮길 행 {r['moved']} · "
          f"{'옮김' if r['done'] else '안 옮김'}")


def run_show(a):
    for n in a.numbers:
        print(decisions.show(n))


def run_recall(a):
    if a.around:
        print("\n".join(map(recall.line, recall.around(a.around))))
    elif a.show:
        print(recall.show(a.show))
    else:
        if not a.terms:
            sys.exit("낱말 하나 이상, 또는 --around <id> · --show <id>")
        sources = a.src.split(",") if a.src else recall.SOURCES
        if set(sources) - set(recall.SOURCES):
            sys.exit(f"--src 는 {','.join(recall.SOURCES)} 에서")
        found = recall.search(a.terms, sources, a.since)
        counts = " · ".join(f"{s} {sum(d['src'] == s and not d.get('error') for d in found)}" for s in sources)
        print(f"걸림 — {counts}" + (f" (앞 {a.limit} 만)" if len(found) > a.limit else ""))
        print("\n".join(map(recall.line, found[:a.limit])))


def _need(a, n):
    if len(a.names) != n:
        sys.exit(f"mark {a.action} 는 이름 {n} 개")
    return a.names


def run_mark(a):
    if a.action == "supersede":
        print(memory_mark.supersede(*_need(a, 2)))
    elif a.action == "contest":
        print(memory_mark.contest(*_need(a, 2), a.why))
    elif a.action == "resolve":
        print(memory_mark.resolve(*_need(a, 2)))
    elif a.action == "verified":
        print(memory_mark.verified(*_need(a, 1)))
    elif a.action == "stale":
        for x in memory_mark.stale():
            print(f"- {x['name']} — {x['desc']}")
    else:
        r = memory_mark.check()
        if a.fix:  # 기계로 뻔한 것(옛 인계서)만
            for m in [m for m in r["missing"] if m["hand"]]:
                print(memory_mark.supersede(m["target"], m["to"]))
            r = memory_mark.check()
        print(f"판정 대기 {len(r['pending'])} · 표지 빠짐 {len(r['missing'])} · 중복 줄 {len(r['dup'])}")
        for m in r["missing"]:
            print(f"- {memory_mark.short(m['target'])}: {m['why']}")
        sys.exit(1 if r["missing"] else 0)


def run_index(a):
    if a.action == "build":
        print(memory_index.write())
    elif a.action == "check":
        missing = memory_index.check()
        print("\n".join([f"빠짐 {len(missing)}", *missing]))
        sys.exit(1 if missing else 0)
    elif a.action == "tag":
        if len(a.words) != 2:
            sys.exit("index tag <파일> <주제> [--always] [--title 글]")
        memory_index.tag(*a.words, always=a.always, title=a.title)
        print(f"{a.words[0]} → {a.words[1]}")
    else:
        print("\n".join(memory_index.related(" ".join(a.words))) or "관련 기억 없음")


def run_record(a):
    print(f"기록 no {rec.record(a.kind, ' '.join(a.text), a.by, a.for_whom)}")


def run_corrections(a):
    if a.note:
        print(f"기록 no {corrections.note(a.note)}")
    elif a.mark is not None:
        m = corrections.mark(a.mark)
        print(f"검토 표시 = no {m['no']} · {m['ts']}")
    else:
        print(corrections.render())


def register(sub):
    s = sub.add_parser("ledger", help="결정 장부·기억·기록").add_subparsers(dest="action_ledger", required=True)

    def cmd(name, func, help_text):
        p = s.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        return p

    p = cmd("add", run_add, "결정 행 올림")
    for name in ("role", "what", "why", "options", "recommend"):
        p.add_argument(name)
    p.add_argument("--separate", help="같은 대상 행이 있어도 다른 결정인 까닭")
    cmd("open", run_open, "열린 행")
    p = cmd("close", run_close, "닫고 올린 역할에 알림")
    p.add_argument("number", type=int)
    p.add_argument("by")
    p.add_argument("answer", nargs="+")
    p.add_argument("--same", type=int, nargs="+")
    p = cmd("supersede", run_supersede, "옛 행에 뒤집힘")
    p.add_argument("old", type=int)
    p.add_argument("new", type=int)
    p.add_argument("why", nargs="*")
    cmd("tidy", run_tidy, "머리만 열림인 닫힌 행 고침").add_argument("--dry", action="store_true")
    p = cmd("archive", run_archive, "닫힌 옛 행을 월별 보관으로")
    p.add_argument("--dry", action="store_true")
    p.add_argument("--force", action="store_true")
    cmd("show", run_show, "보관까지 뒤져 행 보기").add_argument("numbers", type=int, nargs="+")
    p = cmd("recall", run_recall, "옛 결정·채널·지시·기억 찾기")
    p.add_argument("terms", nargs="*")
    p.add_argument("--src")
    p.add_argument("--since", default="", help="MMDD")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--around")
    p.add_argument("--show")
    p = cmd("mark", run_mark, "기억 뒤집힘·모순·확인 표지")
    p.add_argument("action", choices=["supersede", "contest", "resolve", "verified", "stale", "check"])
    p.add_argument("names", nargs="*")
    p.add_argument("--why")
    p.add_argument("--fix", action="store_true")
    p = cmd("index", run_index, "기억 색인을 주제 표로")
    p.add_argument("action", choices=["build", "check", "tag", "related"])
    p.add_argument("words", nargs="*")
    p.add_argument("--always", action="store_true")
    p.add_argument("--title")
    p = cmd("rec", run_record, "의도·결정·실수·끝 한 줄")
    p.add_argument("kind", choices=rec.KINDS)
    p.add_argument("text", nargs="+")
    p.add_argument("--by")
    p.add_argument("--for", dest="for_whom", choices=rec.FORS)
    p = cmd("corrections", run_corrections, "하루 검토 재료")
    p.add_argument("--note")
    p.add_argument("--mark", type=int)
