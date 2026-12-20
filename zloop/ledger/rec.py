"""의도·결정·실수·끝 기록."""
import os

from ..core import worklog
from ..session import roles

KINDS = ("intent", "decision", "mistake", "done")
FORS = ("팀", "검증", "루프")


def record(kind, text, by=None, for_whom=None):
    text = (text or "").strip()
    if kind not in KINDS or not text or text.startswith("-"):
        raise ValueError(f"종류는 {'|'.join(KINDS)}, 글은 한 줄")
    if kind == "intent" and for_whom not in FORS:
        raise ValueError(f"intent 는 --for {'|'.join(FORS)} 필요")
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not sid:
        raise ValueError("세션 밖 — Claude 세션의 Bash 에서만")
    number = worklog.next_no()
    worklog.append({"no": number, "ts": worklog.kst_now(), "sid": sid, "role": (roles.read_rec(sid) or {}).get("role"),
                    "kind": kind, "text": worklog.mask(text), "by": by, **({"for": for_whom} if for_whom else {})})
    return number
