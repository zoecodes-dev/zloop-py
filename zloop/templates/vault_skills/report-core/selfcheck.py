# 렌더러 점검 — python3 selfcheck.py · 0 이면 통과
import colorsys, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare, md2report

assert compare.split_title('설계 — <일 이름>') == ('<일 이름>', '설계')
assert compare.split_title('<대상> 확인 내용 — <판>') == ('<대상> 확인 내용', '<판>')
assert compare.split_title('<대상> 확인 내용') == ('<대상> 확인 내용', '')

md = '\n'.join(['# <대상> 확인 내용 — <판>', '', '<요지>', '', '```stat', '3 | <가> | !', '```',
                '', '## <절>', '', '| 가 | 나 |', '|---|---|', '| <값> | 미반영 |', '', '## 근거', '', '- <숨김>'])
h = md2report.convert(md, '', '', '')
for want in ('<div class="band">&lt;판&gt;</div><h1>&lt;대상&gt; 확인 내용</h1>', 'class="hero"', 'stat warn', '<section id=', 'st bad'):
    assert want in h, want
assert '숨김' not in h
# 맞대기 판 타일 이름은 한 번만 이스케이프
c, _ = compare.page('\n'.join(['# <대상>', '', '## <절> — <뒤>', '', '```compare', '가 | 나', '# 1 <제목>', 'a // ==x==', 'b', '```']))
assert '<span>&lt;절&gt;</span>' in c and '&amp;lt;' not in c
# 타일 없으면 머리 한 칸 · 절 없으면 머리 상자 없음
assert 'class="hero solo"' in md2report.convert('# <가>\n\n<요지>\n\n## <절>\n\n<글>', '', '', '')
assert 'class="hero' not in md2report.convert('# <가>\n\n<글 하나>\n\n<글 둘>', '', '', '')
# 빨강 · 주황 계열 색 안 씀
here = os.path.dirname(os.path.abspath(__file__))
for f in ('compare.css', 'general.css'):
    css = open(os.path.join(here, f), encoding='utf-8').read()
    for c in re.findall(r'#([0-9a-f]{6})\b', css, re.I):
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
        hue, light, sat = colorsys.rgb_to_hls(r, g, b)
        # 노랑 형광펜(45° 쯤)은 둠 · 그 아래 빨강 · 주황만
        assert not (sat > 0.4 and 0.1 < light < 0.9 and (hue < 40 / 360 or hue > 340 / 360)), f'{f} #{c}'
print('selfcheck ok')
