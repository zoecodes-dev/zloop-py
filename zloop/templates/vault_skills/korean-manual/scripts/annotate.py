#!/usr/bin/env python3
"""매뉴얼용 스크린샷 주석·마스킹·배율 정규화.

눈대중으로 박스를 그리면 대상에서 어긋나고, 문서에 넣을 때 그림마다 배율이 달라
글자 크기가 제각각으로 보인다. 이 스크립트는 대상 픽셀을 실제로 측정해 정중앙에
박스를 그리고, 표시 배율을 맞추고, 강조색이 양자화로 죽지 않게 저장한다.

Pillow가 필요하다:
    uv run --with Pillow --python 3.13 python3 annotate.py …

사용 예:

    # 대상 영역 자동 탐지 후 정중앙 박스
    annotate.py in.png out.png --box 440,120,620,180

    # 행 전체가 클릭 영역인 메뉴 항목 (가로는 화면 폭, 세로만 글자 중심)
    annotate.py in.png out.png --box 16,174,120,193 --full-width

    # 민감 영역 가리기 + 박스
    annotate.py in.png out.png --mask 280,304,552,342 --box 1138,316,1151,329

    # 잘라내고 배율 맞추기
    annotate.py in.png out.png --crop 0,0,700,205 --target-text 15 --max-width 780

    # 측정만 (좌표 잡을 때)
    annotate.py in.png --inspect
"""
from __future__ import annotations
import argparse, sys

try:
    from PIL import Image, ImageDraw
except ImportError:
    sys.exit("Pillow가 필요하다:  uv run --with Pillow --python 3.13 python3 annotate.py …")

RED = (224, 49, 49)
STROKE = 3
MASK_DOT = (112, 112, 112)


def parse_box(s: str) -> tuple[int, int, int, int]:
    v = [int(x) for x in s.split(",")]
    if len(v) != 4:
        raise argparse.ArgumentTypeError("x0,y0,x1,y1 형식이어야 한다")
    return tuple(v)


def bg_of(im: Image.Image) -> tuple[int, int, int]:
    """가장 넓은 면적을 차지한 색을 배경으로 본다.

    모서리 픽셀을 찍는 방법은 그 자리가 그림자나 패널 안쪽이면 빗나가고,
    그러면 화면 전체가 '배경과 다른 픽셀'로 잡혀 줄 구분이 무너진다.
    """
    small = im.resize((min(im.width, 200), min(im.height, 200)))
    return max(small.convert("RGB").getcolors(40000), key=lambda c: c[0])[1]


def content_bbox(im: Image.Image, region, thr=55):
    """region 안에서 배경과 다른 픽셀의 경계상자. 눈대중 좌표를 실제 대상에 맞춘다."""
    x0, y0, x1, y1 = region
    px, bg = im.load(), bg_of(im.crop((max(x0 - 2, 0), max(y0 - 2, 0),
                                       min(x1 + 2, im.width), min(y1 + 2, im.height))))
    xs, ys = [], []
    for y in range(max(y0, 0), min(y1, im.height)):
        for x in range(max(x0, 0), min(x1, im.width)):
            if sum(abs(a - b) for a, b in zip(px[x, y], bg)) > thr:
                xs.append(x); ys.append(y)
    if not xs:
        return region
    return min(xs), min(ys), max(xs), max(ys)


