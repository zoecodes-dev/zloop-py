"""지시 장부 — 끝 조건을 달고 열며, 검사를 다시 돌려 닫음. 사건을 덧붙이기만 함."""
import json
import os
import re
import subprocess
from datetime import datetime

from ..core import config, paths, worklog
from ..ledger import decisions, memory_index
from ..session import roles

NOW_MAX = 500
SLOTS = ("지남", "오늘", "뒤", "날짜 없음", "기다림", "보류")


def _file():
    return paths.state("orders.jsonl")


def events():
    try:
        lines = _file().read_text(encoding="utf-8").split("\n")
    except FileNotFoundError:
        return []
    out = []
    for line in lines:
        try:
            e = json.loads(line)
            if isinstance(e, dict) and "kind" in e:
                out.append(e)
        except ValueError:
            continue  # 쓰다 끊긴 줄
    return out


def _put(event):
    _file().parent.mkdir(parents=True, exist_ok=True)
    with open(_file(), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": worklog.kst_now(), **event}, ensure_ascii=False) + "\n")


def _apply(o, e):
    """사건 하나를 반영한 새 지시. 모르는 사건(Node 판의 이슈·착지 등)은 그대로."""
    kind = e["kind"]
    if kind == "done":
        return {**o, "open": False, "status": "done", "hold": None, "done_ts": e["ts"], "evidence": e.get("evidence")}
    if kind == "drop":
        return {**o, "open": False, "status": "dropped", "hold": None, "done_ts": e["ts"],
                "evidence": f"취소 — {e.get('why')}"}
    if kind == "hold":
        hold = {"why": e.get("why"), "resume": e.get("resume")}
        return {**o, "status": "held", "hold": hold, **({"recheck": e["recheck"]} if e.get("recheck") else {})}
    if kind == "unhold":
        return {**o, "status": "open", "hold": None}
    if kind == "who":
        return {**o, "who": e.get("who"), **({"first": e["first"]} if e.get("first") else {})}
    if kind == "end":
        return {**o, "end": f"{o.get('end', '')} · 더함({e.get('why')}): {e.get('add')}"}
    if kind == "now":
        return {**o, "now": {"text": e.get("text"), "why": e.get("why"), "ts": e["ts"]}}
    if kind == "when":
        cleared = {"after": None, "recheck": None} if e.get("clear") else {}
        return {**o, **cleared, **{k: e[k] for k in ("after", "recheck") if e.get(k)}, "slip": None}
    if kind == "slip":
        return {**o, "slip": {"to": e.get("to"), "why": e.get("why")}}
    if kind == "reopen":
        return {**o, "open": True, "status": "open", "done_ts": None, "evidence": None, "after": None,
                "recheck": None}
    if kind == "evidence":
        return {**o, "evidence": e.get("evidence")}
    if kind == "by":
        return {**o, "by": e.get("by")}
    return o


def state():
    out = {}
    for e in events():
        if e["kind"] == "add":
            out[e["id"]] = {**e, "open": True, "status": "open"}
        elif e.get("id") in out:
            out[e["id"]] = _apply(out[e["id"]], e)
    return list(out.values())


def find(order_id):
    for o in state():
        if o["id"] == order_id:
            return o
    raise ValueError(f"없는 지시 {order_id}")


def _open(order_id):
    o = find(order_id)
    if not o["open"]:
        raise ValueError(f"열린 지시가 아님 {order_id}")
    return o


def opener():
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    return ((roles.read_rec(sid) if sid else None) or {}).get("role") or "모름"


def _check_who(who):
    names = list(config.roles())
    if not (who in names or who == "오너" or re.fullmatch(r"팀원:\S+", who or "")):
        raise ValueError(f"who 「{who}」 는 역할 이름({'·'.join(names)})·오너·팀원:<이름> 가운데 하나")


def _when_at(text):
    """한국 시각 「YYYY-MM-DD HH:MM」."""
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=worklog.KST).isoformat()
    except ValueError:
        raise ValueError(f"recheck 는 \"YYYY-MM-DD HH:MM\"(한국 시각) — 받은 값 {text}") from None


