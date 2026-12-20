"""git commit-msg: 역할 세션의 커밋은 지난 커밋 뒤 의도 기록이 있어야 함."""
from pathlib import Path

from ..core import worklog
from ..session import roles
from . import common

REPLAY = ["rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"]


def main(message_file, env, cwd):
    """(종료 코드, 표준 오류 글)."""
    sid = env.get("CLAUDE_CODE_SESSION_ID")
    role = (roles.read_rec(sid) or {}).get("role") if sid and env.get("CLAUDECODE") else None
    if not role:
        return 0, ""
    urls = [line.split()[1] for line in (common.git(cwd, "remote", "-v") or "").split("\n") if line]
    if not any(not common.LOCAL_REMOTE.match(u) for u in urls):
        return 0, ""
    for name in REPLAY:
        path = common.git(cwd, "rev-parse", "--git-path", name)
        if path and Path(cwd, path).exists():
            return 0, ""
    tree = common.git(cwd, "write-tree")
    if tree and tree == common.git(cwd, "rev-parse", "-q", "--verify", "HEAD^{tree}"):
        return 0, ""
    records = worklog.read_session(sid)
    last = max((i for i, r in enumerate(records) if r.get("kind") == "commit"), default=-1)
    intent = next((r for r in reversed(records[last + 1:]) if r.get("kind") == "intent"), None)
    try:
        subject = next((x for x in Path(message_file).read_text(encoding="utf-8").split("\n") if x.strip() and x[0] != "#"), "")
    except (OSError, UnicodeError):
        subject = ""
    payload = {"session_id": sid}
    if not intent:
        common.guard(payload, "의도 없는 커밋", "deny", subject[:200], role)
        return 1, ("\n커밋 막힘 — 지난 커밋 뒤 의도 기록이 없음\n"
                   "  zloop ledger rec intent '<무엇을·왜 — 층·같은 뿌리·검증 자·되돌리는 법>' --for <팀|검증|루프>\n")
    common.record("commit", payload, role, repo=common.git(cwd, "rev-parse", "--show-toplevel"), tree=tree,
                  intent=intent["no"], subject=subject[:200])
    return 0, ""
