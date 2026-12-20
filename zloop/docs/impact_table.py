"""식별자의 생산·소비처를 git grep 으로 모아 표로."""
import posixpath
import re

from ..suite import scope

TEST = re.compile(r"(^|/)tests?/|[._]test\.|(^|/)test_")


def _grep(repo, ref, args):
    text = scope.git(repo, "grep", "-n", "-I", *args, ref, "--", ".", ":!*.md", ":!*.html", check=False)
    return [m.groups() for m in (re.match(r"[^:]+:([^:]+):(\d+):(.*)", x) for x in text.split("\n")) if m]


def _produces(word, text):
    name = re.escape(word)
    return bool(re.search(rf"\b(?:def|class|function|const|let|var)\s+{name}\b|^\s*(?:export\s+)?{name}\s*=(?![=>])", text))


def scan(repo, ids, ref="HEAD"):
    """[{file, kind: 생산|소비, lines}] — 생산 파일 먼저."""
    rows = {}
    for word in ids:
        regex = len(word) > 2 and word.startswith("/") and word.endswith("/")
        args = ["-E", "-e", word[1:-1]] if regex else ["-w", "-F", "-e", word]
        for name, number, text in _grep(repo, ref, args):
            row = rows.setdefault(name, {"file": name, "kind": "소비", "lines": set()})
            row["lines"].add(int(number))
            if not regex and _produces(word, text):
                row["kind"] = "생산"
    return [{**r, "lines": sorted(r["lines"])} for r in
            sorted(rows.values(), key=lambda r: (r["kind"] != "생산", r["file"]))]


def render(rows, ids, ref):
    out = [f"식별자: {' · '.join(ids)}", f"기준: {ref} 전수 grep(문서 뺌)", "", "| 파일 | 쓰임 | 줄 | 자리 | 처리 |",
           "|---|---|---|---|---|"]
    tests = [r for r in rows if TEST.search(r["file"])]
    for r in rows:
        if r not in tests:
            lines = "·".join(map(str, r["lines"][:6])) + ("…" if len(r["lines"]) > 6 else "")
            out.append(f"| {r['file']} | {r['kind']} | {lines} | {posixpath.dirname(r['file']) or '.'} |  |")
    if tests:
        out.append(f"| 시험 {len(tests)} 파일 | 시험 | — | 시험 |  |")
    return out


def sections(md):
    """{## 제목: 본문}."""
    parts = (p.partition("\n") for p in re.split(r"(?m)^## ", md)[1:])
    return {head.strip(): body for head, _, body in parts}


def check(md, repo=None, ref="HEAD"):
    """「영향 범위」 절의 처리 칸. repo 를 주면 다시 뽑아 빠진 파일도 봄."""
    body = sections(md).get("영향 범위", md)
    head = re.search(r"(?m)^식별자\s*[:：]\s*(.+)$", body)
    if not head:
        return ["영향 범위 — 「식별자:」 줄 없음"]
    if head[1].strip().startswith("해당 없음"):
        return [] if re.search(r"까닭\s*[:：]\s*\S", head[1]) else ["영향 범위 — 해당 없음인데 까닭 없음"]
    rows = [[c.strip() for c in x.split("|")[1:-1]] for x in body.split("\n") if x.startswith("|") and not re.match(r"\|\s*-", x)][1:]
    out = [f"영향 범위 — 「{c[0][:40]}」 처리 칸 비었음(바꿈 · 닿지 않는 까닭)" for c in rows if c and not c[-1]]
    if repo:
        listed = [c[0] for c in rows if c]
        ids = [x.strip() for x in head[1].split("·") if x.strip()]
        out += [f"영향 범위 — {r['file']}({r['kind']}) 줄 없음" for r in scan(repo, ids, ref)
                if not TEST.search(r["file"]) and r["file"] not in listed]
    return out