def _timing(order_id, after, recheck):
    if after and (after == order_id or after not in {o["id"] for o in state()}):
        raise ValueError(f"after 는 있는 다른 지시 번호 — 받은 값 {after}")
    return {**({"after": after} if after else {}), **({"recheck": _when_at(recheck)} if recheck else {})}


def add(text, end, who=None, first=None, check=None, by=None, quote=None, after=None, recheck=None):
    if not (text or "").strip() or not (end or "").strip():
        raise ValueError("지시 글과 끝 조건(--end)이 필요")
    by = by or opener()
    timing = _timing(None, after, recheck)
    # 담당·첫 일 없이 열면 쌓임 — 오너 원문만 예외
    if by != "오너":
        _check_who(who)
        if len((first or "").strip()) < 4:
            raise ValueError("first(첫 일 한 줄)가 필요 — 맡을 쪽이 없으면 열지 말 것")
    elif not quote:
        raise ValueError("by 오너 는 quote(오너 원문 그대로)가 필요")
    order_id = f"O{worklog.next_no()}"
    extra = {k: v for k, v in (("who", who), ("first", first), ("quote", quote), ("check", check)) if v}
    _put({"kind": "add", "id": order_id, "text": text.strip(), "end": end.strip(), "by": by, **extra, **timing})
    return order_id


def done(order_id, evidence, at=None):
    o = _open(order_id)
    if not (evidence or "").strip():
        raise ValueError("evidence(cmd#·해시)가 필요")
    if o.get("check"):
        at = str(at or os.getcwd())
        # 옛 코드에서 통과한 검사로 닫지 않게
        lack = [h for h in re.findall(r"\b(?=[0-9a-f]*\d)[0-9a-f]{10,40}\b", evidence)
                if subprocess.run(["git", "-C", at, "merge-base", "--is-ancestor", h, "HEAD"],
                                  capture_output=True).returncode != 0]
        if lack:
            raise ValueError(f"{order_id} 안 닫음 — 검사를 돌릴 자리({at})에 {' '.join(lack)} 가 없음 · --at <작업 자리>")
        try:
            run = subprocess.run(["bash", "-c", o["check"]], cwd=at, capture_output=True, text=True,
                                 errors="replace", timeout=600)
        except subprocess.TimeoutExpired:
            raise ValueError(f"{order_id} 끝 조건 검사가 600초를 넘김 — 안 닫음") from None
        if run.returncode != 0:
            raise ValueError(f"{order_id} 끝 조건 검사 실패(exit {run.returncode}) — 안 닫음\n"
                             f"{(run.stdout + run.stderr)[-800:]}")
    _put({"kind": "done", "id": order_id, "evidence": evidence.strip()})


def drop(order_id, why):
    _open(order_id)
    if not why:
        raise ValueError("why 가 필요")
    _put({"kind": "drop", "id": order_id, "why": why})


def hold(order_id, why, resume, recheck=None):
    o = _open(order_id)
    if o["status"] == "held":
        raise ValueError(f"{order_id} 는 이미 보류")
    if not (why and resume):
        raise ValueError("why(까닭)와 resume(재개 조건)이 필요")
    at = _when_at(recheck) if recheck else None
    if not at and not o.get("recheck"):
        raise ValueError("보류는 recheck(다시 볼 때)가 필요 — 날짜 없는 보류는 아무도 다시 안 봄")
    if at and o.get("recheck") and datetime.fromisoformat(at) > datetime.fromisoformat(o["recheck"]):
        raise ValueError(f"{order_id} 날짜는 담당이 못 미룸 — 보류는 recheck 없이")
    _put({"kind": "hold", "id": order_id, "why": why, "resume": resume, **({"recheck": at} if at else {})})


def unhold(order_id, why):
    if _open(order_id)["status"] != "held" or not why:
        raise ValueError("보류 중인 지시와 why 가 필요")
    _put({"kind": "unhold", "id": order_id, "why": why})


