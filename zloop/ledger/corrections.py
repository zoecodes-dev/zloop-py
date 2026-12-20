"""실수·교정 기록을 모아 하루 검토 재료로."""
import json
import os
import re
from datetime import datetime

from ..core import paths, worklog
from ..session import roles
from . import memory_mark

KINDS = {"correction", "claim", "mistake"}
RECUR = re.compile(r"했는데|했잖|말했|라고 했|반영\s*안|(^|\s)또(\s|$)|다시\s*말")


def note(text):
    text = (text or "").strip()
    if not text:
        raise ValueError("무엇을 틀렸나 한 줄이 필요")
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    record = roles.read_rec(sid) if sid else None
    number = worklog.next_no()
    worklog.append({"no": number, "ts": worklog.kst_now(), "sid": sid, "role": (record or {}).get("role"),
                    "kind": "mistake", "text": worklog.mask(text[:500])})
    return number


def read_mark():
    try:
        return json.loads(paths.state("review_mark.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"no": 0, "ts": None}


def mark(number):
    if number < 0:
        raise ValueError("목록 끝에 찍힌 번호가 필요")
    value = {"no": number, "ts": worklog.kst_now()}
    paths.state().mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(paths.state("review_mark.json"), json.dumps(value))
    return value


def records(since):
    out = []
    for path in sorted(paths.state("days").glob("*.jsonl")):
        if since["ts"] and path.stem < since["ts"][:10]:
            continue
        for line in path.read_text(encoding="utf-8").split("\n"):
            try:
                r = json.loads(line)
                if r.get("no", 0) > since["no"] or (since["ts"] and r.get("ts", "") > since["ts"]):
                    out.append(r)
            except (ValueError, AttributeError):
                continue
    return sorted(out, key=lambda r: r.get("no", 0))


def groups(found):
    """같은 사람 턴 안의 기록은 한 묶음."""
    turns, out = {}, {}
    for r in found:
        if r.get("kind") == "turn" and r.get("human"):
            turns[r.get("sid")] = r.get("no")
            continue
        if r.get("kind") not in KINDS and not (r.get("kind") == "guard" and r.get("decision") == "deny"):
            continue
        key = (r.get("sid"), turns.get(r.get("sid")))
        out.setdefault(key, {"sid": key[0], "role": r.get("role"), "turn": key[1], "items": []})["items"].append(r)
    return list(out.values())


def _feedback():
    try:
        return sorted(memory_mark.folder().glob("feedback[-_]*.md"), key=lambda p: p.stat().st_mtime)
    except ValueError:
        return []


def new_memories(since):
    floor = datetime.fromisoformat(since["ts"]).timestamp() if since["ts"] else 0
    return [(p.name, memory_mark.front(p).get("description", "")) for p in _feedback() if p.stat().st_mtime > floor]


def _words(text):
    return set(re.findall(r"[가-힣]{2,}|[a-z0-9_]{3,}", str(text or "").lower()))


def recurrences(found):
    """「전에 말했다」 교정, 또는 옛 기억과 많이 겹치는 실수."""
    memories = [(p.name, _words(p.read_text(encoding="utf-8")), p.stat().st_mtime) for p in _feedback()]
    out = []
    for r in found:
        words = _words(r.get("text"))
        before = float("inf")
        if r.get("kind") == "mistake" and r.get("ts"):
            before = datetime.fromisoformat(r["ts"]).timestamp()
        hits = sorted(((len(words & w), n) for n, w, at in memories if at < before), reverse=True)[:2]
        hits = [(k, n) for k, n in hits if k]
        if r.get("kind") == "correction" and RECUR.search(r.get("text") or ""):
            out.append((r, hits))
        elif r.get("kind") == "mistake" and hits and hits[0][0] >= 4 and hits[0][0] / max(len(words), 1) >= 0.4:
            out.append((r, hits))
    return out


def _item(r):
    what = f"관문 거부: {r.get('what')}" if r.get("kind") == "guard" else f"{r.get('kind')}: {r.get('text', '')}"
    prev = f"\n  - 직전 답: {r['prev'][:120]}" if r.get("prev") else ""
    return f"- no {r.get('no')} {what}{prev}"


def render():
    since = read_mark()
    found = records(since)
    bundles, fresh = groups(found), new_memories(since)
    # 목록을 만든 번호까지만 표시 — 사이에 온 재료를 잃지 않게
    upto = found[-1].get("no", since["no"]) if found else since["no"]
    out = [f"# 교정 검토 재료 — 지난 검토 {since['ts'] or '없음'} 뒤", ""]
    if again := recurrences(found):
        out += ["## 재발 후보", *(f"- no {r.get('no')} 「{(r.get('text') or '')[:80]}」 → 겹치는 기억: "
                              f"{' · '.join(f'{n}({k})' for k, n in hits) or '없음 — 새 규칙'}" for r, hits in again), ""]
    for i, x in enumerate(bundles, 1):
        out += [f"## 묶음 {i} · {x['role'] or '-'} · {(x['sid'] or '-')[:8]} · 턴 {x['turn'] or '-'}",
                *map(_item, x["items"]), ""]
    if fresh:
        out += ["## 새 기억 파일", *(f"- {name} — {desc}" for name, desc in fresh), ""]
    try:
        old = memory_mark.stale()
    except ValueError:
        old = []
    if old:
        out += ["## 상태 기억 확인 — 맞으면 `zloop ledger mark verified <이름>`, 틀리면 고치거나 supersede",
                *(f"- {x['name']} — {x['desc'][:120]}" for x in old), ""]
    out += [f"합: 묶음 {len(bundles)} · 새 기억 {len(fresh)}", f"다 봤으면 `zloop ledger corrections --mark {upto}`"]
    return "\n".join(out)


def pending():
    since = read_mark()
    return len(groups(records(since))) + len(new_memories(since))
