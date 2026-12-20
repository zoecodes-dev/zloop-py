"""기억 색인(MEMORY.md)을 주제 표로 만듦 — 손으로 늘리면 다시 불어남."""
import json
import re
from datetime import datetime, timedelta

from ..core import lock, paths, worklog
from .memory_mark import front, folder

TOPIC_DIR = "_주제"
MADE = "zloop 이 만듦"
HEAD = f"<!-- {MADE} — 손으로 고친 제목은 다음 생성 때 주제 표로 옮겨짐 · 새 기억은 파일만 쓰면 「새 기억」 칸에 뜸 -->"
RECENT_DAYS = 3
STOP = {"오너", "그리고", "근데", "이거", "저거", "그거", "지금", "우리", "해야", "있어", "없어", "하는", "해서", "같이",
        "이번", "다시", "그냥", "때문", "확인", "주세요", "해요", "있어요"}
LINK = re.compile(r"\[([^\]]+)\]\(([^)/]+\.md)\)")


def _topics_file():
    return paths.state("memory_topics.json")


def topics():
    try:
        return json.loads(_topics_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _save_topics(table):
    _topics_file().parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(_topics_file(), json.dumps(table, ensure_ascii=False, indent=1))


def tag(name, topic, always=False, title=None):
    if not (folder() / name).is_file():
        raise ValueError(f"기억 파일 없음: {name}")
    table = topics()
    table[name] = {**table.get(name, {}), "topic": topic, "always": always, **({"title": title} if title else {})}
    _save_topics(table)


def one(text, n=90):
    return re.sub(r"\s+", " ", str(text or "")).strip().strip('"')[:n]


def load():
    out = []
    for path in sorted(folder().glob("*.md")):
        if path.name != "MEMORY.md":
            mark = front(path)
            out.append({"f": path.name, "desc": mark.get("description", ""), "date": mark.get("modified", "")[:10],
                        "sup": mark.get("superseded_by", ""), "status": mark.get("status", ""),
                        "with": mark.get("contested_with", "")})
    return out


def _title(x, table):
    # 제목 안 대괄호는 링크를 깸
    text = table.get(x["f"], {}).get("title") or one(x["desc"]) or x["f"]
    return text.replace("[", "〔").replace("]", "〕")


def _line(x, table, prefix=""):
    mark = (f"⤳ 뒤집힘(→ {x['sup']}) " if x["sup"] else
            f"⚖ 판정 대기(↔ {x['with']}) " if x["status"] == "contested" else "")
    return f"- {mark}[{_title(x, table)}]({prefix}{x['f']})"


def _slug(topic):
    return re.sub(r"\s+", "_", re.sub(r"\s*·\s*", "_", topic)).replace("/", "_")


def _outside():
    """기억 폴더 밖을 가리키는 색인 줄 — 만들 때 잃지 않게 그대로 둠."""
    try:
        text = (folder() / "MEMORY.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [x for x in text.split("\n") if re.match(r"- .*\[[^\]]+\]\([^)]*/[^)]*\)", x) and f"({TOPIC_DIR}/" not in x]


def build(table=None):
    table = topics() if table is None else table
    found = sorted(load(), key=lambda x: x["date"], reverse=True)
    since = (datetime.now(worklog.KST) - timedelta(days=RECENT_DAYS)).strftime("%Y-%m-%d")
    pinned = [x for x in found if table.get(x["f"], {}).get("always") and not x["sup"]]
    fresh = [x for x in found if x["f"] not in table]
    recent = [x for x in found if x["f"] in table and x not in pinned and not x["sup"] and x["date"] >= since]
    by = {}
    for x in found:
        if x["f"] in table and x not in pinned:
            by.setdefault(table[x["f"]]["topic"], []).append(x)
    order = sorted(by, key=lambda k: len(by[k]), reverse=True)
    out = [HEAD, "", "## 늘 지킴", *(_line(x, table) for x in pinned)]
    for title, some in (("새 기억(주제 전)", fresh), (f"최근 {RECENT_DAYS} 일", recent)):
        if some:
            out += ["", f"## {title}", *(_line(x, table) for x in some)]
    out += ["", "## 주제별 — 목록을 열어 읽음", *(f"- {k} {len(by[k])} — [목록]({TOPIC_DIR}/{_slug(k)}.md)" for k in order)]
    if outside := _outside():
        out += ["", "## 밖 링크", *outside]
    files = {_slug(k): "\n".join([f"# {k} — {MADE}", "", *(_line(x, table, "../") for x in by[k])]) + "\n"
             for k in order}
    return {"index": "\n".join(out) + "\n", "files": files,
            "counts": {"always": len(pinned), "fresh": len(fresh), "topics": len(order), "all": len(found)}}


def _absorb(table):
    """다른 세션이 색인에서 고친 제목을 표로."""
    try:
        text = (folder() / "MEMORY.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        return table
    out = dict(table)
    if text.startswith(HEAD):
        for title, name in LINK.findall(text):
            if name in out:
                out[name] = {**out[name], "title": title}
    return out


def write():
    try:
        with lock.locked(paths.state("memory_index.flock"), timeout=0):
            table = topics()
            absorbed = _absorb(table)
            if absorbed != table:
                _save_topics(absorbed)
            made = build(absorbed)
            index = folder() / "MEMORY.md"
            old = index.read_text(encoding="utf-8") if index.exists() else ""
            if old and not old.startswith(HEAD):  # 손으로 쓴 색인은 한 벌 남김
                paths.state().mkdir(parents=True, exist_ok=True)
                worklog.write_atomic(paths.state("MEMORY.md.before"), old)
            target = folder() / TOPIC_DIR
            target.mkdir(exist_ok=True)
            for path in target.glob("*.md"):
                if path.stem not in made["files"] and MADE in path.read_text(encoding="utf-8").split("\n")[0]:
                    path.unlink()
            for name, text in made["files"].items():
                worklog.write_atomic(target / f"{name}.md", text)
            worklog.write_atomic(index, made["index"])
            return made["counts"]
    except TimeoutError:
        return {"skipped": "lock"}


def maybe():
    """기억이 색인보다 새로울 때만 다시 만듦(턴 끝용)."""
    index = folder() / "MEMORY.md"
    if index.exists():
        at, text = index.stat().st_mtime, index.read_text(encoding="utf-8")
        newer = any(p.stat().st_mtime > at for p in folder().glob("*.md") if p != index)
        if not newer and text.startswith(HEAD) and not re.search(r"\n- \[[^\]]+\]\([^)/]+\) — ", text):
            return None
    return write()


def check():
    made = build()
    seen = {name for _, name in LINK.findall(made["index"])}
    for text in made["files"].values():
        seen |= set(re.findall(r"\]\(\.\./([^)]+\.md)\)", text))
    return [x["f"] for x in load() if x["f"] not in seen]


def _terms(text):
    words = re.findall(r"O\d{5,7}|[A-Za-z]\w{2,}|[가-힣]{2,}", str(text))
    cut = {re.sub(r"(은|는|이|가|을|를|에|의|로|으로|도|만|과|와|에서|까지)$", "", w) for w in words}
    return {w for w in cut if len(w) >= 2 and w not in STOP}


def related(text, n=5):
    """글과 낱말이 둘 넘게 겹치는 기억."""
    want = _terms(text)
    if not want:
        return []
    table, scored = topics(), []
    for x in load():
        hay = f"{table.get(x['f'], {}).get('title', '')} {x['desc']} {x['f']}"
        score = sum(w in hay for w in want)
        if not x["sup"] and score >= 2:
            scored.append((score, x["date"], x))
    scored.sort(key=lambda s: s[:2], reverse=True)
    return [f"- {one(table.get(x['f'], {}).get('title') or x['desc'], 80)} — {x['f']}" for _, _, x in scored[:n]]
