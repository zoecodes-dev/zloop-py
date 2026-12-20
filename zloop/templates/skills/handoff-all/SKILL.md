---
name: handoff-all
description: 오너 한 마디로 돌고 있는 역할 세션 전부에 「인계서 써」를 보내고 다 썼는지 확인 — 마감·재시작 전. 「전원 인계서」「handoff all」.
---

# 전원 인계서

1. 시작 시각 적기 — `date -Iseconds`
2. 받는 세션 — `ListAgents` 에서 `~/.zloop/roles.toml` 의 `names` 와 같은 줄만, 자기 역할은 뺌. 한 역할에 둘 이상이면 보내지 말고 오너에게
3. 채널 파일 한 통 — `zloop channel new <자기 역할> 전원 "인계서 써"` 가 낸 경로에 오너 원문 · 틀(`## §0` 현 위치 · 재개 · 금지 · 대기 · 다음 후보 · 감시 명령 · 미푸시 수) · 하던 일은 안전한 자리까지만
4. 세션마다 `SendMessage` — 요지 한 줄 + 파일 경로
5. 자기 인계서
6. 확인 — `zloop session handoff-check --since <1번 시각> <역할…>`. 남으면 10분쯤 뒤 한 번 더, 그래도 남으면 오너에게(대신 쓰지 않음)
