---
name: repeat-requests
description: 지난 한 주 오너가 반복한 요청·교정을 표로 — 발화 뽑기는 도구, 분류는 서브에이전트, 상위는 자동화 후보. 「반복 요청 표」「이번 주 뭘 자꾸 시켰나」.
---

# 주간 반복 요청 표

1. 발화 뽑기(사람 말만) — `zloop order said --days 7 > <스크래치>/said.txt`
2. 분류 = `classify-worker`(model: sonnet) 하나. 범주는 미리 안 정하고 같은 요청끼리 묶음. 칸 = 요청 · 횟수 · 예시 줄 3 · 이미 있는 장치. 수를 지어내지 않음
3. 산출 = 오너 확인용 폴더(`places.toml` `report_dirs.owner_review`) `<YYYYMMDD>_반복요청_<N>일.md` — 표 + 상위 3 → 무엇으로 막나(훅 / 스킬 / 헌장 / 안 됨)
4. 전주 표와 비교(횟수 전 → 후, 발화 수가 다르면 비율도)
5. 막을 일은 `zloop order add "<한 줄>" --end "<막는 자리·확인 방법>" --who <역할> --first "<첫 일>"`