def add_end(order_id, line, why):
    """끝 조건은 더하기만 — 좁힘을 막음."""
    _open(order_id)
    if not (line and why):
        raise ValueError("더할 줄과 why 가 필요")
    _put({"kind": "end", "id": order_id, "add": line, "why": why})


def assign(order_id, who, first=None):
    find(order_id)
    _check_who(who)
    _put({"kind": "who", "id": order_id, "who": who, **({"first": first} if first else {})})


def reopen(order_id, why, by):
    o = find(order_id)
    if o["open"] or not (why and by):
        raise ValueError("닫힌 지시와 why·by 가 필요")
    if o["status"] == "dropped" and by != "오너":
        raise ValueError("취소된 지시는 by 오너 만 다시 엶")
    _put({"kind": "reopen", "id": order_id, "why": why, "by": by})


def when(order_id, after=None, recheck=None, clear=False, by=None, why=None, quote=None):
    """때 조건. 날짜를 뒤로 미루거나 지우는 것은 오너만 — 담당은 청만 남김."""
    o = _open(order_id)
    if not (after or recheck or clear):
        raise ValueError("after·recheck·clear 가운데 하나")
    timing = _timing(order_id, after, recheck)
    later = o.get("recheck") and (datetime.fromisoformat(timing["recheck"]) > datetime.fromisoformat(o["recheck"])
                                  if recheck else clear)
    if later and by == "오너" and not quote:
        raise ValueError("by 오너 는 quote(오너 원문)가 필요")
    if later and by != "오너":
        if not why:
            raise ValueError("날짜는 담당이 못 미룸 — 청하려면 why(못 끝낸 까닭)")
        _put({"kind": "slip", "id": order_id, "to": timing.get("recheck"), "why": why, "by": opener()})
        return "날짜 그대로 — 미루기 청을 남김"
    _put({"kind": "when", "id": order_id, **timing, **({"clear": True} if clear else {}),
          **({"by": by, "quote": quote} if later else {})})
    return "때 조건 바꿈"


def set_now(order_id, text, why):
    _open(order_id)
    text = " ".join((text or "").split())
    if not (text and why):
        raise ValueError("현재 상태와 why(무엇이 바뀌었나)가 필요")
    if len(text) > NOW_MAX:
        raise ValueError(f"현재 상태는 {NOW_MAX}자까지 — 지금 {len(text)}자")
    _put({"kind": "now", "id": order_id, "text": text, "why": why, "by": opener()})


def history(order_id):
    found = [e for e in events() if e.get("id") == order_id]
    if not found:
        raise ValueError(f"없는 지시 {order_id}")
    return "\n".join(f"{e['ts'][5:16].replace('T', ' ')} {e['kind']} " + json.dumps(
        {k: v for k, v in e.items() if k not in ("ts", "kind", "id")}, ensure_ascii=False) for e in found)


def due(now=None):
    """때가 찬 지시."""
    now = now or datetime.now(worklog.KST)
    every = {o["id"]: o for o in state()}
    out = []
    for o in every.values():
        if not o["open"]:
            continue
        if o.get("recheck") and datetime.fromisoformat(o["recheck"]) <= now:
            out.append({"id": o["id"], "kind": "recheck", "at": o["recheck"], "text": o.get("text", "")})
        parent = every.get(o.get("after"))
        if parent and not parent["open"]:
            out.append({"id": o["id"], "kind": "after", "after": parent["id"],
                        "dropped": parent["status"] == "dropped", "text": o.get("text", "")})
    return out


def _day(text):
    return str(text or "")[5:16].replace("T", " ")


def _cut(text, n):
    text = " ".join(str(text or "").split())
    return f"{text[:n]}…" if len(text) > n else text


def slot_of(o, every, now):
    """지시 하나는 한 칸에만."""
    at = datetime.fromisoformat(o["recheck"]) if o.get("recheck") else None
    parent = every.get(o.get("after"))
    if o.get("slip") or (parent and parent["open"]):
        return "기다림"
    if at and at <= now:
        return "지남"
    if o["status"] == "held":
        return "보류"
    if not at:
        return "날짜 없음"
    return "오늘" if at.astimezone(worklog.KST).date() == now.astimezone(worklog.KST).date() else "뒤"


