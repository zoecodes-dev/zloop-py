---
name: ppt-report
description: "Use when zloop asks for a period team-report deck (PPT) — aggregates the daily report-data JSONs in \"Day 작업 기록/report-data\" over a date range, merges them into one period JSON, and renders a real .pptx via python-pptx. On-demand, not scheduled. Work model: Sonnet."
---

# 기간 보고 PPT (ppt-report)

> 먼저 `report-core` 스킬을 따름 — 크기·낱말·상태 칸·근거 분리·넘기기 전 독자 검토(report-reader). 어투·절 구조·산출 형식과 이 스킬에 적힌 오너 교정은 이 스킬이 우선.


일자별 사이드카 JSON(`team-report` 산출)을 기간 단위로 병합해 **진짜 .pptx** 를 만든다.
용도는 발표+회람 겸용 — 본문은 액션 타이틀+근거 시각자료+짧은 개조식 캡션, 상세는 부록.

**실행 모델 — 이 스킬의 실작업은 Sonnet 이 실행한다.** 세션 모델이 Sonnet 이 아니면
(Fable/Opus 등) `model: "sonnet"` 서브에이전트(Agent 도구, general-purpose)에 위임하고,
본 세션은 위임 지시와 결과 확인만 담당한다. 세션 모델이 이미 Sonnet 이면 본 세션에서
그대로 실행한다.

**위임할 때 SKILL.md 전문을 프롬프트에 붙여넣지 않는다.** 파일 경로와 인자만 준다 —
"`.claude/skills/ppt-report/SKILL.md` 를 읽고 그대로 수행. 대상 <인자>."
붙여넣으면 같은 내용이 메인 세션과 에이전트 양쪽에 들어가고, 에이전트는 턴마다 그걸
다시 읽는다.

## 0. 실행 환경 (확정 사실 — 재발견 금지)

- Windows `python` 3.14.7 + `python-pptx 1.0.2` + `jsonschema` 설치 확인(2026-08-25).
  WSL 폴백 불필요.
- 레이아웃은 전부 `scripts/render_ppt.py` 가 결정한다. **이 스킬은 슬라이드 디자인을
  하지 않는다** — 내용 JSON만 만든다. 디자인 수정 요구는 스킬 실행이 아니라
  `render_ppt.py`/`styles.py` 수정 작업(메인 세션 몫)으로 넘긴다.

## 1. 입력 — 기간과 일자별 JSON

- 입력: 시작일~종료일 (예: "8월 3주차", "08-20부터 어제까지" → 날짜로 확정).
- `Day 작업 기록/report-data/*.json` 중 범위 내 파일 수집.
- **누락 검사**: 범위 내에 커밋이 있는 날짜(§ 아래 git 확인)인데 JSON이 없으면
  진행을 멈추고 해당 날짜의 `team-report` 소급 실행을 안내한다. 빈 날(커밋 0)은 건너뜀.
  ```bash
  wsl.exe -e bash -lc 'cd ~/work/my-project && git log --since="<시작일> 00:00" --until="<종료일> 23:59" --format="%ad" --date=short | sort -u'
  ```

## 2. 병합 — 기간 JSON 생성

`Day 작업 기록/report-data/period/<시작일>_<종료일>.json` (`period_type: "range"`,
`source_files` 에 병합한 일자별 JSON 경로 기재). 병합 규칙:

- **이슈 dedup** — 여러 날에 걸친 같은 증상은 한 항목으로. 최종 해결만 남기고,
  며칠 걸렸는지는 `result` 에 녹인다. 기간 말 기준 미해결만 `open`.
- **성과 승격** — 일자별 achievements 에서 기간 대표 3~5건만. 소소한 건 버리거나
  한 항목으로 묶는다.
- **stats 합산** — commits 합, 이슈 수 재계산(dedup 후 기준), 대표 지표 1개 선정.
- **summary_bullets 재작성** — 일자별 요약의 이어붙이기 금지. 기간 전체를 두괄식으로
  다시 쓴다(3~5불릿, 각각 수치).
- **부록** — 일자별 appendix 중 기간 결론을 뒷받침하는 것만 선별(코드·다이어그램·표).
- **액션 타이틀 규칙** (achievements.title): 완결문 15어절 이하, 제목에 수치,
  과정("~조사")이 아니라 결론("~원인, ~로 해결"), 개조식 종결 통일.
- 문체는 `js-python-review` SKILL.md §3 준수(개조체·개인 도구명 노출 금지).

**구체성 규칙 — 뭉뚱그림 금지 (필수).** 압축하되 정보를 지우지 않는다:
- "하류", "다운스트림", "일부", "여러 곳", "관련 모듈" 금지 — **소비처·도구·문서를
  실명으로**: "webui 원문 미리보기", "step04 추출 프롬프트", "compare_reference.js" 처럼.
- "N개 지표" 라고만 쓰지 않는다 — 지표가 무엇인지 대표 1~2개는 이름을 쓴다
  (예: "항목 ID 257건 포함 4개 지표").
- 숫자는 의미와 함께: "127→129" 만이 아니라 무엇이 늘었고 왜 중요한지 한 절 동반.
- 실례가 판정 근거였다면 대표 예시 1개를 남긴다 (예: 본문 대괄호 케이스
  `items[2].name`).
