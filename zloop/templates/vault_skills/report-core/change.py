# 전후 판 — 카드 = 바뀌는 것 하나 · 위 = 근거 표 · 아래 = 지금 ↔ 고친 뒤
#   첫 줄 = 열 이름 「지금 | 고친 뒤(예상)」
#   `# 무엇이 바뀌나 [// 상태]` = 카드 · `@ 이름` = 바로 아래 것의 이름 · `| a | b |` = 근거 표
#   필드 이름 줄 아래 = `- 지금 줄` · `+ 고친 뒤 줄` · `  같은 줄` · ==원문에서 온 값==
import html, re, sys
from compare import inl, parts


def sheet(rows):
    kv = len(rows[0]) == 2
    out = []
    for i, r in enumerate(rows):
        tag = 'th' if i == 0 and not kv else 'td'
        dim = ' class="dim"' if r[0].startswith('~') else ''
        out.append(f'<tr{dim}>' + ''.join(f'<{tag}>{inl(c.lstrip("~"))}</{tag}>' for c in r) + '</tr>')
    return f'<div class="doc"><table class="{"kv" if kv else ""}">{"".join(out)}</table></div>'


def side(lines, drop, cls):
    return ''.join(f'<p class="{cls if l[0] != " " else ""}">{inl(l[2:].strip())}</p>' for l in lines if l[0] != drop)


def cards(body, warn):
    heads = [c.strip() for c in body[0].split('|')]
    if len(heads) != 2:
        sys.exit('change 첫 줄 = 열 이름 둘')
    groups = []
    for l in body[1:]:
        if l.startswith('# '):
            groups.append({'t': parts(l[2:]), 'src': [], 'cap': '', 'id': '', 'f': []})
            continue
        g = groups[-1]
        if l.startswith('@ '):
            g['cap' if not g['src'] and not g['f'] else 'id'] = l[2:].strip()
        elif l.startswith('|'):
            g['src'].append([c.strip() for c in l.strip().strip('|').split('|')])
        elif l[:2] in ('- ', '+ ', '  '):
            g['f'][-1][1].append(l)
        else:
            g['f'].append((l.strip(), []))
    out, idx = [], []
    for g in groups:
        name, *st = g['t']
        # 근거 표가 없으면 @ 이름은 아래 표의 것
        if not g['src'] and not g['id']:
            g['id'], g['cap'] = g['cap'], ''
        chip = ''.join(f'<span class="st">{inl(s)}</span>' for s in st)
        key = 'c' + re.sub(r'\W+', '-', name)
        idx.append(f'<li><a href="#{key}">{inl(name)}</a>{chip}</li>')
        o = f'<article class="chg" id="{key}"><h3>{inl(name)}{chip}</h3>'
        if g['src']:
            o += f'<p class="cap">{inl(g["cap"])}</p>' + sheet(g['src'])
        if g['f']:
            o += (f'<p class="cap">{inl(g["id"])}</p>' if g['id'] else '')
            o += (f'<div class="ba"><div class="hd"><span></span><b>{inl(heads[0])}</b><b class="a">{inl(heads[1])}</b></div>'
                  + ''.join(f'<div class="r"><span class="f">{inl(k)}</span><div>{side(L, "+", "old")}</div>'
                            f'<div class="a">{side(L, "-", "new")}</div></div>' for k, L in g['f']) + '</div>')
        if not any(l[0] in '+-' for _, L in g['f'] for l in L):
            warn.append(f'「{name}」 — 바뀌는 줄(- · +) 없음')
        out.append(o + '</article>')
    return ''.join(out), idx


if __name__ == '__main__':
    w = []
    h, i = cards(['전 | 후', '# 가', '@ 표', '| a | b | c |', '| 1 | ==2== | 3 |', '@ TC-1', 'Input', '- x == 1', '+ ==y== == 2', '  z'], w)
    now, aft = h.split('<div class="a">')
    assert 'x == 1' in now and '>y<' not in now and 'x == 1' not in aft
    assert '<mark>y</mark> == 2' in aft and '>z<' in now and '>z<' in aft and not w
