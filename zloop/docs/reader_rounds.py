"""독자 검토 회차: 같은 자리를 다시 묻기만 하면 수렴."""
import hashlib
import json
import re
from pathlib import Path

from ..core import paths, worklog

CAP = 5


def _book(doc):
    return paths.state("reader_rounds", f"{hashlib.sha1(str(Path(doc).resolve()).encode()).hexdigest()[:12]}.json")


def _rounds(doc):
    try:
        return json.loads(_book(doc).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _where(text, quote, line):
    lines = text.split("\n")
    head = re.split(r"…|\.\.\.", quote)[0].strip()[:20]
    at = next((i for i, x in enumerate(lines) if len(head) >= 2 and head in x), line - 1 if line else -1)
    if not 0 <= at < len(lines):
        return None
    title = next((x.lstrip("# ") for x in reversed(lines[:at + 1]) if x.startswith("#")), "(머리 위)")
    cell = lines[at].split("|")[1].strip() if lines[at].lstrip().startswith("|") else ""
    return f"{title} · 표 줄 「{cell}」" if cell else title


def parse(answer):
    out = []
    for item in re.findall(r"(?m)^\s*(?:[-*]|\d+[.)])\s+(.*)$", answer):
        quote = re.search(r'[「"“]([^」"”]{2,})[」"”]', item)
        line = re.search(r"줄\s*(\d+)", item)
        if quote or line or re.match(r"\[[A-E0]\]", item):
            out.append({"quote": quote[1] if quote else "", "line": int(line[1]) if line else 0, "ask": item[:160]})
    return out


def add(doc, answer):
    rounds = _rounds(doc)
    text = Path(doc).read_text(encoding="utf-8")
    seen = {q["at"] for r in rounds for q in r if q["at"]}
    questions = parse(answer)
    said = re.search(r"물음\s*(\d+)\s*개", answer)
    if said and int(said[1]) and not questions:
        raise ValueError(f"검토자 답 「물음 {said[1]}개」 인데 물음 줄을 못 읽음 — 수렴으로 안 셈, 답 모양 확인")
    questions = [{**q, "at": _where(text, q["quote"], q["line"])} for q in questions]
    fresh = sum(q["at"] not in seen for q in questions)
    rounds.append(questions)
    _book(doc).parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(_book(doc), json.dumps(rounds, ensure_ascii=False))
    n = len(rounds)
    code, verdict = ((0, "수렴 — 새 자리 0") if not fresh else (3, f"상한 {CAP} 회 — 남은 자리를 근거 문서로") if n >= CAP
                     else (1, "계속 — 새 자리를 고치고 한 번 더"))
    return {"n": n, "fresh": fresh, "code": code,
            "line": f"회차 {n}: 물음 {len(questions)} · 새 자리 {fresh} · 되묻기 {len(questions) - fresh} → {verdict}"}


def note(doc):
    """_근거.md 에 붙일 한 줄."""
    rounds = _rounds(doc)
    if not rounds:
        raise ValueError("회차 기록 없음")
    line = f"- 독자 검토 {len(rounds)} 회: 물음 {len(rounds[0])} → {len(rounds[-1])}"
    evidence = Path(doc).with_name(f"{Path(doc).stem}_근거.md")
    before = evidence.read_text(encoding="utf-8") + "\n" if evidence.exists() else ""
    worklog.write_atomic(evidence, before + line + "\n")
    return line
