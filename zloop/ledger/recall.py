"""옛 결정·채널 글·지시·기억을 낱말로 찾음."""
import json
import re
from pathlib import Path

from ..channel import send
from ..core import config, paths
from . import decisions, memory_mark

SOURCES = ("장부", "대장", "채널", "지시", "기억")


def _one(text, n=140):
    return re.sub(r"\s+", " ", str(text)).strip()[:n]


def _ymd(text):
    m = re.search(r"20(\d{2})-?(\d{2})-?(\d{2})", text)
    if m:
        return f"20{m[1]}{m[2]}{m[3]}"
    m = re.match(r"\(?(\d{2})-?(\d{2})\b", text)
    found = decisions.date_of(m[1] + m[2]) if m else None
    return found.strftime("%Y%m%d") if found else ""


def _doc(src, key, date, head, text, **more):
    return {"src": src, "id": key, "date": date, "head": head, "text": text, **more}


def _ledger():
    found = decisions.all_rows()
    marks = [decisions.keys(f"{r['what']} {r['why']}") for r in found]
    out = []
    for i, r in enumerate(found):
        flipped = r["st"].startswith("⤳ 뒤집힘")
        later = next((found[j] for j in range(i + 1, len(found)) if marks[i] & marks[j]), None)
        tail = f" · 뒤 결정 → 장부 {later['n']}" if later and not flipped else ""
        head = f"{'⤳ ' if flipped else ''}{_one(r['what'], 90)} — {_one(r['st'], 50)}{tail}"
        out.append(_doc("장부", str(r["n"]), _ymd(r["d"]), head, f"{r['what']} {r['why']} {r['st']}"))
    return out


def _daejang():
    main = config.places().get("main")
    path = Path(main).expanduser() / "점검대장.md" if main else None
    if not path or not path.exists():
        return []  # 대장을 안 쓰는 곳
    out, section = [], ""
    for i, line in enumerate(path.read_text(encoding="utf-8").split("\n")):
        if line.startswith("## "):
            section = line[3:20]
        if line.strip() and not line.startswith("#"):
            body = re.sub(r"^[-|]\s*", "", line)
            out.append(_doc("대장", str(i + 1), _ymd(body), f"[{section}] {_one(body)}", line))
    return out


def _channel():
    # shortcut: 매번 통째로 읽음. /mnt/c 에서 느려지면 고친 시각 캐시
    out = []
    for path in sorted((send.root() / send.FOLDER).rglob("*.md"), key=lambda p: p.name):
        m = re.match(r"([^_]+)_(\d{8})_(\d+)_(.*)\.md$", path.name)
        head = f"{m[1]} {_one(m[4].replace('_', ' '))}" if m else path.stem
        text = path.read_text(encoding="utf-8", errors="replace")
        out.append(_doc("채널", m[3] if m else path.name, m[2] if m else "", head, f"{path.name}\n{text}",
                        file=path.name))
    return out


def _orders():
    try:
        lines = paths.state("orders.jsonl").read_text(encoding="utf-8").split("\n")
    except FileNotFoundError:
        return []
    by = {}
    for line in lines:
        try:
            rec = json.loads(line)
            by.setdefault(rec["id"], []).append(rec)
        except (ValueError, KeyError, TypeError):
            continue
    out = []
    for key, recs in by.items():
        first = next((r for r in recs if r.get("kind") == "add"), recs[0])
        head = f"{first.get('who', '')} {_one(first.get('text', ''), 100)} — 마지막 {recs[-1].get('kind')}"
        out.append(_doc("지시", key, _ymd(first.get("ts", "")), head,
                        "\n".join(json.dumps(r, ensure_ascii=False) for r in recs), recs=recs))
    return out


def _memory():
    """색인에 없는 기억도 찾게 파일을 직접 읽음."""
    out = []
    for e in memory_mark.entries(memory_mark._lines()):
        path = memory_mark.file_of(e)
        body = path.read_text(encoding="utf-8") if path else ""
        title = e["title"] if e["i"] is not None else (memory_mark.front(path).get("description") or e["title"])
        head = _one(f"{e['mark']} {title}", 130)
        out.append(_doc("기억", Path(e["target"]).name, _ymd(Path(e["target"]).name), head,
                        f"{title} {e['target']}\n{body}", path=str(path) if path else None))
    return out


LOAD = {"장부": _ledger, "대장": _daejang, "채널": _channel, "지시": _orders, "기억": _memory}


def search(terms, sources=SOURCES, since=""):
    """낱말이 모두 든 것, 새 날짜 먼저. 못 읽은 출처는 error 줄로."""
    wanted = [t.lower() for t in terms]
    floor = _ymd(since) if since else ""
    found = []
    for src in sources:
        try:
            docs = LOAD[src]()
        except (OSError, ValueError) as e:
            found.append(_doc(src, "-", "", f"못 읽음: {e}", "", error=True))
            continue
        found += [d for d in docs if all(t in d["text"].lower() for t in wanted)
                  and (not floor or not d["date"] or d["date"] >= floor)]
    return sorted(found, key=lambda d: d["date"], reverse=True)


def _parse(key):
    m = re.fullmatch(f"({'|'.join(SOURCES)}):(.+)", key or "")
    if not m:
        raise ValueError(f"id 모양: 장부:854 · 채널:11502 · 지시:O600050 · 기억:<파일> — 받은 것 {key}")
    return m[1], m[2]


def around(key):
    src, ident = _parse(key)
    docs = LOAD[src]()
    if src == "채널":
        return [d for d in docs if d["id"] == ident or f"_{ident}_" in d["file"]]
    if src == "지시":
        doc = next((d for d in docs if d["id"] == ident), None)
        return [_doc(src, ident, _ymd(r.get("ts", "")),
                     f"{r.get('kind')} {_one({k: v for k, v in r.items() if k not in ('ts', 'kind', 'id')}, 160)}", "")
                for r in (doc["recs"] if doc else [])]
    i = next((i for i, d in enumerate(docs) if d["id"] == ident), None)
    if i is None:
        raise ValueError(f"{key} 없음")
    return docs[max(0, i - 3):i + 4]


def show(key):
    src, ident = _parse(key)
    docs = [d for d in LOAD[src]() if d["id"] == ident]
    if not docs:
        raise ValueError(f"{key} 없음")
    if src == "장부":
        return decisions.show(ident)
    return "\n---\n".join(d["text"] for d in docs)


def line(d):
    return f"{d['src']}:{d['id']}  {d['date'] or '--------'}  {d['head']}"
