# 맞대기 판 — 줄 = 실제 사례 · 열 = 출처 · 다른 곳만 색
#   첫 줄 = 열 이름 「기준표 | 명세서」
#   `# 줄 이름 [// 작은 설명]` · `## 사례` = 한 이름 아래 여럿 · `#- 줄 이름` = 흐린 줄
#   그 아래 열마다 한 줄 = 「ID // 원문 그대로 // 한 줄」 · ==다른 곳== = 색 표시
import html, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def inl(s):
    s = html.escape(s, quote=False)
    s = re.sub(r'`([^`]+)`', r'<b>\1</b>', s)
    s = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', s)
    # 띄어 쓴 「 == 」 는 신호 값 글
    return re.sub(r'==(?=\S)(.+?)(?<=\S)==', r'<mark>\1</mark>', s)


def parts(s):
    return [x.strip() for x in re.split(r'(?:^|\s+)//\s+', s.strip())]


DO = re.compile(r'^(수정 제안|해 주실 것)\s*[:：]\s*')


def cell(line, i, head, case, last):
    p = parts(line)
    out = '' if case is None else f'<span class="case">{inl(case)}</span>'
    if last:
        # 마지막 칸 = 그래서 — 굵은 머리 · 설명 · 수정 제안 상자
        if len(p) > 1 and p[0]:
            out += f'<span class="so-h">{inl(p[0])}</span>'
        out += ''.join(f'<span class="why">{inl(x)}</span>' for x in p[1:-1])
        v = p[-1]
        out += (f'<span class="do"><i>수정 제안</i>{inl(DO.sub("", v))}</span>' if DO.match(v) or len(p) > 2
                else f'<span class="v">{inl(v)}</span>')
        return f'<div class="c so" data-h="{html.escape(head)}">{out}</div>'
    if len(p) > 1 and p[0]:
        out += f'<span class="id">{inl(p[0])}</span>'
    out += ''.join(f'<span class="q">{inl(x)}</span>' for x in p[1:-1])
    return f'<div class="c" data-h="{html.escape(head)}">{out}<span class="v">{inl(p[-1])}</span></div>'


def table(body, warn):
    heads, groups = [c.strip() for c in body[0].split('|')], []
    for l in body[1:]:
        m = re.match(r'(##|#-|#)\s+(.*)', l)
        if m and m.group(1) == '##':
            groups[-1]['rows'].append((m.group(2), []))
        elif m:
            groups.append({'t': m.group(2), 'off': m.group(1) == '#-', 'rows': []})
        else:
            if not groups[-1]['rows']:
                groups[-1]['rows'].append((None, []))
            groups[-1]['rows'][-1][1].append(l)
    # 카드 줄 — 머리(번호 · 결론 제목 · 자리) + 같은 너비 칸
    out = []
    n = len(heads)
    for g in groups:
        name, *note = parts(g['t'])
        m = re.match(r'(\S*\d\S*)\s+(.*)', name)
        no, ttl = (m.group(1), m.group(2)) if m else ('', name)
        rows = []
        for case, cells in g['rows']:
            who = case or name
            if len(cells) != n:
                sys.exit(f'compare 「{who}」 — 셀 {len(cells)} 줄 · 열 {n} 개')
            if not g['off'] and '==' not in ''.join(cells):
                warn.append(f'「{who}」 — 다른 곳 표시(==…==) 없음')
            rows.append(f'<div class="cols" style="--n:{n}">' + ''.join(cell(c, i, heads[i], case, i == n - 1 and n > 2) for i, c in enumerate(cells)) + '</div>')
        head = (f'<div class="rowhead">' + (f'<span class="no">{inl(no)}</span>' if no else '')
                + f'<span class="hit">{inl(ttl)}</span>' + ''.join(f'<span class="where">{inl(x)}</span>' for x in note) + '</div>')
        out.append(f'<div class="card{" off" if g["off"] else ""}">{head}{"".join(rows)}</div>')
    hd = f'<div class="heads" style="--n:{n}">' + ''.join(f'<div>{inl(h)}</div>' for h in heads) + '</div>'
    return hd + ''.join(out)


def split_title(title):
    # 「 — 」 뒤(대상 · 판)는 작은 띠 · 앞이 「설계」 같은 종류 딱지면 뒤가 제목
    main_t, _, sub = title.partition(' — ')
    if sub and len(main_t) <= 4:
        main_t, sub = sub, main_t
    return main_t, sub


