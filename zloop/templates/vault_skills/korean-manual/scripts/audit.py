#!/usr/bin/env python3
"""한국어 매뉴얼 배포 전 전수 검사.

문체 흔적, 용어 편차, 구조 정합, 링크, HTML/CSS 무결성, 이미지 배율을 한 번에 본다.
사람이 반복해서 놓치는 것들 — 절을 옮긴 뒤 깨진 참조, 여러 줄 CSS를 반쪽만 지워
생긴 고아 라인, 양자화로 죽은 강조색 — 을 잡는 것이 목적이다.

사용:
    python3 audit.py 문서.html
    python3 audit.py 문서.md
    python3 audit.py 문서.html --fix-commas     # 안전한 연결어미 쉼표만 자동 제거
"""
from __future__ import annotations
import argparse, base64, io, re, sys
from html.parser import HTMLParser

RESET, BOLD, RED, YEL, GRN, DIM = "\033[0m", "\033[1m", "\033[31m", "\033[33m", "\033[32m", "\033[2m"


def head(t):  print(f"\n{BOLD}{t}{RESET}")
def bad(t):   print(f"  {RED}✗{RESET} {t}")
def warn(t):  print(f"  {YEL}!{RESET} {t}")
def ok(t):    print(f"  {GRN}✓{RESET} {t}")
def note(t):  print(f"    {DIM}{t}{RESET}")


# ─────────────────────────────────────────── 본문 추출

def visible_text(src: str, is_html: bool) -> str:
    """사용자에게 보이는 산문만 남긴다. 코드 블록과 base64는 검사 대상이 아니다."""
    if not is_html:
        t = re.sub(r"```.*?```", " ", src, flags=re.S)
        t = re.sub(r"`[^`]*`", " ", t)
        return re.sub(r"\s+", " ", t)
    body = src.split("</style>")[-1]
    body = re.sub(r'src="data:[^"]+"', "", body)
    body = re.sub(r"<pre>.*?</pre>", " ", body, flags=re.S)
    body = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", body)


# ─────────────────────────────────────────── 문체

TELLS = [
    ("줄표(— –)",          r"[—–]",                                   "S1", "마침표·콜론·괄호로 교체"),
    ("곡선 따옴표",         r"[“”]",                                   "S3", "곧은 따옴표로"),
    ("이중피동",            r"(되어지|보여진|여겨진|지게 된)",           "S1", "능동으로"),
    ("가지다 직역",         r"(의미|중요성|영향력|가치)[을를]\s*가",      "S1", "'있다'·동사로 풀기"),
    ("결산 피벗",           r"(결론적으로|요약하면|정리하면|이를 통해)",   "S1", "삭제하거나 구체 결론으로"),
    ("hype 어휘",          r"(다채로운|풍부한|진정한|혁신적|획기적|압도적|자리매김|선사)", "S1", "구체 사실로"),
    ("챗봇 잔재",           r"(좋은 질문|도움이 되었으면|아래는 .{0,12}입니다)", "S1", "삭제"),
    ("~것입니다 결말",      r"것입니다\.",                              "S2", "'~상태입니다' 등 평서형"),
    ("~을 통해",           r"[을를] 통해",                             "S2", "조사·동사로 녹이기"),
    ("~들 남발",           r"(많은|여러|다양한)\s*[가-힣]+들[이을은는]",  "S2", "복수 접미사 제거"),
    ("설교조",             r"(것이 중요합니다|필요가 있습니다|명심)",     "S2", "구체 지시로"),
    ("권유형 종결",         r"(하세요|보세요|주세요)\.",                 "S2", "'~합니다' 평서형으로"),
]

CASUAL = {
    "깔려": "설치되어", "깔린": "설치된", "깔았": "설치했", "깔아": "설치해",
    "쳐서": "입력해", "치면": "입력하면", "찍어": "출력해",
    "갈아 끼": "교체", "빼 두": "제외", "돌려": "실행해", "되살리": "복구하",
    "지목": "지정", "콕 집어": "지정해", "그냥 ": "", "쭉 ": "모두 ",
    "방아쇠": "전환 조건", "왔다 갔다": "반복 전환",
}

CONNECTIVE_COMMA = re.compile(r"([가-힣])(고|며|지만|면서|아서|어서),")


