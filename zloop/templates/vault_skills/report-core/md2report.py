# report-core md → 남에게 가는 html 한 파일(compare.css + general.css)
# `> ` 줄 = 주의 상자(p.note) · 표 줄 첫 칸 `!` = 그 줄 강조 · `![설명](md 기준 경로)` = 그림째 넣음
# 쓰는 법: python3 md2report.py <리포트.md> [--eyebrow 글] [--meta 글] [--stats "수|라벨;수|라벨!"]
#   --stats 끝 ! = 파랑 면 타일 · 제목 「 — 」 뒤와 --eyebrow 는 맨 위 띠. 산출 = 같은 이름 .html
import sys, re, html, os, base64, mimetypes, difflib
# 상태 낱말 → 딱지 색, 칸 전체가 이 낱말일 때만
ST = {'done': ['반영', '끝남', '달성', '팀 반영'],
      'bad': ['미반영', '미착수', '미달'],
      'wait': ['재판정 대기', '결정 대기', '진행 중', '일부 팀 반영', '1차 팀 반영', '일부 반영', '추정', '확인(영향 미측정)']}
# 근거 세기 — 확인 = 직접 봄, 확인(기록) = 지난 기록 옮김
ST['done'] += ['확인', '확인(기록)']
ST['bad'] += ['반영 안 됨']
NEUTRAL = ['목표 없음', '해당 없음', '이전 버전 없음']


def inl(s):
    s = html.escape(s, quote=False)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    return re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', s)


def cell(c, tag):
    bare = c.replace('**', '').strip()
    if tag == 'td':
        for k, words in ST.items():
            if bare in words:
                return f'<td><span class="st {k}">{html.escape(bare)}</span></td>'
        if bare in NEUTRAL:
            return f'<td><span class="st">{html.escape(bare)}</span></td>'
    return f'<{tag}>{inl(c.strip())}</{tag}>'


def wdiff(a, b):
    # 짝 줄의 바뀐 낱말만 표시 — 줄 통째 색이면 어디가 바뀐지 못 찾음
    ta, tb = re.findall(r'\s+|\S+', a), re.findall(r'\s+|\S+', b)
    oa, ob = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        x, y = html.escape(''.join(ta[i1:i2])), html.escape(''.join(tb[j1:j2]))
        if op == 'equal':
            oa.append(x); ob.append(y)
        else:
            if x.strip(): oa.append(f'<del>{x}</del>')
            if y.strip(): ob.append(f'<ins>{y}</ins>')
    return ''.join(oa), ''.join(ob)


def diffblock(body):
    # ```diff → 전 · 후 줄(줄바꿈 · 이름표) — 가로 스크롤에 바뀐 뒷부분이 가려지던 것
    rows, i = [], 0
    row = lambda c, tag, t: f'<div class="dv-row {c}"><span class="dv-tag">{tag}</span><div class="dv-t">{t}</div></div>'
    while i < len(body):
        olds, news = [], []
        while i < len(body) and body[i].startswith('-'):
            olds.append(body[i][1:].lstrip(' ')); i += 1
        while i < len(body) and body[i].startswith('+'):
            news.append(body[i][1:].lstrip(' ')); i += 1
        if not olds and not news:
            rows.append(row('ctx', '', html.escape(body[i].lstrip(' ')))); i += 1
            continue
        for k in range(max(len(olds), len(news))):
            o, n = (olds[k] if k < len(olds) else None), (news[k] if k < len(news) else None)
            if o is not None and n is not None:
                a, b = wdiff(o, n)
                rows += [row('old', '전', a), row('new', '후', b)]
            elif o is not None:
                rows.append(row('old gone', '지움', f'<del>{html.escape(o)}</del>'))
            else:
                rows.append(row('new added', '새 줄', f'<ins>{html.escape(n)}</ins>'))
    return '<div class="dv">' + ''.join(rows) + '</div>'