def text_height(im: Image.Image, thr=55) -> int:
    """글자 줄 높이의 중앙값. 그림 간 표시 크기를 맞추는 기준이 된다."""
    px, bg, w, h = im.load(), bg_of(im), im.width, im.height
    rows = [y for y in range(h)
            if sum(1 for x in range(w) if sum(abs(a - b) for a, b in zip(px[x, y], bg)) > thr) > 2]
    if not rows:
        return 15
    runs, cur = [], [rows[0]]
    for y in rows[1:]:
        (cur.append(y) if y - cur[-1] <= 2 else (runs.append(len(cur)), cur.clear(), cur.append(y)))
    runs.append(len(cur))
    runs = [r for r in runs if 6 <= r <= 40]
    return sorted(runs)[len(runs) // 2] if runs else 15


def draw_box(im: Image.Image, target, pad=(9, 6), radius=6, full_width=False):
    """대상 중심에 박스를 그린다. 중심이 어긋나면 어디를 누르라는 건지 흐려진다."""
    x0, y0, x1, y1 = target
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hh = (y1 - y0) / 2 + pad[1]
    if full_width:
        bx0, bx1 = 2, im.width - 3
    else:
        hw = (x1 - x0) / 2 + pad[0]
        bx0, bx1 = max(round(cx - hw), 1), min(round(cx + hw), im.width - 2)
    box = (bx0, round(cy - hh), bx1, round(cy + hh))
    ImageDraw.Draw(im).rounded_rectangle(box, radius=radius, outline=RED, width=STROKE)
    return box


def mask(im: Image.Image, region, dots=True):
    """값을 가린다. 정보를 빼는 것이라 화면 위조와 다르다."""
    x0, y0, x1, y1 = region
    d = ImageDraw.Draw(im)
    fill = im.load()[min(x1 + 40, im.width - 1), (y0 + y1) // 2]
    d.rectangle(region, fill=fill)
    if dots:
        cy = (y0 + y1) // 2
        x = x0 + 12
        while x < x1 - 10:
            d.ellipse((x, cy - 3, x + 5, cy + 2), fill=MASK_DOT)
            x += 11


def save(im: Image.Image, path: str, colors=96):
    """MAXCOVERAGE로 양자화한다.

    기본값인 MEDIANCUT은 색 부피 기준으로 팔레트를 나눠서, 면적이 작은
    빨간 테두리를 통째로 밀어낸다. 박스가 탁한 벽돌색이 되거나 아예 사라진다.
    MAXCOVERAGE는 넓게 퍼진 색을 고르므로 소수의 강조색이 살아남고,
    같은 색 수에서 파일도 오히려 작아진다.
    """
    im.convert("RGB").quantize(colors=colors, method=Image.MAXCOVERAGE).save(path, optimize=True)


def verify_red(path: str) -> int:
    im = Image.open(path).convert("RGB")
    px = im.load()
    return sum(1 for y in range(im.height) for x in range(im.width)
               if px[x, y][0] > 170 and px[x, y][1] < 90 and px[x, y][2] < 90)


def inspect(path: str):
    """좌표를 잡기 전에 구조를 본다."""
    im = Image.open(path).convert("RGB")
    px, bg, w, h = im.load(), bg_of(im), im.width, im.height
    print(f"크기 {w}x{h}   배경 {bg}   글자 높이 {text_height(im)}px")
    rows = [y for y in range(h)
            if sum(1 for x in range(w) if sum(abs(a - b) for a, b in zip(px[x, y], bg)) > 55) > 2]
    if not rows:
        return
    groups, cur = [], [rows[0]]
    for y in rows[1:]:
        (cur.append(y) if y - cur[-1] <= 3 else (groups.append((cur[0], cur[-1])), cur.clear(), cur.append(y)))
    groups.append((cur[0], cur[-1]))
    print(f"\n텍스트 줄 {len(groups)}개")
    for i, (a, b) in enumerate(groups):
        cols = [x for x in range(w)
                if any(sum(abs(c - d) for c, d in zip(px[x, y], bg)) > 55 for y in range(a, b + 1))]
        full = "  ← 폭 전체" if cols and cols[-1] - cols[0] > w * 0.9 else ""
        print(f"  줄{i:2}  y {a:4}~{b:4}   x {cols[0]:4}~{cols[-1]:4}{full}")
    print("\n--box x0,y0,x1,y1 에 위 좌표를 넣으면 실제 대상에 맞춰 정중앙에 그린다")


def main() -> int:
    ap = argparse.ArgumentParser(description="스크린샷 주석·마스킹·배율 정규화")
    ap.add_argument("src")
    ap.add_argument("dst", nargs="?")
    ap.add_argument("--inspect", action="store_true", help="구조만 출력하고 끝낸다")
    ap.add_argument("--crop", type=parse_box, help="먼저 잘라낼 영역")
    ap.add_argument("--mask", type=parse_box, action="append", default=[], help="가릴 영역 (반복 가능)")
    ap.add_argument("--box", type=parse_box, action="append", default=[], help="박스 대상 (반복 가능)")
    ap.add_argument("--full-width", action="store_true", help="가로는 화면 폭, 세로만 대상 중심")
    ap.add_argument("--equal-width", action="store_true", help="박스 여러 개의 가로 폭을 통일")
    ap.add_argument("--radius", type=int, default=6)
    ap.add_argument("--pad", default="9,6", help="박스 여백 x,y")
    ap.add_argument("--target-text", type=int, help="목표 글자 높이(px). 그림 간 크기를 맞춘다")
    ap.add_argument("--max-width", type=int, default=780, help="본문 폭. 넘으면 축소한다")
    ap.add_argument("--colors", type=int, default=96)
    a = ap.parse_args()

    if a.inspect:
        inspect(a.src)
        return 0
    if not a.dst:
        return ap.error("출력 경로가 필요하다 (또는 --inspect)")

    im = Image.open(a.src).convert("RGB")
    off = (0, 0)
    if a.crop:
        im = im.crop(a.crop)
        off = (a.crop[0], a.crop[1])

    for m in a.mask:
        mask(im, (m[0] - off[0], m[1] - off[1], m[2] - off[0], m[3] - off[1]))

    # 배율: 글자 크기를 맞추고 본문 폭을 넘지 않게. 확대는 하지 않는다.
    sc = 1.0
    if a.target_text:
        sc = min(a.target_text / text_height(im), 1.0)
    sc = min(sc, a.max_width / im.width, 1.0)
    if sc < 1.0:
        im = im.resize((round(im.width * sc), round(im.height * sc)), Image.LANCZOS)

    # 박스는 축소 후에 그린다. 그래야 테두리 두께가 그림마다 같다.
    # 대상 경계상자는 축소 전 원본에서 재고, 배율만 곱한다.
    # 축소된 그림에서 재면 안티에일리어싱 때문에 경계가 번진다.
    pad = tuple(int(x) for x in a.pad.split(","))
    base = Image.open(a.src).convert("RGB")
    if a.crop:
        base = base.crop(a.crop)
    targets = []
    for b in a.box:
        t = (b[0] - off[0], b[1] - off[1], b[2] - off[0], b[3] - off[1])
        targets.append(tuple(v * sc for v in content_bbox(base, t)))

    if a.equal_width and len(targets) > 1:
        x0 = min(t[0] for t in targets) - pad[0]
        x1 = max(t[2] for t in targets) + pad[0]
        d = ImageDraw.Draw(im)
        for t in targets:
            cy, hh = (t[1] + t[3]) / 2, (t[3] - t[1]) / 2 + pad[1]
            d.rounded_rectangle((round(x0), round(cy - hh), round(x1), round(cy + hh)),
                                radius=a.radius, outline=RED, width=STROKE)
            print(f"  박스 폭 {round(x1 - x0)}px (통일)")
    else:
        for t in targets:
            box = draw_box(im, t, pad=pad, radius=a.radius, full_width=a.full_width)
            print(f"  박스 {box}  중심 ({(box[0]+box[2])//2},{(box[1]+box[3])//2})")

    save(im, a.dst, a.colors)
    red = verify_red(a.dst)
    print(f"{a.dst}  {im.width}x{im.height}  배율 {sc:.2f}  글자 {text_height(im)}px  강조색 {red}px")
    if targets and red < 150:
        print("  ! 강조색이 적다. --colors 를 올려 본다")
    return 0


if __name__ == "__main__":
    sys.exit(main())
