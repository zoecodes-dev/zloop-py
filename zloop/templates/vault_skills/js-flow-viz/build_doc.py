r"""HTML 산출물에 기준 CSS(와 덱은 JS까지)를 끼워 넣는다.

산출물은 CSS 를 본문에 적지 않고 자리표만 남긴다.
    <!--DOC-CSS-->        기본 컴포넌트만 (js-review, team-report)
    <!--DOC-CSS:flow-->   기본 + 다이어그램 전용 (js-flow-viz)
    <!--DOC-CSS:report--> 보고서 전용 (finding-report) — 기본을 물려받지 않는다
    <!--DOC-CSS:deck-->   덱 전용 (deck) — 팔레트가 따로라 기본을 물려받지 않는다
    <!--DOC-JS:deck-->    덱 동작 (스케일·넘김·채움률)
    <!--DOC-CSS:manual--> 사내 매뉴얼 (korean-manual) — 기본을 물려받지 않는다
    <!--DOC-JS:manual-->  매뉴얼 동작 (명령 복사 버튼)

조립한 블록에는 표식이 박히므로, 같은 파일을 다시 넘기면 갈아 끼운다.
doc-base.css 나 doc-deck.css 를 고친 뒤 전량 재조립할 때 그대로 쓴다.

사용:
    python build_doc.py <파일.html> [...]        제자리에서 조립 / 재조립
    python build_doc.py <파일.html> --out <경로>  다른 경로로 산출
    python build_doc.py --check <파일.html>       대상 여부만 확인
"""
import sys, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DECK_DIR = HERE.parent / "deck"
MANUAL_DIR = HERE.parent / "korean-manual"

# 자리표 종류별 CSS 원본. 덱은 doc-base.css 를 물려받지 않는다 — 팔레트가 다른 언어다.
CSS_SRC = {
    "": [HERE / "doc-base.css"],
    "flow": [HERE / "doc-base.css", HERE / "doc-flow.css"],
    "report": [HERE / "doc-report.css"],
    "deck": [DECK_DIR / "doc-deck.css"],
    "manual": [MANUAL_DIR / "doc-manual.css"],
}
JS_SRC = {
    "deck": [DECK_DIR / "deck.js"],
    "manual": [MANUAL_DIR / "manual.js"],
}

STAMP = "/* built by build_doc.py - 고치려면 원본 css 를 고치고 다시 조립한다 */"
STAMP_JS = "// built by build_doc.py - 고치려면 원본 js 를 고치고 다시 조립한다"
# 표식 문구를 바꾸기 전에 조립된 산출물이 남아 있다. 재조립 대상에서 빠지면 안 되므로
# 옛 문구도 알아본다. 새로 조립할 때는 위의 STAMP 를 쓴다.
STAMP_OLD = "/* built by build_doc.py - 고치려면 doc-base.css 를 고치고 다시 조립한다 */"
# 끝 표식으로 재조립 때 어느 종류였는지 알아본다
END = {k: ("/* end %s */" % k if k else "/* end */") for k in CSS_SRC}
END_JS = {k: "// end %s" % k for k in JS_SRC}

# CSS 와 JS 자리표를 한 정규식으로 함께 훑는다. re.sub 는 끼워 넣은 내용을 다시 훑지
# 않으므로, 원본 css/js 주석에 자리표 문자열이 적혀 있어도 그게 또 채워지지 않는다.
MARK = re.compile(
    r"[ \t]*<!--DOC-(?:CSS(?::(?P<css>flow|deck|report|manual))?|JS:(?P<js>deck|manual))-->[ \t]*\n?")
BUILT = re.compile(
    r"[ \t]*(?:<style>\s*(?:" + re.escape(STAMP) + r"|" + re.escape(STAMP_OLD) + r").*?</style>"
    r"|<script>\s*" + re.escape(STAMP_JS) + r".*?</script>)[ \t]*\n?", re.S)


def read(paths):
    return "\n\n".join(p.read_text(encoding="utf-8").rstrip() for p in paths)


def css(kind):
    return "<style>\n" + STAMP + "\n" + read(CSS_SRC[kind]) + "\n" + END[kind] + "\n</style>\n"


def js(kind):
    return "<script>\n" + STAMP_JS + "\n" + read(JS_SRC[kind]) + "\n" + END_JS[kind] + "\n</script>\n"


def kind_of(block, ends):
    """이미 조립된 블록 안의 끝 표식으로 종류를 되찾는다."""
    for k, mark in ends.items():
        if k and mark in block:
            return k
    return ""


def build(text):
    """자리표가 있으면 채우고, 이미 조립된 블록이면 갈아 끼운다."""
    n = 0

    def fill(m):
        nonlocal n
        n += 1
        return js(m.group("js")) if m.group("js") else css(m.group("css") or "")

    def refill(m):
        nonlocal n
        n += 1
        block = m.group(0)
        if block.lstrip().startswith("<script>"):
            return js(kind_of(block, END_JS) or "deck")
        return css(kind_of(block, END))

    text = MARK.sub(fill, text)
    if not n:
        text = BUILT.sub(refill, text)
    return (text, n) if n else (None, 0)


def main(argv):
    check = "--check" in argv
    argv = [a for a in argv if a != "--check"]
    out = None
    if "--out" in argv:
        i = argv.index("--out")
        out = Path(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    if not argv:
        print(__doc__)
        return 2
    rc = 0
    for name in argv:
        src = Path(name)
        text = src.read_text(encoding="utf-8")
        built, n = build(text)
        if not n:
            has = "<style>" in text
            print(f"{src.name}: 대상 아님" + (" - 손으로 쓴 CSS 가 본문에 박혀 있음" if has else ""))
            rc = 1
            continue
        if check:
            print(f"{src.name}: 조립 대상 {n}곳")
            continue
        (out or src).write_text(built, encoding="utf-8")
        print(f"{src.name}: {n}곳 조립")
    return rc


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