def head1(title):
    main_t, sub = split_title(title)
    band = f'<div class="band">{inl(sub)}</div>' if sub else ''
    return f'{band}<h1>{inl(main_t)}</h1>'


def page(md):
    lines, warn, out, toc, opened = md.split('\n'), [], [], [], False
    title, i = lines[0].lstrip('# ').strip(), 1
    while i < len(lines):
        l = lines[i].rstrip()
        if l.startswith('## '):
            if l[3:].strip() == '근거':
                break
            out.append(('</section>' if opened else '') + f'<section><h2>{inl(l[3:].strip())}</h2>')
            opened = True
        elif l == '```compare':
            j = i + 1
            while j < len(lines) and lines[j].strip() != '```':
                j += 1
            t = table([b for b in lines[i + 1:j] if b.strip()], warn)
            # 절 머리에 카드 수
            k = max((n for n, x in enumerate(out) if '<h2>' in x), default=None)
            if k is not None:
                c = t.count('class="card')
                seen = re.search(r"<small>(\d+)</small>", out[k])
                total = c + int(seen.group(1)) if seen else c
                out[k] = re.sub(r'</h2>$', lambda m: f'<small>{total}</small></h2>', re.sub(r'<small>\d+</small>', '', out[k]))
            out.append(t)
            i = j
        elif l == '```change':
            import change
            j = i + 1
            while j < len(lines) and lines[j].strip() != '```':
                j += 1
            body, idx = change.cards([b.rstrip() for b in lines[i + 1:j] if b.strip()], warn)
            k = max(n for n, x in enumerate(out) if '<section>' in x)
            out[k] = out[k].replace('<section>', '<section class="g">')
            out.append(body)
            toc += idx
            i = j
        elif l:
            # 설명 글이 다시 불어나는 길을 막음
            if re.match(r'(\||```|- |\d+\. |> |###)', l):
                sys.exit(f'맞대기 판엔 제목 · 한 줄 설명 · compare 만 — {i + 1} 줄: {l[:40]}')
            out.append(f'<p class="d">{inl(l)}</p>')
            if len(l) > 60:
                warn.append(f'설명 {len(l)} 자 — 60 자 안쪽: {l[:24]}…')
        i += 1
    # 머리 — 요지 · 메모 · 카드 수 타일
    first = next((n for n, x in enumerate(out) if x.startswith('<section') or x.startswith('</section><section')), len(out))
    intro = [re.sub(r'^<p class="d">|</p>$', '', x) for x in out[:first]]
    # 「 — 」 앞 이름이 같은 절은 타일 하나
    tiles = {}
    for x in out:
        m = re.search(r'<h2>(.*?)<small>(\d+)</small></h2>', x)
        if m:
            name = html.unescape(re.sub(r'<[^>]+>', '', m.group(1))).split(' — ')[0].strip()
            tiles[name] = tiles.get(name, 0) + int(m.group(2))
    tiles = [(str(v), k) for k, v in tiles.items()]
    lead = f'<p class="lead">{intro[0]}</p>' if intro else ''
    notes = f'<ul class="notes">{"".join(f"<li>{x}</li>" for x in intro[1:])}</ul>' if len(intro) > 1 else ''
    tl = (f'<div class="tiles">' + ''.join(f'<div class="tile{" hi" if k == 0 else ""}"><b>{n}</b><span>{html.escape(t)}</span></div>' for k, (n, t) in enumerate(tiles)) + '</div>') if tiles else ''
    # 제목은 전체 너비 한 줄 — 줄바꿈 안 되게 칸 밖
    out[:first] = [f'{{H1}}<div class="hero{"" if tl else " solo"}"><div>{lead}{notes}</div>{tl}</div>']
    css = open(os.path.join(HERE, 'compare.css'), encoding='utf-8').read()
    if toc:
        css += open(os.path.join(HERE, 'change.css'), encoding='utf-8').read()
        k = min(n for n, x in enumerate(out) if '<section class="g">' in x)
        out[k] = out[k].replace('<section class="g">', f'<ul class="toc">{"".join(toc)}</ul><section class="g">')
    return ('<!DOCTYPE html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{html.escape(split_title(title)[0])}</title>\n<style>\n{css}</style>\n</head>\n<body>\n<main>\n'
            + '\n'.join(out).replace('{H1}', head1(title), 1) + ('</section>' if opened else '') + '\n</main>\n</body>\n</html>\n'), warn
