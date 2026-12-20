"""설계 문서 검사: 빈 절 · 대안 · 영향 범위 · 안 닫은 물음."""
import re
from pathlib import Path

from . import impact_table

NEED = ["끝 조건", "왜", "목표 · 안 할 것 · 실패로 칠 것", "제약", "지금 상태", "뿌리 층", "같은 뿌리 자리 표", "영향 범위",
        "값 출처 사슬", "층 사다리", "선례", "고른 방법", "바꿀 곳", "짓기 전 검토", "검증"]


def sections(md):
    out = {}
    for part in re.split(r"(?m)^## ", md)[1:]:
        head, _, body = part.partition("\n")
        out[head.strip()] = body
    return out


def filled(body):
    """틀의 (안내) 줄·빈 표 머리·「없음」 홑줄만 있으면 빈 절."""
    lines = [re.sub(r"^[-*]\s*", "", x.strip()) for x in str(body or "").split("\n")]
    return any(x and not re.fullmatch(r"\(.*\)|\|[\s|:-]*\||없음|해당 없음", x) and not x.startswith("#") for x in lines)


def problems(md, path, repo=None, ref="HEAD"):
    parts = sections(md)
    out = [f"「{h}」 절이 비었음" for h in NEED if not filled(parts.get(h))]
    alternatives = [a for a in re.split(r"(?m)^### ", parts.get("대안", ""))[1:] if filled(a.partition("\n")[2])]
    if len(alternatives) < 2:
        out.append(f"대안 {len(alternatives)} — 둘 이상(### 절마다 무엇·얻는 것·잃는 것·고른/안 고른 까닭)")
    out += [f"대안 「{a.partition(chr(10))[0].strip()}」 — 고름 또는 「고르지 않은 까닭:」 없음"
            for a in alternatives if not re.search(r"고름|고르지 않은 까닭\s*:\s*\S", a)]
    body = "".join(text for head, text in parts.items() if head != "기록")
    out += [f"열린 물음 남음 「{m[:30]}」 — 답 났으면 「닫음:」, 다음 일이면 「넘김:」"
            for m in re.findall(r"(?m)^\s*-\s*열린 물음\s*[:：]\s*(.*)$", body)]
    for line in parts.get("기록", "").split("\n"):
        if re.search(r"뒤집(음|었|고|어)", line) and not re.search(r"고친 절\s*[:：]", line):
            out.append(f"기록 「{line.strip()[:30]}」 — 뒤집은 결정은 본문도 고치고 「고친 절: …」")
    if "영향 범위" in parts:
        out += impact_table.check(md, repo, ref)
    return out


def run(path, repo=None, ref="HEAD"):
    path = Path(path)
    found = problems(path.read_text(encoding="utf-8"), path, repo, ref)
    print("\n".join([f"막힘 {len(found)} — {path.name}", *(f"  · {x}" for x in found)]) if found else f"다 맞음 — {path.name}")
    return 1 if found else 0
