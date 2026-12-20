# zloop

Claude Code 세션 여럿을 역할별로 돌릴 때 쓰는 운영 도구. Python 3.11 이상, 표준 라이브러리만. macOS 와 Windows·WSL.

## 설치

```bash
uv tool install --editable .     # 또는 pipx install -e .
mkdir -p ~/.zloop
cp zloop/templates/roles.example.toml ~/.zloop/roles.toml
cp zloop/templates/places.example.toml ~/.zloop/places.toml
```

두 toml 을 자기 저장소·폴더에 맞게 고친다. Node 판 설정이 있으면 `zloop migrate`.

### 훅

`zloop/templates/settings.hooks.json` 의 훅을 `~/.claude/settings.json` 에 더하고, `zloop/templates/githooks/` 를 git 의 `core.hooksPath` 자리에 둔다.

- git 가드는 역할이 없는 세션에도 걸린다(위험한 git·`pkill`, push 승인 관문).
- 나머지 점검은 역할 세션에만 걸린다.

### 하루 점검 타이머(07:30)

```bash
zloop timer             # 쓸 파일을 보기만
zloop timer --install   # launchd(macOS) 또는 systemd --user 에 설치
```

`zloop daily` = 지시 점검(`claude -p` 호출) → 트리 맞춤 → 문서 정리 → codex 정리. `--dry` 는 바꾸지 않고 모델도 안 부른다.

## 명령

| 명령 | 하는 일 |
|---|---|
| `session` · `channel` | 역할 세션 띄우기·인계·재개, 세션 사이 파일 채널 |
| `ledger` · `order` | 결정 장부·기억·실수 기록, 끝 조건 있는 지시 장부 |
| `pc` | 메모리·디스크 점검, 무거운 작업 자리, 사본 맞추기 |
| `plan` · `push` | 고치기 전 계획 한 줄, push 계획 줄과 위임 |
| `suite` · `suite-merge` | 저장소 사본에서 시험 묶음, 머지 전 묶음 |
| `review` | codex 외부 검토 감시기·대기·정리 |
| `docs` | 설계 문서 틀·검사·영향 범위, 팀원 전달 문서, 독자 검토 회차 |
| `daily` · `tidy` · `tree-sync` · `cleanup` | 하루 점검과 정리 |

## 시험 묶음 설정

저장소에 `.zloop-suite.toml` 을 둔다. 보기: `zloop/templates/suite.python.toml`, `suite.node.toml`. 예산을 넘기면 exit 3 — 같은 명령을 다시 부르면 이어 간다.

## 템플릿

`zloop/templates/` 의 `charter/` · `agents/` · `skills/` · `vault_skills/` 를 `~/.claude/` 아래 필요한 자리에 복사해 쓴다.

## 개발

```bash
uv venv && uv pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

`ZLOOP_OLD_REPO` 를 주면 Node 판과 맞대는 시험도 돈다.
