# HTML 문서 만들기 — 토큰·선 규칙·인쇄

> **이 볼트에서는** 아래 토큰·규칙이 이미 `../doc-manual.css` 에 들어 있다. 문서에 CSS 를 적지 않고 `<!--DOC-CSS:manual-->` 자리표로 조립한다(SKILL.md 「이 환경에서 쓸 때」). 이 파일은 CSS 를 고칠 때의 설계 기준으로만 읽는다. 클래스 이름은 이 파일의 예시와 다를 수 있으니 `doc-manual.css` 를 기준으로 한다.

매뉴얼을 단일 HTML 파일로 만들 때 쓴다. 이미지를 base64로 품으면 파일 하나만 주고받으면 되므로 사내 배포에 편하다.

## 목차

- [디자인 방향](#디자인-방향)
- [CSS 토큰](#css-토큰)
- [선 규칙](#선-규칙)
- [번호 자동 채번](#번호-자동-채번)
- [가독성](#가독성)
- [인쇄](#인쇄)
- [흔히 나는 실수](#흔히-나는-실수)

## 디자인 방향

매뉴얼은 제품 소개 페이지가 아니다. 다음은 SaaS 랜딩 페이지의 신호이므로 매뉴얼에는 맞지 않는다.

- 브랜드 accent 색 + 자동 다크모드
- 로고타입 히어로, 알약형 배지(`v1.2.3` `Python 3.12+`)
- 터미널 카드의 신호등 점 — 지원하지도 않는 OS의 창 장식이면 내용과 어긋나기까지 한다
- 큰 라운드 코너와 반투명 효과

문서형은 반대다. **흰 바탕 고정, 인쇄 가능, 색보다 타이포로 위계, 표 중심.** 다만 흔한 기본값(크림색 배경 + 세리프 + 테라코타 accent)으로 수렴하지 않도록 주의한다.

**색은 의미로만 쓴다.** 문서에서 색이 보이면 그건 항상 상태를 뜻하고 장식이 아니게 만든다. 구조용 색은 하나로 제한하고, 나머지 색(초록·노랑·빨강)은 도구가 실제로 쓰는 상태 색과 맞춘다. 그 색의 경계값은 소스에서 확인하고 추측하지 않는다.

## CSS 토큰

```css
:root{
  --paper:#ffffff; --wash:#f6f7f8;
  --ink:#14171a; --ink-2:#464e57; --ink-3:#6c757e;
  --rule:#d3d8dc; --rule-2:#e7eaed;
  --accent:#26456b;                       /* 구조용 단일 색 */
  --ok:#2f7d54; --warn:#8f6210; --crit:#a83232;   /* 상태 의미 */
  --maxw:860px; --rail:3.9rem; --measure:40em;
  --sans:"Pretendard","Malgun Gothic","맑은 고딕",-apple-system,system-ui,sans-serif;
  --mono:ui-monospace,"D2Coding","SF Mono",Consolas,monospace;
}
```

한글 제목에 명조를 쓰면 격식은 살지만 부담스럽다는 반응이 흔하다. **고딕으로 통일하고 굵기(800/700)와 크기로 위계를 세우는 편**이 안전하다. 어느 쪽으로 갈지는 사용자에게 확인한다.

`--ink-3`처럼 옅은 색은 흰 바탕에서 대비가 낮아진다. 본문에 쓰지 말고 라벨·캡션에만 쓰되, 대비비 4.5:1을 넘기는지 확인한다.

## 선 규칙

선은 역할을 나눠 쓰고 그 이상 늘리지 않는다.

| 굵기 | 역할 |
|---|---|
| 2px | 큰 경계 — 메타표 위, 목차 아래, 구간 표제, 표 머리 |
| 1px | 절 경계, 상자 테두리 |
| 더 옅은 1px | 목록 항목 구분 |

**굵은 선 바로 아래에 얇은 선이 겹치지 않게 한다.** 구간 표제 뒤에 절이 오면 절의 `border-top`이 굵은 선 밑에 또 그어진다. 인접 선택자로 막는다.

```css
.part + section{border-top:none}
```

## 번호 자동 채번

```css
main{counter-reset:sec fig}
section{counter-increment:sec; counter-reset:sub}
section::before{content:counter(sec)}          /* 왼쪽 레일 번호 */
section h3{counter-increment:sub}
h3::before{content:counter(sec) "." counter(sub); margin-right:.62em}
figure{counter-increment:fig}
figcaption::before{content:"그림 " counter(fig); margin-right:.5em}
```

`content` 안에 `\2002` 같은 유니코드 이스케이프를 넣지 않는다. 파일에 쓰이는 과정에서 제어문자로 깨져 `2.12`처럼 리터럴이 붙는 사고가 난다. 간격은 `margin-right`로 준다.

## 가독성

한글 본문에서 가장 크게 작용하는 세 가지다.

- **한 줄 길이** — 문단·목록·주석에 `max-width:40em`을 건다. 그 이상이면 눈이 되돌아오기 힘들다. 표와 코드 블록은 넓은 폭을 그대로 쓴다.
- **행간과 크기** — 본문 17px / 1.85 정도. 코드 블록은 0.92rem / 2.0
- **자간** — 본문에 음수 자간을 주지 않는다. 한글은 자간을 좁히면 오히려 읽기 어렵다. 제목에만 `-0.02em` 정도

`word-break: keep-all`로 한글 단어가 중간에서 끊기지 않게 한다.

## 인쇄

```css
@media print{
  @page{size:A4; margin:17mm 15mm}
  body{font-size:10.5pt; line-height:1.7}
  p,.note,ul,ol{max-width:none}
  .part{break-before:page; break-after:avoid}
  h1,h2,h3{break-after:avoid}
  .cmd,.note,figure,table tr{break-inside:avoid}
  .cmd pre,.outfig pre{white-space:pre-wrap; word-break:break-all}
  figure img{max-height:98mm}
  a{color:var(--ink); border-bottom:none}
}
```

용지 크기를 지정하지 않으면 Letter로 떨어진다. `size:A4`를 명시한다.

**새로 만든 블록에도 같은 규칙을 걸었는지 확인한다.** `.cmd pre`에만 줄바꿈 규칙을 걸고 나중에 추가한 `.outfig pre`를 빠뜨리면, 긴 줄이 인쇄에서 오른쪽으로 잘린다.

세로로 긴 그림은 `max-height`로 제한하지 않으면 한 쪽을 통째로 먹는다.

## 흔히 나는 실수

문서를 여러 번 고치다 보면 반복해서 나는 사고들이다. `scripts/audit.py`가 전부 잡는다.

**여러 줄 CSS 규칙을 반쪽만 지우기.** 정규식으로 `.gloss`로 시작하는 줄만 지우면, 들여쓰기가 다른 연속 줄이 고아로 남아 중괄호 균형이 깨진다. 뒤따르는 규칙이 통째로 무시될 수 있다.

```css
  .steps li p{...}
    border-radius:9px;padding:12px 15px}   ← 고아 라인
```

**id를 일괄 재매핑할 때 새로 쓴 목차까지 건드리기.** `s0~s9`를 `s1~s10`으로 밀면서 방금 작성한 목차 링크까지 한 칸씩 밀려 두 항목이 같은 곳을 가리키는 일이 생긴다.

**섹션 블록을 정규식으로 재배열하다 하나를 흘리기.** 첫 블록부터 마지막 블록까지의 범위를 잡아 재조립하면, 목록에 넣지 않은 섹션이 조용히 사라진다.

**절을 지운 뒤 남는 죽은 CSS.** 쓰지 않는 클래스가 남으면 다음 사람이 헷갈린다. 본문 클래스와 CSS 정의를 대조해 양방향으로 확인한다.