- 출처는 일자별 JSON·일일 보고 HTML — 병합하면서 실명이 사라졌으면 되찾아 넣는다.

**인라인 강조.** 본문 텍스트 값 안에서 `**단어**` 는 볼드로 렌더된다(회색 문맥에선
ink 볼드로 승격). 강조 대상은 판정·소비처·상태 반전 같은 **결정적 단어**만 —
카드·항목당 1곳 이내, 문장 절반을 감싸면 강조가 아니다. 제목·헤드라인·증상(이미 볼드)
에서는 마커가 무시되므로 쓰지 않는다. 글자수 상한 계산에서 마커는 제외.

**슬라이드 윤문 규칙 — 글자수 상한 (필수).** HTML용 서술 문장을 그대로 넣으면
슬라이드가 넘친다. 기간 JSON의 모든 텍스트는 아래 상한 내로 압축한다(한글 1자 = 1,
수치·커밋 해시·사실관계는 변경 금지). 렌더러가 초과분을 stderr `[경고]`로 잡는다.

| 필드 | 상한 | 비고 |
|---|---|---|
| summary_bullets[0].text | 55자 | 기간 전체의 헤드라인 결론 1문장 |
| summary_bullets[1:].text | 42자 | 카드 1장 = 사실 1개, 대표 수치는 metric 으로 분리 |
| summary_bullets[].metric_label | 16자 | **수치가 자명하지 않으면 필수** — "무엇의" 수치인지 (예: 'docx 절편 손실률'). 처음 보는 독자가 metric+label 만으로 이해 가능해야 함 |
| achievements.title | 50자 | 수치 포함 필수 |
| achievements.what / why | 85자 / 55자 | what 은 `, ` 구분 절 2~3개로 작성 — 렌더러가 절마다 줄바꿈(항목화), 절당 40자 이하 권장 |
| metrics.label / before / after | 14 / 18 / 24자 | 복합 값은 핵심만 |
| progress.plan_item / note | 26자 / 22자 | 상태 재진술 note 는 null |
| issues.symptom / cause / action / result | 26 / 30 / 32 / 24자 | 전보문체 한 줄 |
| next_plans.item | 32자 | |
| stats.key_metric.label / value | 12자 / 14자 | 부가 설명은 value 괄호 안에 — 렌더러가 분리 표시 |

## 3. 검증 — 통과 전 진행 금지

```
python "<이 스킬 폴더>\scripts\validate_json.py" "Day 작업 기록\report-data\period\<시작일>_<종료일>.json"
```
FAIL 이면 JSON을 고쳐 재검증. 렌더러에 검증 안 된 JSON을 넣지 않는다.

## 4. 렌더

```
python "<이 스킬 폴더>\scripts\render_ppt.py" --data "Day 작업 기록\report-data\period\<시작일>_<종료일>.json" --out "Day 작업 기록\보고\<시작일>_<종료일>-보고.pptx"
```
stderr 의 `[경고]`(윤문 상한 초과, 액션 타이틀 규칙 위반, 대비 미달, 부록 과다)는
무시하지 말고 JSON을 고쳐 재렌더한다.

## 4.5 시각 QA — 렌더 후 반드시 눈으로 확인

pptx 는 구조가 맞아도 시각적으로 깨질 수 있다(넘침·어색한 줄바꿈·빈 공간).
렌더 후 슬라이드를 PNG로 내보내 **직접 Read 로 열어 본다**:
```
powershell -ExecutionPolicy Bypass -File "<이 스킬 폴더>\scripts\export_png.ps1" -Pptx "<pptx>" -OutDir "<스크래치패드>\deck-check"
```
전 슬라이드를 확인하고 점검한다: ① 텍스트 넘침·잘림 없음 ② 어색한 줄바꿈(외자
고아 줄) 없음 ③ 슬라이드 절반 이상 빈 공간 없음 ④ 심볼·칩·배지 정상. 문제가
보이면 JSON 윤문 또는 렌더러 수정(후자는 메인 세션 몫)으로 해결 후 재렌더-재확인.
**PNG 확인 없이 완료 보고 금지.**

## 5. 하면 안 되는 것

| 유혹 | 실제 |
|---|---|
| 일자별 JSON 없이 원본(다이제스트·git)에서 직접 PPT 내용 작성 | 재채굴은 `team-report` 몫. 누락 날짜는 소급 실행부터 |
| 일자별 요약을 이어붙여 기간 요약으로 | 기간 결론을 새로 쓴다 — 이어붙이면 두괄식이 깨진다 |
| 렌더러/스타일 코드를 즉석 수정 | 디자인 변경은 메인 세션 작업. 이 스킬은 내용 JSON까지만 |
| 검증 실패 상태로 렌더 강행 | 스키마가 곧 슬라이드 계약 — 깨진 JSON은 깨진 덱 |
| 해결 안 된 이슈를 빼고 "깔끔한" 덱 | 미결+기한이 있어야 보고가 신뢰를 얻는다 |

## 6. 완료 후

pptx 경로, 슬라이드 수, 병합에 쓴 일자별 JSON 목록, 남은 `[경고]` 유무를 알려준다.
