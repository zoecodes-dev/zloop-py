"""기억의 뒤집힘·모순 표지. 지우지 않고 표시."""
import os
import re
from datetime import datetime
from pathlib import Path

from ..core import config, paths, worklog

SUP, CON = "⤳ 뒤집힘", "⚖ 판정 대기"
LINE = re.compile(r"^- (?:(⤳ 뒤집힘\(→ [^)]*\)|⚖ 판정 대기\(↔ [^)]*\)) )?\[([^\]]*)\]\((.+?)\)(?= —|\s*$)")
HANDOVER = re.compile(r"인계서_([^_/]+)_(\d{8})_([^/]+?)\.md$")
WHEN = {"새벽": 0, "아침": 1, "낮": 2, "오후": 3, "저녁": 4, "밤": 5}
FRONT = re.compile(r"^---\n(.*?)\n---\n", re.S)


def folder():
    places = config.places()
    if places.get("memory_dir"):
        return Path(places["memory_dir"]).expanduser()
    if places.get("repo"):
        repo = str(Path(places["repo"]).expanduser())
        return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", repo) / "memory"
    raise ValueError(f"기억 폴더가 없음 — {paths.places_file()} 의 memory_dir 나 repo")


def short(target):
    return Path(target).name.removesuffix(".md")


def _lines():
    try:
        return (folder() / "MEMORY.md").read_text(encoding="utf-8").split("\n")
    except FileNotFoundError:
        return []


def entries(lines):
    """색인 줄, 그리고 주제 목록에만 있어 색인에 없는 기억 파일."""
    found = []
    for i, line in enumerate(lines):
        m = LINE.match(line)
        if m:
            found.append({"i": i, "mark": m[1] or "", "title": m[2], "target": m[3]})
    listed = {e["target"] for e in found}
    for p in sorted(folder().glob("*.md")):
        if p.name != "MEMORY.md" and p.name not in listed:
            mark = front(p)
            sup = f"{SUP}(→ {mark['superseded_by']})" if mark.get("superseded_by") else ""
            con = f"{CON}(↔ {mark.get('contested_with')})" if mark.get("status") == "contested" else ""
            found.append({"i": None, "mark": sup or con, "title": p.name, "target": p.name})
    return found


def find(found, name):
    hit = [e for e in found if name in (e["target"], Path(e["target"]).name)] or \
        [e for e in found if name in e["target"]]
    if len(hit) != 1:
        raise ValueError(f"기억 {len(hit)} 개가 「{name}」 에 맞음 — 고유한 조각으로")
    return hit[0]


def file_of(entry):
    target = entry["target"]
    path = folder() / target
    return path if not os.path.isabs(target) and path.is_file() else None


def front(path):
    m = FRONT.match(path.read_text(encoding="utf-8"))
    return dict(re.findall(r"^\s*(\w+):[ \t]*(.*)$", m[1], re.M)) if m else {}


def set_front(path, put=None, drop=()):
    put = put or {}
    text = path.read_text(encoding="utf-8")
    m = FRONT.match(text)
    if not m:
        raise ValueError(f"머리 없음: {path}")
    head = [x for x in m[1].split("\n") if not x.startswith(tuple(f"{k}:" for k in (*put, *drop)))]
    at = next((i for i, x in enumerate(head) if x.startswith("description:")), -1)
    head[at + 1:at + 1] = [f"{k}: {v}" for k, v in put.items()]
    worklog.write_atomic(path, "---\n" + "\n".join(head) + "\n---\n" + text[m.end():])


def _set_mark(lines, entry, mark):
    if entry["i"] is None:
        return lines
    out = list(lines)
    m = LINE.match(out[entry["i"]])
    out[entry["i"]] = f"- {mark + ' ' if mark else ''}[{m[2]}]({m[3]}){out[entry['i']][m.end():]}"
    return out


def _save(lines):
    if lines:
        worklog.write_atomic(folder() / "MEMORY.md", "\n".join(lines))


