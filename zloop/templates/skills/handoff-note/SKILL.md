---
name: handoff-note
description: 팀원 전달 문서(맥락 없는 담당자에게 한 파일로 넘기는 문서) 쓰기 — md 원본 + 읽는 판 html. 「팀원 전달 문서」「담당에게 넘길 md」「이관 문서」.
---

# 팀원 전달 문서

## 차례
1. 받는 분 · 종류(수정 요청 | 결정 요청 | 공유) · 할 일을 먼저 정함. 셋 다 아니면 안 씀
2. 사실을 지금 main 에서 다시 댐 — 대상 코드 · 줄 번호 · 커밋 자리
3. 뼈대
   ```bash
   zloop docs handoff --repo <트리> --range <기점..끝> --to <받는 분> --title <요지> --kind <수정 요청|결정 요청|공유>
   ```
4. 채움 — 결론 제목 · 두세 문장 문단 · 실물 하나 · 코드 자리는 맨 끝. 표를 틀로 쓰지 않음
5. 검사 0 건이 될 때까지
   ```bash
   zloop docs handoff-check <md>
   ```
6. 독자 검토 — `Agent(subagent_type: report-reader, model: opus)` 에 본문 경로만 주고 물음이 0 이 될 때까지(최대 3회). 회차마다 `zloop docs rounds add <본문.md> <답.txt>`
7. html — report-core 스킬의 `md2report.py`
8. 오너에게 첫 줄에 종류 · 받는 분 · 할 일 한 줄 + 경로. 넘기는 것은 오너
