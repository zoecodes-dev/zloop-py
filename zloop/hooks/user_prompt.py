"""UserPromptSubmit: 턴·교정 기록, 지금 시각, 때가 찬 지시·닫힌 장부·채널·기다리는 세션·걸린 기억."""
import json
import re
import time
from datetime import datetime

from ..channel import send, watch
from ..core import paths, worklog
from ..ledger import decisions, memory_index
from ..orders import orders
from ..session import status
from . import common

DUE_MAX = 3
PERM_MIN, RESHOW_SECONDS = 5, 1800
ASK = re.compile(r"[?？]|알려\s*줘|조사|찾아|확인해|분석|검토|비교|왜|어떻게|뭐야|뭔지|어때|맞아|아니야|있어\??$|없어\??$|[가까나니지죠]\s*$")
LOADED = re.compile(r"잖아|문제점|문제가\s*있|안\s*될\s*거|없을\s*거|실효|효과\s*없|필요\s*없|아니야\s*\?|왜\s*안|같은데|이상하|잘못|틀렸|낫다고")


def frame(prompt):
    """질문 표지 — 묻는 방향에 끌려가지 않게."""
    p = prompt.strip()
    if len(p) <= 12 or p.startswith(("<", "/")):
        return ""
    loaded = LOADED.search(p)
    if not loaded and not ASK.search(p):
        return ""
    base = "조사 방법: 질문에 깔린 판단은 확인할 대상 · 찬성 근거와 반대 근거를 둘 다 찾음 · 확인한 것과 추정을 갈라 씀"
    if not loaded:
        return base
    return f"이 질문에 판단이 깔려 있음(「{loaded[0]}」) — 「전제: …」 「전제 빼고 다시 쓴 물음: …」 두 줄을 정하고 반대 근거부터. {base}"


def due_notice(role):
    asked = {o["id"] for o in orders.state() if o.get("slip")}
    owner = {o["id"]: o.get("who") for o in orders.state()}
    found = [d for d in orders.due() if (role == "lead" or owner[d["id"]] == role) and not (d["kind"] == "recheck" and d["id"] in asked)]
    lines = [f"⚠ 다시 볼 때 지남 — 지시 {d['id']} {d['text'][:40]} · 끝냈으면 zloop order done, 아니면 order when --recheck" if d["kind"] == "recheck"
             else f"⚠ 앞 지시 {d['after']} {'취소됨' if d['dropped'] else '닫힘'} — 지시 {d['id']} 차례({d['text'][:40]})" for d in found]
    return "\n".join(lines[:DUE_MAX] + ([f"… 때가 찬 지시 외 {len(lines) - DUE_MAX}"] if len(lines) > DUE_MAX else []))


def closed_notice(role, sid):
    """지난번 본 뒤 닫힌 내 장부 행."""
    try:
        rows = decisions.all_rows()
    except ValueError:
        return ""
    mine = [r for r in rows if not decisions.is_open(r) and (role == "lead" or r["role"] == role)]
    name = re.sub(r"[^\w-]", "_", sid)
    path = paths.state("ledger_seen", f"{name}.json")
    try:
        seen = set(json.loads(path.read_text()))
    except (OSError, ValueError):
        seen = None
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, json.dumps([r["n"] for r in mine]))
    if seen is None:
        return ""
    return "\n".join(f"장부 {r['n']} 닫힘({r['role']}) — {' '.join(r['st'].split())[:80]}" for r in mine if r["n"] not in seen)


def channel_notice(role):
    """하루 안에 나에게 온 채널 글 셋."""
    try:
        folder = send.root() / send.FOLDER
        names = [p.name for p in folder.iterdir()]
    except (ValueError, OSError):
        return ""
    mine = sorted((n for n in names if send.num_of(n) is not None and watch.to_me(n, role)), key=send.num_of, reverse=True)[:3]
    rows = []
    for name in mine:
        at = (folder / name).stat().st_mtime
        if time.time() - at <= 86400:
            rows.append(f"{send.num_of(name)}({name.split('→')[0]} · {datetime.fromtimestamp(at, worklog.KST):%H:%M})")
    return f"나에게 온 채널 최근: {' · '.join(rows)} — 처리 안 한 번호면 그 파일부터 읽음" if rows else ""


def waiting_notice(sid):
    """다른 세션이 오너를 기다림. 같은 물음은 30분에 한 번."""
    now = datetime.now(worklog.KST)
    found = [x for x in status.waiting(now) if x.get("role") and x["sid"] != sid and x["min"] >= PERM_MIN]
    if not found:
        return ""
    path = paths.state("waiting_shown.json")
    try:
        shown = dict(json.loads(path.read_text()))
    except (OSError, ValueError, TypeError):
        shown = {}
    fresh = [x for x in found if time.time() - shown.get(f"{x['sid']}|{x['ts']}", 0) >= RESHOW_SECONDS][:3]
    if not fresh:
        return ""
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, json.dumps({**shown, **{f"{x['sid']}|{x['ts']}": time.time() for x in fresh}}))
    return "\n".join(f"⚠ {x['role']} 가 오너를 {x['min']}분째 기다림 — {x['kind']} {x.get('tool') or ''} {x.get('word') or ''}".rstrip() for x in fresh)


def check(payload, role):
    sid, prompt = payload.get("session_id"), str(payload.get("prompt") or "")
    human = common.is_human_prompt(prompt)
    common.record("turn", payload, role, human=human, clock=True, head=worklog.mask(prompt[:80]))
    if human and common.is_correction_signal(prompt):
        said = [common.text_of(o.get("message")) for o in common.transcript(payload.get("transcript_path"), 512 * 1024)
                if o.get("type") == "assistant"]
        previous = next((t for t in reversed(said) if t), "")
        common.record("correction", payload, role, text=worklog.mask(prompt[:300]), prev=worklog.mask(previous[:300]))
    def part(make, *args):
        return common.part("user_prompt", lambda: make(*args))

    waiting = part(waiting_notice, sid) if human else ""
    memories = part(memory_index.related, prompt, 5) if human and common.has_memory() else []
    notes = [f"지금 시각 {worklog.kst_now()[:16].replace('T', ' ')} KST — 파일에 시각을 쓸 땐 이 값이나 date", waiting,
             part(due_notice, role), part(closed_notice, role, sid), part(channel_notice, role),
             "이 글에 걸린 기억(기억 폴더의 그 파일을 읽음):\n" + "\n".join(memories) if memories else "",
             frame(prompt) if human else ""]
    return {"context": "\n".join(x for x in notes if x), **({"system": waiting} if waiting else {})}