def num(s):
    # 「1,234」 · 「98.5%」 · 「-3」 의 첫 수 — 없으면 None
    m = re.search(r'-?\d[\d,]*(?:\.\d+)?', s)
    return float(m.group().replace(',', '')) if m else None


def cols(b):
    return [c.strip() for c in b.split('|')]


def bars(body):
    # 줄 = 라벨 | 값 [| 메모] · 막대 길이 = 가장 큰 값 기준
    rows = [cols(b) + ['', ''] for b in body]
    top = max([abs(num(r[1]) or 0) for r in rows] + [1e-9])
    out = []
    for r in rows:
        w = 100 * abs(num(r[1]) or 0) / top
        out.append(f'<div class="vb"><span class="vl">{inl(r[0])}</span><span class="vt"><i style="width:{w:.1f}%"></i></span>'
                   f'<b>{inl(r[1])}</b><small>{inl(r[2])}</small></div>')
    return '<div class="viz">' + ''.join(out) + '</div>'


def beforeafter(body):
    # 줄 = 라벨 | 전 | 후 — 막대 둘 · 바뀜 폭 표시
    rows = [cols(b) + ['', ''] for b in body]
    top = max([abs(num(x) or 0) for r in rows for x in r[1:3]] + [1e-9])
    out = []
    for r in rows:
        a, z = num(r[1]), num(r[2])
        d = '' if a is None or z is None else f'{z - a:+g}'
        bw = lambda v: 100 * abs(v or 0) / top
        out.append(f'<div class="vba"><span class="vl">{inl(r[0])}</span><span class="vt2">'
                   f'<span class="vr"><span class="vt old"><i style="width:{bw(a):.1f}%"></i></span><em>{inl(r[1])}</em></span>'
                   f'<span class="vr"><span class="vt"><i style="width:{bw(z):.1f}%"></i></span><em>{inl(r[2])}</em></span></span><b>{d}</b></div>')
    return '<div class="viz"><div class="vleg"><span class="old">전</span><span>후</span></div>' + ''.join(out) + '</div>'


def flow(body):
    # 줄 하나 = 단계 하나(「제목 | 설명」) · 한 줄에 「→」 로 이어도 됨
    steps = [s for b in body for s in b.split('→')] if len(body) == 1 else body
    out = []
    for s in steps:
        c = cols(s) + ['']
        out.append(f'<div class="vs"><b>{inl(c[0])}</b><small>{inl(c[1])}</small></div>')
    return '<div class="vflow">' + '<span class="va">→</span>'.join(out) + '</div>'


def statblock(body):
    # 줄 = 수 | 라벨 [| !] — ! 면 경고 색
    tiles = []
    for b in body:
        c = cols(b) + ['', '']
        tiles.append(f'<div class="stat{" warn" if c[2] == "!" else ""}"><b>{inl(c[0])}</b><span>{inl(c[1])}</span></div>')
    return '<div class="stats">' + ''.join(tiles) + '</div>'


VIZ = {'bars': bars, 'beforeafter': beforeafter, 'flow': flow, 'stat': statblock}


def slug(s, seen):
    b = re.sub(r'[^\w가-힣]+', '-', s).strip('-').lower() or 'sec'
    k, n = b, 2
    while k in seen:
        k, n = f'{b}-{n}', n + 1
    seen.add(k)
    return k


