"""`zloop order <명령>`."""
from datetime import datetime, timedelta, timezone

from ..maint import order_audit
from . import daily, orders


def run_add(a):
    order_id = orders.add(a.text, a.end, a.who, a.first, a.check, a.by, a.quote, a.after, a.recheck)
    print(f"지시 {order_id} 열림")


def run_done(a):
    orders.done(a.id, a.evidence, a.at)
    print(f"지시 {a.id} 닫힘")


def run_drop(a):
    orders.drop(a.id, a.why)
    print(f"지시 {a.id} 취소")


def run_hold(a):
    orders.hold(a.id, a.why, a.resume, a.recheck)
    print(f"지시 {a.id} 보류 — 재개: {a.resume}")


def run_unhold(a):
    orders.unhold(a.id, a.why)
    print(f"지시 {a.id} 보류 풂")


def run_end(a):
    orders.add_end(a.id, a.add, a.why)
    print(f"{a.id} 끝 조건에 더함")


def run_who(a):
    orders.assign(a.id, a.who, " ".join(a.first) or None)
    print(f"{a.id} 맡을 쪽 {a.who}")


def run_reopen(a):
    orders.reopen(a.id, a.why, a.by)
    print(f"지시 {a.id} 다시 엶")


def run_when(a):
    print(f"{a.id} {orders.when(a.id, a.after, a.recheck, a.clear, a.by, a.why, a.quote)}")


def run_now(a):
    orders.set_now(a.id, " ".join(a.text), a.why)
    print(f"{a.id} 현재 상태 바꿈")


def run_show(a):
    print(orders.history(a.id))


def run_next(a):
    print(orders.next_text(a.role or (orders.opener() if orders.opener() != "모름" else None)))


def run_slips(a):
    found = orders.slips()
    print("\n".join([f"오너께 올릴 미루기 청 {len(found)}", *found]))


def run_said(a):
    since = datetime.now(timezone.utc) - timedelta(days=a.days)
    for i, u in enumerate(order_audit.utterances(since), 1):
        one = " ".join(u["text"].split())
        print(f"L{i} [{u['sid']}] {one}")


def run_list(a):
    found = [o for o in orders.state() if a.all or o["open"]]
    print("\n".join([f"지시 {len(found)}", *map(orders.line, found)]))


def run_daily(a):
    r = daily.count(a.day)
    if a.write:
        daily.save(r)
    print(daily.line(r))
    if r["old_ids"]:
        print(f"오래 열린 지시: {' · '.join(r['old_ids'])}")
    for d in orders.due():
        why = f"다시 볼 때 {d['at'][5:16].replace('T', ' ')} 지남" if d["kind"] == "recheck" else \
            f"앞 지시 {d['after']} {'취소됨' if d['dropped'] else '닫힘'}"
        print(f"- {d['id']} {why} · {d['text'][:60]}")


def register(sub):
    s = sub.add_parser("order", help="지시 장부").add_subparsers(dest="action_order", required=True)

    def cmd(name, func, help_text, ident=True, need=()):
        p = s.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        if ident:
            p.add_argument("id")
        for option in need:
            p.add_argument(f"--{option}", required=True)
        return p

    cmd("said", run_said, "지난 며칠 사람이 친 말", ident=False).add_argument("--days", type=int, default=7)
    p = cmd("add", run_add, "지시 열기", ident=False, need=("end",))
    p.add_argument("text")
    for option in ("who", "first", "check", "by", "quote", "after"):
        p.add_argument(f"--{option}")
    p.add_argument("--recheck", help="YYYY-MM-DD HH:MM")
    cmd("done", run_done, "검사를 돌려 닫기", need=("evidence",)).add_argument("--at", help="검사를 돌릴 작업 자리")
    cmd("drop", run_drop, "취소", need=("why",))
    cmd("hold", run_hold, "보류", need=("why", "resume")).add_argument("--recheck")
    cmd("unhold", run_unhold, "보류 풀기", need=("why",))
    cmd("end", run_end, "끝 조건 줄 더하기", need=("add", "why"))
    p = cmd("who", run_who, "맡을 쪽 바꾸기")
    p.add_argument("who")
    p.add_argument("first", nargs="*")
    cmd("reopen", run_reopen, "닫힌 지시 다시 열기", need=("why", "by"))
    p = cmd("when", run_when, "때 조건")
    for option in ("after", "recheck", "by", "why", "quote"):
        p.add_argument(f"--{option}")
    p.add_argument("--clear", action="store_true")
    cmd("now", run_now, "현재 상태 500자", need=("why",)).add_argument("text", nargs="+")
    cmd("show", run_show, "지시 전체 기록")
    cmd("next", run_next, "지금 할 일 하나", ident=False).add_argument("role", nargs="?")
    cmd("slips", run_slips, "미루기 청", ident=False)
    cmd("list", run_list, "열린 지시", ident=False).add_argument("--all", action="store_true")
    p = cmd("daily", run_daily, "아침 점검", ident=False)
    p.add_argument("--day")
    p.add_argument("--write", action="store_true")