def supersede(old, new):
    lines = _lines()
    found = entries(lines)
    o, n = find(found, old), find(found, new)
    path = file_of(o)
    if path:
        set_front(path, {"superseded_by": short(n["target"])}, ("status", "contested_with", "contested_why"))
    elif o["i"] is None:
        raise ValueError(f"표지를 둘 곳이 없음: {o['target']}")
    _save(_set_mark(lines, o, f"{SUP}(→ {short(n['target'])})"))
    return f"{short(o['target'])} {SUP} → {short(n['target'])}"


def contest(a, b, why):
    if not why:
        raise ValueError("까닭(--why) 필요")
    lines = _lines()
    found = entries(lines)
    pair = find(found, a), find(found, b)
    files = [file_of(e) for e in pair]
    if not all(files):
        raise ValueError("판정 대기는 기억 파일끼리만")
    for i, other in ((0, 1), (1, 0)):
        name = short(pair[other]["target"])
        set_front(files[i], {"status": "contested", "contested_with": name, "contested_why": why})
        lines = _set_mark(lines, pair[i], f"{CON}(↔ {name})")
    _save(lines)
    return f"{short(pair[0]['target'])} {CON} ↔ {short(pair[1]['target'])} — 결정 행을 올리고 정해지면 resolve"


def resolve(keep, drop):
    lines = _lines()
    entry = find(entries(lines), keep)
    path = file_of(entry)
    if path:
        set_front(path, drop=("status", "contested_with", "contested_why"))
    _save(_set_mark(lines, entry, ""))
    return supersede(drop, keep)


def _order(entry):
    m = HANDOVER.search(entry["target"])
    return f"{m[2]}{WHEN.get(m[3], 9)}"


def check():
    missing, pending, dup, seen = [], [], [], {}
    for e in entries(_lines()):
        if e["target"] in seen:
            dup.append(short(e["target"]))
        else:
            seen[e["target"]] = e

    def lack(e, why, to=None):
        missing.append({"target": e["target"], "why": why, "to": to, "hand": to is not None})

    for e in seen.values():
        path = file_of(e)
        mark = front(path) if path else {}
        if mark.get("superseded_by") and not e["mark"].startswith(SUP):
            lack(e, "머리는 뒤집힘인데 색인 표지 없음")
        if path and e["mark"].startswith(SUP) and not mark.get("superseded_by"):
            lack(e, "색인 표지는 뒤집힘인데 머리 칸 없음")
        if mark.get("status") == "contested":
            pending.append(short(e["target"]))
            other = next((x for x in seen.values() if short(x["target"]) == mark.get("contested_with")), None)
            other_path = other and file_of(other)
            if not other_path or front(other_path).get("status") != "contested" or not e["mark"].startswith(CON):
                lack(e, "판정 대기 짝·표지 빠짐")
    by_role = {}
    for e in seen.values():
        m = HANDOVER.search(e["target"])
        if m:
            by_role.setdefault(m[1], []).append(e)
    for found in by_role.values():
        top = max(found, key=_order)
        for e in found:
            if e is not top and not e["mark"]:
                lack(e, f"옛 인계서 — 새 판 {short(top['target'])}", top["target"])
    return {"missing": missing, "pending": pending, "dup": dup}


def _checked_at(path):
    day = front(path).get("verified")
    try:
        return datetime.fromisoformat(day).replace(tzinfo=worklog.KST).timestamp()
    except (TypeError, ValueError):
        return path.stat().st_mtime


def stale(n=5):
    """확인한 지 오래된 project 기억."""
    out = []
    for e in entries(_lines()):
        path = None if e["mark"] else file_of(e)
        if path and front(path).get("type") == "project":
            out.append({"name": short(path.name), "desc": front(path).get("description", ""),
                        "at": _checked_at(path), "verified": "verified" in front(path)})
    return sorted(out, key=lambda x: x["at"])[:n]


def verified(name, day=None):
    entry = find(entries(_lines()), name)
    path = file_of(entry)
    if not path:
        raise ValueError(f"확인 표지는 기억 파일만: {entry['target']}")
    day = day or worklog.kst_date()
    set_front(path, {"verified": day})
    return f"{short(entry['target'])} verified {day}"