def check_tone(text: str) -> int:
    head("문체")
    issues = 0
    for name, pat, sev, fix in TELLS:
        hits = re.findall(pat, text)
        if hits:
            issues += 1
            (bad if sev == "S1" else warn)(f"{name} {len(hits)}건 [{sev}] → {fix}")
            for m in list(re.finditer(pat, text))[:3]:
                s = max(0, m.start() - 24)
                note("…" + text[s:m.end() + 20].strip() + "…")
    cas = [(k, v) for k, v in CASUAL.items() if k in text]
    if cas:
        issues += 1
        warn(f"구어체 어휘 {len(cas)}종")
        for k, v in cas[:6]:
            note(f"{k} → {v}" if v else f"{k} → (삭제)")
    cc = CONNECTIVE_COMMA.findall(text)
    if len(cc) >= 6:
        issues += 1
        bad(f"연결어미 뒤 쉼표 {len(cc)}건 [S1] → 대부분 쉼표만 삭제")
        note("뒤 절에 이미 쉼표가 있거나 두 어절이 붙어 읽히는 자리는 남긴다")
    elif cc:
        ok(f"연결어미 뒤 쉼표 {len(cc)}건 (6건 미만, 정상 범위)")
    if not issues:
        ok("문체 흔적 없음")
    return issues


def check_register(text: str) -> None:
    head("문체 일관성")
    endings = {e: len(re.findall(e, text)) for e in
               ("합니다", "됩니다", "입니다", "있습니다", "하십시오", "하세요", "해요")}
    total = sum(endings.values()) or 1
    print("  " + "  ".join(f"{k} {v}" for k, v in endings.items() if v))
    if endings["하세요"] + endings["해요"] > total * 0.05:
        warn("권유형 종결이 섞여 있다. 지시 문서는 '~합니다'로 통일한다")
    if endings["하십시오"] > 5:
        warn("'~하십시오'가 잦다. 되돌릴 수 없는 경고 자리에만 쓰면 그 자리가 눈에 띈다")


TERM_PAIRS = [("사용률", "사용량"), ("기준치", "임계치"), ("슬롯", "칸"),
              ("시트", "좌석"), ("전환", "바꾸기"), ("확인", "조회")]


def check_terms(text: str) -> None:
    head("용어 편차")
    found = False
    for a, b in TERM_PAIRS:
        na, nb = text.count(a), text.count(b)
        if na and nb:
            found = True
            warn(f"{a} {na}건 / {b} {nb}건 — 규칙을 정하고 통일한다")
    if not found:
        ok("혼용 없음")


def check_demonstratives(text: str) -> None:
    head("지시어")
    hits = [m.group(0).strip() for m in
            re.finditer(r".{0,18}(?<![가-힣])이 (버튼|주소|명령|값|계정|파일|링크)[^가-힣]", text)]
    if hits:
        warn(f"'이 + 명사' {len(hits)}건 — 앞서 특정한 대상이면 '해당'이 보고 문체에 맞는다")
        for h in hits[:4]:
            note("…" + h + "…")
    else:
        ok("문제 없음")


# ─────────────────────────────────────────── 구조

def check_structure(src: str, is_html: bool) -> int:
    head("구조")
    issues = 0
    if is_html:
        secs = re.findall(r'<section id="(s\d+)"', src)
        if secs:
            nums = [int(s[1:]) for s in secs]
            if nums != list(range(1, len(nums) + 1)) and nums != list(range(0, len(nums))):
                issues += 1
                bad(f"절 id가 연속되지 않는다: {secs}")
            else:
                ok(f"절 {len(secs)}개, id 연속")
        ids = set(re.findall(r'id="([^"]+)"', src))
        links = set(re.findall(r'href="#([^"]+)"', src))
        dead = links - ids
        if dead:
            issues += 1
            bad(f"끊어진 내부 링크: {sorted(dead)}")
        elif links:
            ok(f"내부 링크 {len(links)}개 모두 유효")
        figs = len(re.findall(r"<figure", src))
        if figs:
            ok(f"그림 {figs}개")
    text = visible_text(src, is_html)
    for m in re.finditer(r"(\d+)장", text):
        pass
    refs = sorted({int(x) for x in re.findall(r"(\d+)장", text)})
    if refs and is_html:
        secs = re.findall(r'<section id="s(\d+)"', src)
        if secs:
            top = max(int(s) for s in secs)
            over = [r for r in refs if r > top]
            if over:
                issues += 1
                bad(f"존재하지 않는 장을 참조한다: {over}장 (마지막 절 {top})")
            else:
                ok(f"장 참조 {refs} 모두 유효")
    q = re.findall(r"<h[23]>([^<]*[가?])</h[23]>", src) if is_html else re.findall(r"^#{2,3} (.*[가?])$", src, re.M)
    q = [x for x in q if x.rstrip().endswith(("?", "가요", "나요", "까요"))]
    if q:
        issues += 1
        warn(f"의문형 제목 {len(q)}건 → 명사형으로")
        for x in q[:4]:
            note(x)
    return issues


