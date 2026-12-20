"""나에게 온 새 채널 파일을 알림. 알린 자리를 기억해 다시 걸면 그 사이 것부터."""
import json
import os
import re
import time

from ..core import paths, worklog
from ..session import roles
from . import send

WINDOW = 100  # 낮은 번호가 늦게 써져도 잡도록 최근 번호는 이름으로 기억


def to_me(name, me):
    m = re.search(r"→([^_]+)_\d{8}_", name)
    return bool(m) and me in m.group(1).split("·")


def reply_to(name, me):
    """codex·win 회신은 이름 낱말에 내 역할."""
    return name.startswith("회신_") and me in re.split(r"[_·]", name.removesuffix(".md"))


def pick(names, me_numbers, senders, hold, now, age_of):
    """몰아 읽는 보낸이의 ★ 없는 글은 가장 오래된 것이 hold 를 넘을 때만 깨움. 내 글의 답은 바로."""
    def held(name):
        sender = name.split("→")[0]
        answer = re.search(r"_\d{8}_\d+_(\d+)_", name)
        return (("*" in senders or sender in senders) and "★" not in name
                and not (answer and int(answer.group(1)) in me_numbers))

    if any(not held(n) for n in names):
        return names
    return names if names and now - min(age_of(n) for n in names) >= hold else []


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return time.time()


def tick(me, state, sender=None, after=None):
    """(새로 알릴 줄, 다음 상태). state 가 비면 지금 자리부터."""
    root = send.root()
    folder = root / send.FOLDER
    present = {p.name: send.num_of(p.name) for p in folder.glob("*.md")}
    numbered = {n: k for n, k in present.items() if k is not None}
    top = max(numbered.values(), default=0)
    if after is not None:
        floor, seen = after - 1, set()
    elif "floor" in state:
        floor, seen = state["floor"], set(state["seen"])
    else:
        floor = max(0, top - WINDOW)
        seen = {n for n, k in numbered.items() if k > floor}
    fresh = sorted((n for n, k in numbered.items() if k > floor and n not in seen), key=numbered.get)
    hits = [n for n in fresh if to_me(n, me) and (not sender or n.startswith(f"{sender}→"))]

    held = state.get("held", [])
    conf = roles.role_conf(roles.role_by_name(me) or me).get("wait_batch")
    if conf and not sender:
        waiting = [*held, *(n for n in hits if n not in held)]
        mine = {k for n, k in numbered.items() if n.split("→")[0] == me}
        hits = pick(waiting, mine, conf.get("from", []), conf.get("hold_min", 60) * 60, time.time(),
                    lambda n: _mtime(folder / n))
        held = [] if hits else waiting
    lines = [f"새 채널 {send.FOLDER}: {folder / n}" for n in hits]

    marks = dict(state.get("mtime", {}))
    for other in ("codex", "win"):
        if other not in marks:
            marks[other] = 0 if after is not None else time.time()
            if after is None:
                continue
        replies = [(p, _mtime(p)) for p in (root / other).glob("*.md") if reply_to(p.name, me)]
        new = [(p, t) for p, t in replies if t > marks[other]]
        lines += [f"새 채널 {other}: {p}" for p, _ in new]
        marks[other] = max([marks[other], *(t for _, t in new)])

    low = max(floor, top - WINDOW)
    keep = {n for n in seen | set(fresh) if numbered.get(n, 0) > low}
    return lines, {"floor": low, "seen": sorted(keep), "held": held, "mtime": marks}


def check_name(me):
    """모르는 이름으로 걸면 영영 안 깸. 역할표를 못 읽으면 막지 않음."""
    known = [n for role, r in roles.config.roles().items() for n in (role, *r.get("names", []))]
    if known and me not in known:
        raise ValueError(f"역할 이름 아님: {me} — 역할표 이름: {' · '.join(dict.fromkeys(known))}")


def once(me, sender=None, after=None):
    check_name(me)
    path = paths.state("channel_seen", f"{os.path.basename(me)}.json")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    lines, state = tick(me, state, sender, after)
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, json.dumps(state, ensure_ascii=False))
    return lines


def watch(me, sender=None, every=5.0, until=False, single=False, after=None):
    while True:
        lines = once(me, sender, after)
        after = None
        if lines:
            print("\n".join(lines), flush=True)
        if single or (until and lines):
            return
        time.sleep(every)
