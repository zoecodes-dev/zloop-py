"""PermissionRequest·Notification: 사람 입력을 기다린다는 표지. 읽는 쪽은 session/status.py."""
import json
import re

from ..core import paths, worklog
from ..session import status

ASKING = {"permission_prompt", "agent_needs_input", "elicitation_dialog"}


def mark(payload, role, kind, word=""):
    tool, args = payload.get("tool_name"), payload.get("tool_input") or {}
    sid = re.sub(r"[^\w-]", "_", str(payload.get("session_id")))
    path = paths.state("waiting", f"{sid}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not word and args.get("command"):
        word = status.first_word(str(args["command"]))
    worklog.write_atomic(path, json.dumps({"role": role, "kind": kind, "tool": tool, "word": word, "ts": worklog.kst_now(),
                                           "transcript": payload.get("transcript_path")}, ensure_ascii=False))


def check(payload, role):
    if payload.get("notification_type") is None:
        mark(payload, role, "허락")
    elif payload["notification_type"] in ASKING:
        mark(payload, role, "물음")