# ─────────────────────────────────────────── HTML / CSS

class TagCheck(HTMLParser):
    VOID = {"meta", "img", "br", "link", "input", "hr", "source", "col"}

    def __init__(self):
        super().__init__()
        self.stack, self.err = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.err.append((tag, list(self.stack[-3:])))
        else:
            self.stack.pop()


def check_html(src: str) -> int:
    head("HTML / CSS 무결성")
    issues = 0
    p = TagCheck()
    p.feed(src)
    if p.stack or p.err:
        issues += 1
        bad(f"태그 짝 불일치 — 닫히지 않음 {p.stack}, 어긋남 {p.err[:3]}")
    else:
        ok("태그 짝 정상")

    if "</style>" in src:
        css = src.split("</style>")[0]
        depth, neg = 0, []
        for i, line in enumerate(css.split("\n"), 1):
            depth += line.count("{") - line.count("}")
            if depth < 0:
                neg.append((i, line.strip()[:60]))
                depth = 0
        if css.count("{") != css.count("}") or neg:
            issues += 1
            bad("CSS 중괄호 불균형 — 여러 줄 규칙을 반쪽만 지운 흔적일 수 있다")
            for i, l in neg[:3]:
                note(f"L{i}: {l}")
        else:
            ok("CSS 중괄호 균형")

        body = src.split("</style>")[-1]
        used = {c for m in re.finditer(r'class="([^"]+)"', body) for c in m.group(1).split()}
        defined = set(re.findall(r"\.([a-zA-Z][\w-]*)", css))
        undef, dead = sorted(used - defined), sorted(defined - used)
        if undef:
            issues += 1
            bad(f"CSS에 없는 클래스: {undef}")
        if dead:
            warn(f"쓰지 않는 스타일: {dead}")
        if not undef and not dead:
            ok("클래스 정합")

        for esc in re.findall(r"content:[^;}]*\\[0-9a-fA-F]{4}", css):
            issues += 1
            bad(f"content에 유니코드 이스케이프 — 파일에 쓰이며 깨질 수 있다. margin으로 간격을 준다")
            note(esc.strip())

        if "@media print" not in css:
            warn("인쇄 규칙(@media print)이 없다")
        elif "size:A4" not in css.replace(" ", ""):
            warn("@page에 용지 크기가 없다 — 지정하지 않으면 Letter로 떨어진다")

    ctrl = {hex(ord(c)) for c in src if ord(c) < 32 and c not in "\n\t"}
    if ctrl:
        issues += 1
        bad(f"제어문자 포함: {ctrl}")
    return issues


# ─────────────────────────────────────────── 이미지