def mine(role=None):
    """내 몫을 손댈 차례로, 그리고 셈."""
    now, every = datetime.now(worklog.KST), {o["id"]: o for o in state()}
    found = [(slot_of(o, every, now), o) for o in every.values() if o["open"] and (not role or o.get("who") == role)]
    found.sort(key=lambda x: (SLOTS.index(x[0]), x[1].get("recheck") or "9", x[1]["id"]))
    counts = " + ".join(f"{s} {sum(1 for slot, _ in found if slot == s)}" for s in SLOTS)
    return found, f"{len(found)} = {counts}"


def decision_of(o, rows):
    """이 지시에 걸린 닫힌 결정 가운데 가장 나중 것 — 뒤 행이 앞 행을 가리키면 따라감."""
    def cites(text, n):
        return re.search(rf"장부 ?(?:\d+ ?· ?)*{n}(?!\d)", text)

    own, hit = f"{o.get('text', '')} {o.get('end', '')}", None
    for r in sorted(rows, key=lambda r: r["n"]):
        text = f"{r['what']} {r['why']}"
        linked = re.search(rf"{o['id']}(?!\d)", text) or cites(own, r["n"]) or (hit and cites(text, hit["n"]))
        if linked and r["st"].startswith("닫힘"):
            hit = r
    return hit


def next_text(role=None, rows=None):
    """지금 할 일 하나와 내 몫 셈."""
    found, tally = mine(role)
    o, slot = next(((o, s) for s, o in found if s not in ("기다림", "보류")), (None, None))
    if not o:
        return f"{role or '전체'} 몫 {tally}\n지금 손댈 지시 없음"
    if rows is None:
        try:
            rows = decisions.all_rows()
        except ValueError:
            rows = []
    d, now = decision_of(o, rows), o.get("now")
    out = [f"지금 할 일 — {o['id']} · {slot} {_day(o.get('recheck'))}".rstrip(),
           f"현재 상태({_day(now['ts'])}): {now['text']}" if now else f"무엇: {_cut(o.get('text'), 300)}",
           o.get("quote") and f"오너 원문: 「{_cut(o['quote'], 200)}」",
           d and f"걸린 결정 가운데 가장 나중: 장부 {d['n']} {_cut(d['what'], 130)} → {_cut(d['st'], 130)}",
           d and not (now and str(d["n"]) in now["why"]) and "  이 결정이 끝 조건과 다르면 order now 로 현재 상태부터 고침",
           not now and o.get("first") and f"첫 일: {_cut(o['first'], 200)}",
           f"끝 재는 법: {_cut(o['check'], 200)}" if o.get("check") else f"끝 조건(검사 명령 없음): {_cut(o.get('end'), 300)}",
           f"{role or '전체'} 몫 {tally}", f"전체 기록: zloop order show {o['id']}"]
    out = [x for x in out if x]
    try:
        if found_memory := memory_index.related("\n".join(out[:3]), 5):
            out += ["", "걸린 기억(기억 폴더의 그 파일을 읽음):", *found_memory]
    except (OSError, ValueError):
        pass  # 기억 폴더 없는 곳
    return "\n".join(out)


def line(o):
    held = f" [보류 — {o['hold']['why']} · 재개: {o['hold']['resume']}]" if o["status"] == "held" else ""
    when_text = f" [{_day(o['recheck'])}]" if o.get("recheck") else ""
    return f"- {o['id']}{held}{when_text} {_cut(o.get('text'), 80)} — 끝 조건: {_cut(o.get('end'), 80)}"


def slips():
    return [f"- {o['id']} {o.get('who') or '-'} · {_day(o.get('recheck'))} → {_day(o['slip']['to']) or '날짜 없앰'} · "
            f"{o['slip']['why']}" for o in state() if o["open"] and o.get("slip")]