def convert(md, eyebrow, meta, stats):
    lines = md.split('\n')
    title = lines[0].lstrip('# ').strip()
    out, chips, seen, lst, lead, opened, tl = [], [], set(), None, False, False, ''

    def close():
        nonlocal lst
        if lst:
            out.append(f'</{lst}>')
            lst = None

    def fence(i):
        # ``` 부터 닫는 ``` 까지 그대로 — 돌려줌 = (html, 다음 줄 번호)
        ind = len(lines[i]) - len(lines[i].lstrip())
        lang = lines[i].strip()[3:].strip()
        body, i = [], i + 1
        while i < len(lines) and not lines[i].strip().startswith('```'):
            body.append(lines[i][ind:] if lines[i][:ind].strip() == '' else lines[i])
            i += 1
        if lang == 'diff':
            return diffblock(body), i + 1
        if lang in VIZ:
            return VIZ[lang]([b for b in body if b.strip()]), i + 1
        return f'<pre><code>{html.escape(chr(10).join(body))}</code></pre>', i + 1

    def into_li(frag, nested=None):
        # 바로 앞 목록 항목 안에 — 하위 목록이면 이어 붙임
        last = out[-1]
        if nested and last.endswith(f'</{nested}></li>'):
            out[-1] = last[:-(len(nested) + 8)] + frag + f'</{nested}></li>'
        elif nested:
            out[-1] = last[:-5] + f'<{nested}>{frag}</{nested}></li>'
        else:
            out[-1] = last[:-5] + frag + '</li>'

    i = 1
    while i < len(lines):
        l = lines[i]
        # 목록 안 들여쓴 줄 — 목록을 닫지 않음(닫으면 번호가 1부터 다시 시작)
        if lst and l[:2] == '  ' and l.strip() and out and out[-1].endswith('</li>'):
            t = l.strip()
            if t.startswith('```'):
                frag, i = fence(i)
                into_li(frag)
                continue
            m = re.match(r'(\d+\. |- )(.*)', t)
            if m:
                into_li(f'<li>{inl(m.group(2))}</li>', 'ol' if m.group(1)[0].isdigit() else 'ul')
            else:
                into_li(f'<br>{inl(t)}')
            i += 1
            continue
        if l.strip().startswith('```'):
            close()
            frag, i = fence(i)
            out.append(frag)
            continue
        if l.startswith('## '):
            close()
            h = l[3:].strip()
            if h == '근거':
                break
            sid = slug(h, seen)
            chips.append(f'<a href="#{sid}">{inl(h)}</a>')
            out.append(('</section>' if opened else '') + f'<section id="{sid}"><h2>{inl(h)}</h2>')
            opened = True
        elif l.startswith('### '):
            close()
            out.append(f'<h3 id="{slug(l[4:], seen)}">{inl(l[4:].strip())}</h3>')
        elif l.startswith('|'):
            close()
            rows = []
            while i < len(lines) and lines[i].startswith('|'):
                rows.append([c for c in lines[i].strip().strip('|').split('|')])
                i += 1
            th = ''.join(cell(c, 'th') for c in rows[0])
            # 첫 칸이 ! 로 시작하면 그 줄 강조 — html 손질 없이
            mark = lambda r: (' class="hl"', [r[0].lstrip()[1:]] + r[1:]) if r and r[0].lstrip().startswith('!') else ('', r)
            tb = ''.join((lambda m: f'<tr{m[0]}>' + ''.join(cell(c, 'td') for c in m[1]) + '</tr>')(mark(r)) for r in rows[2:])
            out.append(f'<div class="tw"><table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table></div>')
            continue
        elif re.match(r'\d+\. ', l) or l.startswith('- '):
            kind = 'ol' if l[0].isdigit() else 'ul'
            if lst != kind:
                close()
                n = re.match(r'(\d+)\. ', l)
                out.append(f'<ol start="{n.group(1)}">' if n and n.group(1) != '1' else f'<{kind}>')
                lst = kind
            body = re.sub(r'^(\d+\. |- )', '', l)
            out.append(f'<li>{inl(body)}</li>')
        elif re.match(r'!\[[^\]]*\]\([^)]+\)\s*$', l):
            close()
            cap, p = re.match(r'!\[([^\]]*)\]\(([^)]+)\)', l).groups()
            # 받는 쪽은 html 한 파일만 받음 — 그림째 넣음
            p = os.path.join(BASE, p)
            src = f'data:{mimetypes.guess_type(p)[0]};base64,' + base64.b64encode(open(p, 'rb').read()).decode()
            out.append(f'<figure><img src="{src}" alt="{html.escape(cap)}" style="max-width:100%;height:auto"><figcaption>{inl(cap)}</figcaption></figure>')
        elif l.startswith('> '):
            close()
            out.append(f'<p class="note">{inl(l[2:])}</p>')
        elif l.strip():
            close()
            if not lead:
                out.append(f'<p class="sub-lead">{inl(l)}</p>')
                lead = True
                if stats:
                    tiles = []
                    for k in stats.split(';'):
                        warn = k.endswith('!')
                        n, lab = k.rstrip('!').split('|', 1)
                        tiles.append(f'<div class="stat{" warn" if warn else ""}"><b>{inl(n)}</b><span>{inl(lab)}</span></div>')
                    tl = '<div class="stats">' + ''.join(tiles) + '</div>'
            else:
                out.append(f'<p>{inl(l)}</p>')
        i += 1
    close()
    # 머리 = 띠 · 제목 · 왼쪽 요지 / 오른쪽 숫자 타일 — 맞대기 판과 같은 짜임
    first = next((n for n, x in enumerate(out) if '<section' in x), len(out))
    intro = out[:first]
    if not tl:
        k = next((n for n, x in enumerate(intro) if x.startswith('<div class="stats">')), None)
        if k is not None:
            tl = intro.pop(k)
    from compare import split_title
    main_t, sub = split_title(title)
    band = ' · '.join(inl(x) for x in (eyebrow, sub) if x and not (x == sub and x in eyebrow))
    nav = f'<nav class="chips">{"".join(chips)}</nav>' if len(chips) > 1 else ''
    body = ((f'<div class="band">{band}</div>' if band else '') + f'<h1>{inl(main_t)}</h1>'
            + (f'<p class="meta">{inl(meta)}</p>' if meta else '')
            + (f'<div class="hero{"" if tl else " solo"}"><div>{"".join(intro)}</div>{tl}</div>' if opened and (intro or tl) else ''.join(intro) + tl) + nav
            + '\n'.join(out[first:]) + ('</section>' if opened else ''))
    here = os.path.dirname(os.path.abspath(__file__))
    css = ''.join(open(os.path.join(here, f), encoding='utf-8').read() for f in ('compare.css', 'general.css'))
    return ('<!DOCTYPE html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{html.escape(main_t)}</title>\n<style>\n{css}</style>\n</head>\n<body>\n<main>\n{body}\n</main>\n</body>\n</html>\n')


