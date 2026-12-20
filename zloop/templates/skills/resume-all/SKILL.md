---
name: resume-all
description: 오너 한 마디로 돌고 있는 역할 세션 전부를 재개시키고 다시 움직였는지 확인 — 사용 한도가 풀린 뒤·아침. 「전원 재개」「resume all」.
---

# 전원 재개

1. 시작 시각 적기 — `date -Iseconds`
2. 받는 세션 — `ListAgents` 에서 `~/.zloop/roles.toml` 의 `names` 와 같은 줄만, 자기 역할은 뺌
3. 보낼 글 — `zloop session resume-plan <역할…>`
4. 역할마다 그 줄을 `SendMessage`, 자기도 인계서 §0 부터
5. 5분쯤 뒤 — `zloop session resume-check --since <1번 시각> <역할…>`. 남으면 한 번 더, 그래도면 오너에게