def check_images(src: str, content_width: int = 780) -> int:
    head("이미지")
    imgs = re.findall(r'<img src="data:image/png;base64,([^"]+)"([^>]*)>', src)
    if not imgs:
        ok("포함된 이미지 없음")
        return 0
    try:
        from PIL import Image
    except ImportError:
        warn("Pillow가 없어 이미지 검사를 건너뛴다 (uv run --with Pillow python3 audit.py …)")
        return 0
    issues, scales = 0, []
    for i, (b64, attrs) in enumerate(imgs, 1):
        raw = base64.b64decode(b64)
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        px = im.load()
        red = sum(1 for y in range(im.height) for x in range(im.width)
                  if px[x, y][0] > 170 and px[x, y][1] < 90 and px[x, y][2] < 90)
        dull = sum(1 for y in range(im.height) for x in range(im.width)
                   if 120 < px[x, y][0] < 170 and px[x, y][1] < 80 and px[x, y][2] < 80)
        sc = min(content_width / im.width, 1.0)
        scales.append(sc)
        alt = re.search(r'alt="([^"]*)"', attrs)
        flags = []
        if sc < 0.85:
            flags.append(f"표시 배율 {sc:.2f} — 본문 폭 이하로 미리 줄이면 선명해진다")
        if dull > 80 and red < 50:
            flags.append("강조색이 탁하다 — 양자화로 빨강이 죽었을 수 있다(96색 이상 또는 박스 나중에)")
        if not alt or not alt.group(1).strip():
            flags.append("alt 없음")
        if flags:
            issues += 1
            warn(f"그림{i} {im.width}x{im.height}")
            for f in flags:
                note(f)
        else:
            ok(f"그림{i} {im.width}x{im.height} 배율 {sc:.2f} 강조색 {red}px")
    if scales and max(scales) - min(scales) > 0.25:
        issues += 1
        warn(f"그림 간 표시 배율 편차가 크다 ({min(scales):.2f}~{max(scales):.2f}) — 글자 크기가 제각각으로 보인다")
    return issues


def check_sensitive(src: str) -> None:
    head("민감정보 (본문)")
    pats = [("토큰/키", r"(sk-[a-zA-Z0-9-]{12,}|[A-Za-z0-9_-]{22,}==?)"),
            ("초대 링크", r"/join/[A-Za-z0-9#_-]{10,}"),
            ("세션 ID", r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")]
    text = visible_text(src, "</style>" in src)
    found = False
    for name, p in pats:
        hits = re.findall(p, text)
        if hits:
            found = True
            bad(f"{name} {len(hits)}건 — 유효한 값이면 재발급이 필요하다")
            note(str(hits[0])[:60])
    if not found:
        ok("본문에 없음")
    note("스크린샷 안의 값은 이 검사에 걸리지 않는다. 확대해서 직접 확인한다")


# ─────────────────────────────────────────── 자동 수정

def fix_commas(src: str) -> tuple[str, int]:
    """안전한 연결어미 쉼표만 지운다. 판단이 필요한 자리는 건드리지 않는다."""
    n = 0

    def repl(m):
        nonlocal n
        tail = src[m.end():m.end() + 60]
        # 뒤 절에 쉼표가 또 있으면 절 경계 표시가 필요하므로 남긴다
        if "," in tail[:40]:
            return m.group(0)
        n += 1
        return m.group(1) + m.group(2) + " "

    out = CONNECTIVE_COMMA.sub(lambda m: repl(m), src)
    return re.sub(r"  +", " ", out), n


# ─────────────────────────────────────────── 진입점

def main() -> int:
    ap = argparse.ArgumentParser(description="한국어 매뉴얼 배포 전 전수 검사")
    ap.add_argument("path")
    ap.add_argument("--fix-commas", action="store_true", help="안전한 연결어미 쉼표만 자동 제거")
    ap.add_argument("--width", type=int, default=780, help="본문 폭(px), 이미지 배율 판정 기준")
    a = ap.parse_args()

    src = open(a.path, encoding="utf-8").read()
    is_html = "</style>" in src or "<html" in src.lower()
    text = visible_text(src, is_html)

    print(f"{BOLD}검사 대상{RESET} {a.path}  ({'HTML' if is_html else 'Markdown'}, 산문 {len(text):,}자)")

    issues = check_tone(text)
    check_register(text)
    check_terms(text)
    check_demonstratives(text)
    issues += check_structure(src, is_html)
    if is_html:
        issues += check_html(src)
        issues += check_images(src, a.width)
    check_sensitive(src)

    if a.fix_commas:
        out, n = fix_commas(src)
        if n:
            open(a.path, "w", encoding="utf-8").write(out)
            head("자동 수정")
            ok(f"연결어미 뒤 쉼표 {n}건 제거 — 남은 것은 판단이 필요한 자리다")

    head("결과")
    if issues == 0:
        ok("지적 사항 없음")
    else:
        print(f"  {YEL}{issues}개 항목 확인 필요{RESET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
