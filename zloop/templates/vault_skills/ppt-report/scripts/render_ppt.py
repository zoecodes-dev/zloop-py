"""report-data JSON -> .pptx 렌더러 (v2 — 슬라이드 유형별 전용 레이아웃).

설계 원칙 (design-notes.md 근거):
- 슬라이드마다 구성이 다르다: 표지(분할 패널) / 요약(헤드라인+지표 카드) / 성과(2단 비교)
  / 진척(심볼 2단 목록) / 이슈(해결·미결 2구역) / 계획(번호 배지 목록)
- 모든 텍스트는 자동 축소(fit)로 넘침 방지, 목록은 수용량 초과 시 자동 분할
- 상태는 심볼+라벨+색 3중 병기, 장식용 액센트 바 없음

사용: python render_ppt.py --data <period.json> --out <출력.pptx>
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt, Emu

sys.path.insert(0, str(Path(__file__).resolve().parent))
import styles as S  # noqa: E402

EMU_PER_IN = 914400


# ---------- 텍스트 측정·축소 ----------

MD_BOLD = re.compile(r"\*\*(.+?)\*\*")


def strip_md(text):
    return text.replace("**", "")


def text_w_pt(text, size_pt):
    """대략적 렌더 폭(pt). 한글·전각 1.0em, 라틴·숫자 0.55em. 강조 마커는 제외."""
    w = 0.0
    for ch in strip_md(text):
        w += 1.0 if ord(ch) > 0x2E80 else 0.55
    return w * size_pt


def est_lines(text, size_pt, width_in):
    width_pt = width_in * 72 - 10
    if width_pt <= 0:
        return 99
    total = 0
    for seg in text.split("\n"):
        total += max(1, math.ceil(text_w_pt(seg, size_pt) / width_pt))
    return total


def fit(text, base_pt, width_in, max_lines, min_pt=10):
    """max_lines 안에 들어가는 최대 크기(pt) 반환."""
    size = base_pt
    while size > min_pt and est_lines(text, size, width_in) > max_lines:
        size -= 1
    return size


def check_action_title(title):
    words = len(title.split())
    if words > 15:
        print(f"[경고] 액션 타이틀 15어절 초과({words}): {title}", file=sys.stderr)
    if not re.search(r"\d", title):
        print(f"[경고] 액션 타이틀에 수치 없음: {title}", file=sys.stderr)


def warn_len(kind, text, limit):
    text = strip_md(text)
    if len(text) > limit:
        print(f"[경고] 윤문 필요 — {kind} {len(text)}자(권장 {limit}자 이하): {text[:40]}…",
              file=sys.stderr)


# ---------- 도형 헬퍼 ----------

def para(tf, first):
    return tf.paragraphs[0] if first else tf.add_paragraph()


def run(p, text, size, color=S.INK, bold=False, font=S.FONT, spc=None):
    r = p.add_run()
    r.text = text
    r.font.name = font
    r.font.size = size if isinstance(size, Emu) or hasattr(size, "emu") else Pt(size)
    r.font.color.rgb = color
    r.font.bold = bold
    if spc:  # 자간 (1/100pt 단위) — 킥커·라벨의 타이포 마감
        r._r.get_or_add_rPr().set("spc", str(spc))
    return r


def runs_md(p, text, size, color=S.INK, font=S.FONT):
    """`**단어**` 인라인 강조를 볼드 런으로 렌더. 회색 문맥의 강조는 ink 로 띄운다."""
    emph_color = S.INK if color is S.GRAY_TEXT else color
    pos = 0
    for m in MD_BOLD.finditer(text):
        if m.start() > pos:
            run(p, text[pos:m.start()], size, color=color, font=font)
        run(p, m.group(1), size, color=emph_color, bold=True, font=font)
        pos = m.end()
    if pos < len(text):
        run(p, text[pos:], size, color=color, font=font)


def textbox(slide, x, y, w, h):
    box = slide.shapes.add_textbox(x, y, w, h)
    box.text_frame.word_wrap = True
    return box.text_frame


def add_rect(slide, x, y, w, h, fill, line=None, rounded=False, radius=None):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    sp = slide.shapes.add_shape(shape_type, x, y, w, h)
    if rounded and radius is not None:
        sp.adjustments[0] = radius  # 와이드 카드의 알약형 방지 — 낮은 반경이 정돈돼 보임
    sp.fill.solid()
    sp.fill.fore_color.rgb = fill
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line
        sp.line.width = Pt(0.75)
    sp.shadow.inherit = False
    return sp


def hairline(slide, x, y, w, color=S.LINE, vertical=False, h=None):
    """구조 분리용 1px 헤어라인 (수평/수직)."""
    if vertical:
        return add_rect(slide, x, y, Pt(1), h, color)
    return add_rect(slide, x, y, w, Pt(1), color)


def badge(slide, x, y, label, d=Inches(0.34), bg=S.TEAL, fg=S.WHITE, size=13):
    """원형 번호/심볼 배지."""
    sp = slide.shapes.add_shape(MSO_SHAPE.OVAL, x, y, d, d)
    sp.fill.solid()
    sp.fill.fore_color.rgb = bg
    sp.line.fill.background()
    sp.shadow.inherit = False
    tf = sp.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run(p, label, size, color=fg, bold=True)
    return sp


def chip(slide, x, y, text, fg, bg, size=13, h=Inches(0.34)):
    """자동 폭 라운드 칩. 다음 x 좌표 반환."""
    w = Emu(int((text_w_pt(text, size) + 24) / 72 * EMU_PER_IN))
    sp = add_rect(slide, x, y, w, h, bg, rounded=True)
    tf = sp.text_frame
    tf.margin_left = tf.margin_right = Inches(0.08)
    tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run(p, text, size, color=fg, bold=True)
    return Emu(int(x) + int(w) + int(Inches(0.18)))


def clauses(text):
    """', '/'; ' 로 나열된 절 분리 — 숫자 속 쉼표(15,043)는 공백이 없어 보존."""
    return [s.strip() for s in re.split(r",\s+|;\s*", text) if s.strip()]


def mid_join(text):
    """한 줄 컨텍스트용 — 쉼표 나열을 ' · ' 구분으로."""
    return re.sub(r",\s+", " · ", text)


def dash_lines(tf, parts, size, color=S.INK, spacing=1.35, space_after=6):
    """절 목록을 teal 소형 사각 불릿 항목 줄로 렌더."""
    for j, part in enumerate(parts):
        p = para(tf, j == 0)
        p.line_spacing = spacing
        p.space_after = Pt(space_after)
        run(p, "▪  ", max(size - 3, 9), color=S.TEAL)
        runs_md(p, part, size, color=color)


def period_label(data):
    if data.get("period_type") == "range":
        r = data["date_range"]
        return f"{r['start']} ~ {r['end']}"
    return data.get("date") or ""


def chunk(items, n):
    return [items[i:i + n] for i in range(0, len(items), n)] or [[]]


class Deck:
    def __init__(self, data):
        self.data = data
        self.period = period_label(data)
        self.prs = Presentation()
        self.prs.slide_width = S.SLIDE_W
        self.prs.slide_height = S.SLIDE_H
        self.blank = self.prs.slide_layouts[6]
        self.page = 0

    # ---------- 공통 골격 ----------

    def new_slide(self, kicker=None, title=None, footer=True):
        slide = self.prs.slides.add_slide(self.blank)
        self.page += 1
        if kicker:
            tf = textbox(slide, S.MARGIN, Inches(0.42), S.CONTENT_W, Inches(0.3))
            run(para(tf, True), kicker, 12, color=S.TEAL, bold=True, spc=160)
        if title:
            size = fit(title, 28, 12.1, 2, min_pt=20)
            tf = textbox(slide, S.MARGIN, Inches(0.74), S.CONTENT_W, Inches(1.0))
            run(para(tf, True), strip_md(title), size, color=S.INK, bold=True, font=S.FONT_SERIF)
            hairline(slide, S.MARGIN, Inches(1.7), S.CONTENT_W)
        if footer:
            tf = textbox(slide, S.MARGIN, S.SLIDE_H - Inches(0.4), S.CONTENT_W, Inches(0.3))
            p = para(tf, True)
            p.alignment = PP_ALIGN.RIGHT
            # 기간 표기는 덱 전체에서 표지 한 곳만 — 푸터는 프로젝트·쪽번호만
            run(p, f"{self.data.get('project', '')}   ", 10, color=S.GRAY)
            run(p, f"{self.page:02d}", 10, color=S.TEAL, bold=True)
        return slide

    # ---------- S0 표지: 좌 텍스트 / 우 teal 지표 패널 ----------

    def add_cover(self):
        slide = self.new_slide(footer=False)
        add_rect(slide, 0, 0, S.SLIDE_W, S.SLIDE_H, S.WHITE)
        panel_w = Inches(4.4)
        panel_x = S.SLIDE_W - panel_w
        add_rect(slide, panel_x, 0, panel_w, S.SLIDE_H, S.TEAL)
        add_rect(slide, panel_x, S.SLIDE_H - Inches(1.35), panel_w, Inches(1.35), S.DEEP_TEAL)

        # 좌측: 제목부 — 제목은 기간이 아니라 이 기간의 결론 헤드라인
        bullets = self.data.get("summary_bullets") or []
        headline = bullets[0]["text"] if bullets else f"{self.data.get('project', '')} 기간 작업 보고"
        head_metric = bullets[0].get("metric") if bullets else None
        tf = textbox(slide, S.MARGIN, Inches(1.6), Inches(7.6), Inches(0.35))
        run(para(tf, True), f"{self.data.get('project', '').upper()} · 기간 작업 보고",
            14, color=S.TEAL, bold=True, spc=200)
        # 제목 줄 수에 따라 아래 요소 위치를 동적 산출 — 고정 좌표로 욱여넣지 않는다
        hsize = fit(headline, 30, 7.4, 2, min_pt=22)
        h_lines = est_lines(headline, hsize, 7.4)
        tf = textbox(slide, S.MARGIN, Inches(2.0), Inches(7.6), Inches(1.6))
        p = para(tf, True)
        p.line_spacing = 1.25
        run(p, strip_md(headline), hsize, color=S.INK, bold=True, font=S.FONT_SERIF)
        y_cur = Inches(2.0) + Emu(int(h_lines * hsize * 1.4 / 72 * EMU_PER_IN))
        if head_metric:
            # 대표 수치는 칩 대신 부제 줄 — 제목과 여백을 두고
            hlabel = bullets[0].get("metric_label") if bullets else None
            y_cur += Inches(0.22)
            tf = textbox(slide, S.MARGIN, y_cur, Inches(7.4), Inches(0.4))
            p = para(tf, True)
            if hlabel:
                run(p, f"{hlabel}  ", 14, color=S.GRAY_TEXT, bold=True)
            run(p, head_metric, 17, color=S.TEAL, bold=True, font=S.FONT_SERIF)
            y_cur += Inches(0.5)
        else:
            y_cur += Inches(0.3)
        hairline(slide, S.MARGIN, y_cur, Inches(7.2))
        y_cur += Inches(0.3)

        stats = self.data.get("stats", {})
        rows = [("커밋", f"{stats.get('commits', 0)}건"),
                ("이슈 해결", f"{stats.get('issues_resolved', 0)}건"),
                ("미결", f"{stats.get('issues_open', 0)}건")]
        if stats.get("tests"):
            rows.append(("테스트", stats["tests"]))
        y = y_cur
        for k, v in rows:
            tf = textbox(slide, S.MARGIN, y + Inches(0.05), Inches(2.2), Inches(0.4))
            run(para(tf, True), k, 12, color=S.GRAY_TEXT, bold=True, spc=120)
            tf = textbox(slide, S.MARGIN + Inches(2.2), y, Inches(3.0), Inches(0.45))
            run(para(tf, True), v, 18, color=S.INK, bold=True, font=S.FONT_SERIF)
            y += Inches(0.56)
            if (k, v) != rows[-1]:
                hairline(slide, S.MARGIN, y - Inches(0.09), Inches(5.2))

        # 기간은 메타정보 — 표지 하단에
        tf = textbox(slide, S.MARGIN, S.SLIDE_H - Inches(0.75), Inches(5.0), Inches(0.35))
        p = para(tf, True)
        run(p, "기간  ", 12, color=S.GRAY_TEXT, bold=True, spc=120)
        run(p, self.period, 12, color=S.GRAY_TEXT)

        # 우측 teal 패널: 대표 지표
        km = stats.get("key_metric")
        if km:
            tf = textbox(slide, panel_x + Inches(0.5), Inches(2.5), panel_w - Inches(1.0), Inches(0.4))
            run(para(tf, True), km["label"], 15, color=S.TINT, bold=True)
            # "5초(hard 통과)" 류 — 괄호 부가정보는 본값과 분리해 작게
            m = re.match(r"^([^(（]+)[(（](.+)[)）]\s*$", km["value"])
            main, qual = (m.group(1).strip(), m.group(2).strip()) if m else (km["value"], None)
            vsize = fit(main, 54, 3.4, 1, min_pt=28)
            tf = textbox(slide, panel_x + Inches(0.5), Inches(2.95), panel_w - Inches(1.0), Inches(1.1))
            run(para(tf, True), main, vsize, color=S.WHITE, bold=True, font=S.FONT_SERIF)
            if qual:
                hairline(slide, panel_x + Inches(0.5), Inches(4.12), Inches(1.6), color=S.DEEP_TEAL)
                tf = textbox(slide, panel_x + Inches(0.5), Inches(4.25), panel_w - Inches(1.0), Inches(0.45))
                run(para(tf, True), qual, 15, color=S.TINT, bold=True, spc=120)
        # 하단 밴드는 색 블로킹만 — 기간 표기는 좌측 제목 한 곳으로 충분

    # ---------- S1 요약: 헤드라인 + 지표 카드 그리드 ----------

    def add_summary(self):
        bullets = self.data.get("summary_bullets", [])
        if not bullets:
            return
        # 헤드라인 결론은 표지 제목으로 이동 — 이 슬라이드는 근거 지표 카드 전용
        warn_len("요약 헤드라인", bullets[0]["text"], 55)
        slide = self.new_slide("요약", "핵심 지표 요약")
        rest = bullets[1:5]
        cols = 2
        card_w = (S.CONTENT_W - Inches(0.3)) / cols
        card_h = Inches(2.15)
        top = Inches(2.2)
        for i, b in enumerate(rest):
            warn_len("요약 카드", b["text"], 42)
            cx = S.MARGIN + (card_w + Inches(0.3)) * (i % cols)
            cy = top + (card_h + Inches(0.28)) * (i // cols)
            add_rect(slide, cx, cy, card_w, card_h, S.CREAM, line=S.CREAM_LINE,
                     rounded=True, radius=0.08)
            metric = b.get("metric") or ""
            mlabel = b.get("metric_label")
            num_y = cy + Inches(0.2)
            if metric and mlabel:  # 수치가 무엇의 값인지 — 소형 라벨을 위에
                tf = textbox(slide, cx + Inches(0.32), num_y, card_w - Inches(0.64), Inches(0.3))
                run(para(tf, True), mlabel, 11, color=S.GRAY_TEXT, bold=True, spc=120)
                num_y += Inches(0.32)
            if metric:
                msize = fit(metric, 30, 5.2, 1, min_pt=18)
                tf = textbox(slide, cx + Inches(0.32), num_y, card_w - Inches(0.64), Inches(0.65))
                run(para(tf, True), metric, msize, color=S.TEAL, bold=True, font=S.FONT_SERIF)
            parts = clauses(b["text"])
            cap_y = cy + (Inches(1.25) if mlabel else Inches(0.95))
            tf = textbox(slide, cx + Inches(0.32), cap_y, card_w - Inches(0.64), Inches(0.95))
            if len(parts) > 1:
                tsize = min(fit(part, 13, 4.9, 1, min_pt=10) for part in parts[:3])
                dash_lines(tf, parts[:3], tsize, spacing=1.25, space_after=3)
            else:
                tsize = fit(b["text"], 14, 5.2, 2, min_pt=11)
                p = para(tf, True)
                p.line_spacing = 1.35
                runs_md(p, b["text"], tsize, color=S.INK)

    # ---------- S2 성과: 좌 설명 / 우 before→after 비교 패널 ----------

    def add_achievements(self):
        for idx, a in enumerate(self.data.get("achievements", []), start=1):
            check_action_title(a["title"])
            warn_len("성과 what", a["what"], 85)
            warn_len("성과 why", a["why"], 55)
            slide = self.new_slide(f"핵심 성과 {idx}", a["title"])

            # 무엇을/왜 — 라벨 독립 줄 + 블록 사이 헤어라인으로 구획
            left_w = Inches(6.4)
            y = Inches(2.35)
            tf = textbox(slide, S.MARGIN, y, left_w, Inches(0.3))
            run(para(tf, True), "무엇을", 11, color=S.TEAL, bold=True, spc=180)
            # 절(', '/'; ' 구분) 단위로 줄바꿈 — 보통 2~3개 항목
            parts = clauses(a["what"])
            wsize = min(fit(part, 15, 5.9, 2, min_pt=12) for part in parts)
            tf = textbox(slide, S.MARGIN, y + Inches(0.34), left_w, Inches(1.7))
            dash_lines(tf, parts, wsize)
            w_lines = sum(est_lines("—  " + part, wsize, 5.9) for part in parts)
            y2 = (y + Inches(0.56)
                  + Emu(int(w_lines * wsize * 1.4 / 72 * EMU_PER_IN))
                  + Emu(int((len(parts) - 1) * 6 / 72 * EMU_PER_IN)))
            hairline(slide, S.MARGIN, y2, Inches(2.2))
            tf = textbox(slide, S.MARGIN, y2 + Inches(0.18), left_w, Inches(0.3))
            run(para(tf, True), "왜", 11, color=S.TEAL, bold=True, spc=180)
            why_parts = clauses(a["why"])
            tf = textbox(slide, S.MARGIN, y2 + Inches(0.5), left_w, Inches(1.0))
            if len(why_parts) > 1:
                ysize = min(fit(part, 14, 5.9, 1, min_pt=11) for part in why_parts)
                dash_lines(tf, why_parts, ysize, color=S.GRAY_TEXT)
            else:
                p = para(tf, True)
                p.line_spacing = 1.45
                runs_md(p, a["why"], fit(a["why"], 14, 6.2, 2, min_pt=11), color=S.GRAY_TEXT)

            if a.get("commits"):
                hairline(slide, S.MARGIN, Inches(6.28), S.CONTENT_W)
                tf = textbox(slide, S.MARGIN, Inches(6.42), left_w + Inches(2), Inches(0.35))
                p = para(tf, True)
                run(p, "근거 커밋  ", 11, color=S.GRAY_TEXT, bold=True, spc=120)
                run(p, " · ".join(a["commits"][:6]), 11, color=S.GOLD, font=S.FONT_MONO)

            # 우측 비교 패널
            metrics = a.get("metrics") or []
            px = S.MARGIN + left_w + Inches(0.4)
            pw = S.SLIDE_W - px - S.MARGIN
            if metrics:
                m0 = metrics[0]
                add_rect(slide, px, Inches(2.05), pw, Inches(2.6), S.TINT,
                         rounded=True, radius=0.06)
                tf = textbox(slide, px + Inches(0.35), Inches(2.3), pw - Inches(0.7), Inches(0.4))
                run(para(tf, True), m0["label"], 14, color=S.GRAY_TEXT, bold=True)
                if m0.get("before"):
                    tf = textbox(slide, px + Inches(0.35), Inches(2.85), pw - Inches(0.7), Inches(0.45))
                    p = para(tf, True)
                    run(p, m0["before"], 16, color=S.GRAY_TEXT)
                    run(p, "  ▶", 16, color=S.TEAL, bold=True)
                asize = fit(m0["after"], 34, (pw / EMU_PER_IN) - 0.7, 2, min_pt=16)
                tf = textbox(slide, px + Inches(0.35), Inches(3.4), pw - Inches(0.7), Inches(1.1))
                run(para(tf, True), m0["after"], asize, color=S.TEAL, bold=True, font=S.FONT_SERIF)
                ry = Inches(4.9)
                for m in metrics[1:3]:
                    tf = textbox(slide, px, ry, pw, Inches(0.55))
                    p = para(tf, True)
                    run(p, f"{m['label']}  ", 12, color=S.GRAY_TEXT, bold=True)
                    seg = (f"{m['before']} ▶ " if m.get("before") else "") + m["after"]
                    run(p, seg, fit(seg, 13, (pw / EMU_PER_IN), 1, min_pt=10), color=S.INK, bold=True)
                    ry += Inches(0.5)

    # ---------- S3 진척: 상태 칩 + 심볼 2단 목록 ----------

    def add_progress(self):
        prog = self.data.get("progress") or []
        if not prog:
            return
        pages = chunk(prog, 14)
        for pi, items in enumerate(pages):
            suffix = f" ({pi + 1}/{len(pages)})" if len(pages) > 1 else ""
            done = sum(1 for p in prog if p["status"] == "done")
            slide = self.new_slide("계획 대비 진척",
                                   f"계획 {len(prog)}건 중 완료 {done}건{suffix}")
            x = S.MARGIN
            counts = {}
            for p in prog:
                counts[p["status"]] = counts.get(p["status"], 0) + 1
            for st in ("done", "partial", "blocked", "dropped"):
                if counts.get(st):
                    color, bg = S.STATUS_STYLE[st]
                    x = chip(slide, x, Inches(2.0),
                             f"{S.STATUS_SYMBOL[st]} {S.STATUS_LABEL[st]} {counts[st]}",
                             color, bg or S.TINT, size=13)

            col_w = (S.CONTENT_W - Inches(0.5)) / 2
            top = Inches(2.6)
            row_h = Inches(0.56)
            if len(items) > 7:  # 2단일 때만 세로 구분선
                hairline(slide, S.MARGIN + col_w + Inches(0.25), top + Inches(0.05),
                         None, vertical=True, h=row_h * 7 - Inches(0.15))
            for i, item in enumerate(items):
                warn_len("진척 항목", item["plan_item"], 26)
                col, rw = i // 7, i % 7
                cx = S.MARGIN + (col_w + Inches(0.5)) * col
                cy = top + row_h * rw
                st = item["status"]
                color, _ = S.STATUS_STYLE[st]
                badge(slide, cx, cy + Inches(0.03), S.STATUS_SYMBOL[st],
                      d=Inches(0.3), bg=(S.TEAL if st == "done" else S.ALERT_BG),
                      fg=(S.WHITE if st == "done" else color), size=12)
                text = item["plan_item"]
                note = item.get("note")
                tf = textbox(slide, cx + Inches(0.44), cy, col_w - Inches(0.44), row_h)
                p = para(tf, True)
                runs_md(p, text, fit(text, 14, (col_w / EMU_PER_IN) - 0.5, 1, min_pt=11), color=S.INK)
                if note and st != "done":
                    runs_md(p, f"  {mid_join(note)}", 11, color=S.GRAY_TEXT)

    # ---------- S4 이슈: 해결(좌) / 미결(우 카드) 2구역 ----------

    def add_issues(self):
        issues = self.data.get("issues") or []
        if not issues:
            return
        resolved = [i for i in issues if i["status"] == "resolved"]
        open_ = [i for i in issues if i["status"] == "open"]
        slide = self.new_slide("이슈 및 해결",
                               f"이슈 {len(issues)}건 — 해결 {len(resolved)}건, 미결 {len(open_)}건")

        # 가용 높이에서 행 간격·카드 높이를 역산 — 건수가 달라도 하단 침범·정렬 어긋남 없음
        y0 = Inches(2.55)
        bottom = S.SLIDE_H - Inches(0.55)
        avail = int(bottom) - int(y0)

        # 좌: 해결
        lw = Inches(6.7)
        chip(slide, S.MARGIN, Inches(2.0), f"✓ 해결 {len(resolved)}건", S.WHITE, S.TEAL, size=13)
        shown_res = resolved[:8]
        n_res = len(shown_res) + (1 if len(resolved) > 8 else 0)
        row_h = Emu(min(int(Inches(0.62)), avail // max(n_res, 1)))
        y = y0
        for i in shown_res:
            warn_len("이슈 증상", i["symptom"], 26)
            warn_len("이슈 조치", i["action"], 32)
            tf = textbox(slide, S.MARGIN, y, lw, row_h)
            p = para(tf, True)
            p.line_spacing = 1.2
            p.space_after = Pt(3)
            run(p, "✓ ", 13, color=S.TEAL, bold=True)
            run(p, strip_md(i["symptom"]), fit(i["symptom"], 13, 6.0, 1, min_pt=11), color=S.INK, bold=True)
            p2 = para(tf, False)
            seg = "   " + mid_join(i["action"]) + (f" — {mid_join(i['result'])}" if i.get("result") else "")
            runs_md(p2, seg, fit(seg, 12, 6.3, 1, min_pt=10), color=S.GRAY_TEXT)
            y += row_h
        if len(resolved) > 8:
            tf = textbox(slide, S.MARGIN, y, lw, Inches(0.3))
            run(para(tf, True), f"외 {len(resolved) - 8}건 — 상세는 일자별 보고", 11, color=S.GRAY_TEXT)
        left_end = int(y) + (int(Inches(0.3)) if len(resolved) > 8 else 0)

        # 우: 미결 카드
        px = S.MARGIN + lw + Inches(0.4)
        pw = S.SLIDE_W - px - S.MARGIN
        chip(slide, px, Inches(2.0), f"! 미결 {len(open_)}건", S.GOLD, S.ALERT_BG, size=13)
        shown_open = open_[:6]
        n_open = len(shown_open)
        gap = Inches(0.12)
        extra = int(Inches(0.3)) if len(open_) > 6 else 0
        card_h = Emu(min(int(Inches(0.72)),
                         (avail - extra - int(gap) * max(n_open - 1, 0)) // max(n_open, 1)))
        y = y0
        for i in shown_open:
            add_rect(slide, px, y, pw, card_h, S.ALERT_BG, line=S.ALERT_LINE,
                     rounded=True, radius=0.12)
            tf = textbox(slide, px + Inches(0.22), y + Inches(0.05), pw - Inches(0.44), card_h - Inches(0.08))
            p = para(tf, True)
            p.space_after = Pt(5)  # 강조문과 설명문 사이 숨 고르기
            run(p, strip_md(i["symptom"]), fit(i["symptom"], 12, (pw / EMU_PER_IN) - 0.6, 1, min_pt=10),
                color=S.GOLD, bold=True)
            p2 = para(tf, False)
            seg = mid_join(i["action"]) + (f" · 기한 {i['due']}" if i.get("due") else "")
            runs_md(p2, seg, fit(seg, 11, (pw / EMU_PER_IN) - 0.6, 1, min_pt=9), color=S.INK)
            y += card_h + gap
        right_end = int(y) - int(gap)
        if len(open_) > 6:
            tf = textbox(slide, px, Emu(right_end + int(Inches(0.05))), pw, Inches(0.3))
            run(para(tf, True), f"외 {len(open_) - 6}건", 11, color=S.GRAY_TEXT)
            right_end += int(Inches(0.3))

        # 세로 구분선은 양쪽 콘텐츠 중 더 긴 쪽에 맞춤
        hairline(slide, px - Inches(0.22), Inches(2.05), None, vertical=True,
                 h=Emu(max(left_end, right_end) - int(Inches(2.05))))

    # ---------- S5 계획: 번호 배지 목록 ----------

    def add_next_plans(self):
        plans = self.data.get("next_plans") or []
        if not plans:
            return
        slide = self.new_slide("다음 계획", f"차기 작업 {len(plans)}건")
        y = Inches(2.15)
        for i, n in enumerate(plans[:8], start=1):
            warn_len("계획 항목", n["item"], 32)
            badge(slide, S.MARGIN, y, str(i), d=Inches(0.36), size=13)
            tf = textbox(slide, S.MARGIN + Inches(0.55), y - Inches(0.01), Inches(8.6), Inches(0.5))
            item_text = mid_join(n["item"])
            runs_md(para(tf, True), item_text, fit(item_text, 16, 8.4, 1, min_pt=13), color=S.INK)
            if n.get("due"):
                chip(slide, Inches(9.8), y, n["due"], S.GRAY_TEXT, S.TINT, size=12, h=Inches(0.32))
            y += Inches(0.58)

    # ---------- 부록 ----------

    def add_appendix(self):
        items = self.data.get("appendix") or []
        if not items:
            return
        divider = self.new_slide(footer=False)
        add_rect(divider, 0, 0, S.SLIDE_W, S.SLIDE_H, S.INK)
        tf = textbox(divider, S.MARGIN, Inches(3.1), S.CONTENT_W, Inches(1.0))
        run(para(tf, True), "부록", 34, color=S.WHITE, bold=True, font=S.FONT_SERIF)
        tf = textbox(divider, S.MARGIN, Inches(3.95), S.CONTENT_W, Inches(0.4))
        run(para(tf, True), "근거 상세 — 코드·다이어그램·표", 14, color=S.TINT)
        for item in items:
            slide = self.new_slide("부록", item["title"])
            if item["type"] in ("code", "diagram"):
                if len(item["content"]) > 1800:
                    print(f"[경고] 부록 '{item['title']}' 1800자 초과 — 잘릴 수 있음", file=sys.stderr)
                bg = add_rect(slide, S.MARGIN, Inches(2.0), S.CONTENT_W, Inches(4.5), S.INK)
                tf = bg.text_frame
                tf.word_wrap = True
                tf.margin_left = tf.margin_right = Inches(0.25)
                tf.margin_top = tf.margin_bottom = Inches(0.2)
                tf.vertical_anchor = MSO_ANCHOR.TOP
                for i, line in enumerate(item["content"].splitlines() or [""]):
                    p = para(tf, i == 0)
                    run(p, line if line else " ", 13, color=S.TINT, font=S.FONT_MONO)
            else:
                tf = textbox(slide, S.MARGIN, Inches(2.0), S.CONTENT_W, Inches(4.5))
                for i, line in enumerate(item["content"].splitlines() or [""]):
                    p = para(tf, i == 0)
                    p.line_spacing = 1.4
                    run(p, line, 14, color=S.INK)
            if item.get("commits"):
                tf = textbox(slide, S.MARGIN, Inches(6.6), S.CONTENT_W, Inches(0.3))
                p = para(tf, True)
                run(p, "근거 커밋  ", 11, color=S.GRAY_TEXT, bold=True)
                run(p, " · ".join(item["commits"]), 11, color=S.GOLD, font=S.FONT_MONO)

    def build(self):
        self.add_cover()
        self.add_summary()
        self.add_achievements()
        self.add_progress()
        self.add_issues()
        self.add_next_plans()
        self.add_appendix()
        return self.prs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    S.check_palette(lambda m: print(m, file=sys.stderr))
    deck = Deck(data)
    prs = deck.build()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    print(f"saved: {out} ({len(prs.slides._sldIdLst)} slides)")


if __name__ == "__main__":
    main()
