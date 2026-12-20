---
name: skill-scout
description: 바깥에서 쓸 만한 Claude Code 스킬·개발 루프 도구·최신 관행을 찾는 절차 — 공식 → GitHub(별·날짜 API 확인) → HN → 한국 커뮤니티(GeekNews·OKKY) → 허용 블로그, 후보 표 + 상위 3 추천, 설치는 안 함. 「스킬 찾아봐」「요즘 뭐 쓰나」「최신 도구 조사」「skill scout」.
---

# 스킬 찾기

목적 = 최신이고 믿을 만한 것만, 숫자는 직접 확인한 것만. 설치는 안 한다(추천까지).

## 순서

1. 공식 먼저 — Anthropic skills 저장소·Claude Code 문서 바뀐 것(`claude-code-guide` 에이전트에 물어도 됨)
2. GitHub + HN 한 번에(숫자는 API 값)
   ```bash
   python3 ~/.claude/skills/skill-scout/scout.py "<주제>" [--days 30] [--stars 200]
   ```
   - 표의 `(이전)` = 마지막 push 가 기간 밖
3. 한국 커뮤니티 — 직접 요청은 403, Jina 로 읽기
   - `https://r.jina.ai/https://news.hada.io/` (GeekNews, 가장 빠름)
   - `https://r.jina.ai/https://okky.kr/` (OKKY IT 뉴스)
   - `https://r.jina.ai/https://discuss.pytorch.kr/` (주간 논문·에이전트 도구)
4. 블로그 = 허용 목록만(Anthropic 공식·잘 알려진 개발자). 광고·SEO 글 뺌
5. 후보마다 열어 보고 표의 「직접 확인」 칸을 채움 — 안 연 것은 「미확인」 그대로, 숫자 안 지어냄
6. 상위 3 + 이유 한 줄씩. 설치 0(실행 전후 `ls ~/.claude/skills` 같음)

## 하지 않는 것

- Reddit(403) 숫자 짐작, 1개월 밖 것을 최신처럼 쓰기
- 설치·설정 변경(오너 몫)

## 산출

- 메인 폴더 `조사/스킬찾기_<날짜>_<주제>.md` 한 장(표 + 상위 3)