if __name__ == '__main__':
    a = sys.argv[1:]
    opt = lambda k, d='': a[a.index(k) + 1] if k in a else d
    src = a[0]
    BASE = os.path.dirname(os.path.abspath(src))
    dst = os.path.splitext(src)[0] + '.html'
    # 먼저 읽어야 실패 때 빈 html 이 안 남음
    text = open(src, encoding='utf-8').read()
    # 맞대기 판은 목차 · 머리 장식 없는 화면(compare.py)
    if re.search(r'^```(compare|change)\s*$', text, re.M):
        import compare
        doc, warn = compare.page(text)
        open(dst, 'w', encoding='utf-8').write(doc)
        print('\n'.join(['경고: ' + w for w in warn] + [dst]))
        sys.exit(0)
    # 수가 많은데 그림 블록 0 — 읽는 사람이 표를 눈으로 셈
    plain = re.sub(r'```.*?```', '', text, flags=re.S)
    nums = len(re.findall(r'(?<![\w.#-])\d[\d,]*(?:\.\d+)?%?(?![\w])', plain))
    if nums >= 12 and not re.search(r'^```(bars|beforeafter|flow|stat)\b', text, re.M) and not opt('--stats'):
        print(f'경고: 수 {nums} 개 · 그림 블록 0 — 견줄 수는 ```bars · ```beforeafter · ```stat 로')
    open(dst, 'w', encoding='utf-8').write(convert(text, opt('--eyebrow', ''), opt('--meta'), opt('--stats')))
    print(dst)
