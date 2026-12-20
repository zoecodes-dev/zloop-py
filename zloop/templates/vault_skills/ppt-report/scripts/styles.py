"""PPT 렌더 스타일 상수 — 색·폰트는 ee 볼트 디자인 소스(js-flow-viz/template.html)를 따른다.

크기·행간·대비 수치는 2026-08-25 디자인 리서치의 검증 통과 규칙 기준:
- 본문 20pt(겸용 덱 컨센서스 범위 18-24 상단), 제목 30pt(제목:본문 1.5배, KRDS 1.25-1.5 상회),
  캡션 14pt, 표 16pt(4열 광폭 표 하한 14pt), 빅넘버 콜아웃 34pt(범위 28-40)
- 한글 본문 행간 150% (KRDS 규범)
- WCAG AA 4.5:1을 텍스트 대비 하드 임계값으로 검증 (ink/cream 13.77:1, teal/cream 4.93:1 실측 통과;
  alert-line #E8C888은 흰 배경 텍스트로 부적합 → 상태는 어두운 텍스트 + 칩 배경으로 표현)
- 상태는 색 단독 전달 금지(WCAG 1.4.1) — 항상 텍스트 라벨 병기
"""
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

# 팔레트 (template.html :root 토큰)
TEAL = RGBColor(0x1A, 0x7A, 0x6E)        # --teal
DEEP_TEAL = RGBColor(0x11, 0x5C, 0x52)   # teal 어두운 층위 (표지 패널 하단 밴드 등)
TINT = RGBColor(0xEA, 0xF4, 0xF2)        # --tint
INK = RGBColor(0x0F, 0x2E, 0x2E)         # --ink
GRAY = RGBColor(0x6B, 0x80, 0x80)        # --gray (푸터 등 부수 텍스트 전용 — 흰 배경 3.9:1로 AA 미달)
GRAY_TEXT = RGBColor(0x51, 0x66, 0x66)   # 본문 보조 텍스트용 어두운 회색 (AA 통과)
LINE = RGBColor(0xD5, 0xE2, 0xE0)        # --line
CREAM = RGBColor(0xFB, 0xF9, 0xF5)       # --callout-bg
CREAM_LINE = RGBColor(0xE8, 0xDF, 0xC8)  # --callout-line
GOLD = RGBColor(0x8A, 0x5E, 0x14)        # --callout-ink
ALERT_BG = RGBColor(0xFF, 0xF3, 0xDC)    # --alert-bg
ALERT_LINE = RGBColor(0xE8, 0xC8, 0x88)  # --alert-line (배경/테두리 전용 — 텍스트 금지)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "맑은 고딕"
FONT_SERIF = "Noto Serif KR"
FONT_MONO = "Consolas"

# 16:9 슬라이드
SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN = Inches(0.6)
CONTENT_W = SLIDE_W - MARGIN * 2

# 타이틀 바
TITLE_TOP = Inches(0.45)
TITLE_H = Inches(1.05)
KICKER_SIZE = Pt(13)
TITLE_SIZE = Pt(30)
BODY_TOP = Inches(1.85)
BODY_H = Inches(4.9)

# 본문 텍스트
BODY_SIZE = Pt(20)
CAPTION_SIZE = Pt(14)
TABLE_SIZE = Pt(16)          # 기본 표 (3열 이하)
TABLE_SIZE_DENSE = Pt(14)    # 광폭 표 (4열 이슈표) — 화면 절대 하한
CODE_SIZE = Pt(13)
FOOTER_SIZE = Pt(10)
BIG_NUMBER = Pt(34)          # 표지 카드·핵심 지표 콜아웃

BODY_LINE_SPACING = 1.5      # 한글 본문 행간 150% (KRDS)

STATUS_LABEL = {
    "done": "완료",
    "partial": "부분",
    "blocked": "보류",
    "dropped": "중단",
    "resolved": "해결",
    "open": "미결",
}
# (텍스트 색, 칩 배경 — None이면 밴딩 유지)
STATUS_STYLE = {
    "done": (TEAL, None),
    "partial": (GOLD, None),
    "blocked": (GOLD, ALERT_BG),
    "dropped": (GRAY_TEXT, None),
    "resolved": (TEAL, None),
    "open": (GOLD, ALERT_BG),
}

# 상태 심볼 — 색 단독 전달 금지 보완 (라벨과 병기)
STATUS_SYMBOL = {
    "done": "✓",
    "partial": "◐",
    "blocked": "!",
    "dropped": "–",
    "resolved": "✓",
    "open": "!",
}


def _lum(c):
    def ch(v):
        v = v / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])


def contrast(a, b):
    """WCAG 대비율 (RGBColor 두 개)."""
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def check_palette(warn):
    """텍스트로 쓰이는 (전경, 배경) 쌍이 AA 4.5:1을 지키는지 검증. warn(msg) 콜백으로 경고."""
    pairs = [
        ("ink/white", INK, WHITE), ("ink/cream", INK, CREAM), ("ink/tint", INK, TINT),
        ("ink/alert_bg", INK, ALERT_BG), ("teal/white", TEAL, WHITE), ("teal/cream", TEAL, CREAM),
        ("gold/white", GOLD, WHITE), ("gold/alert_bg", GOLD, ALERT_BG),
        ("gray_text/white", GRAY_TEXT, WHITE), ("tint/ink", TINT, INK), ("white/teal", WHITE, TEAL),
    ]
    for name, fg, bg in pairs:
        r = contrast(fg, bg)
        if r < 4.5:
            warn(f"[경고] 대비 미달 {name}: {r:.2f}:1 (< 4.5:1)")
