"""PostToolUse: 명령에 번호(cmd#)와 종료값을 붙이고, push 가 원격에 닿았는지 봄."""
import re
import subprocess
from datetime import datetime, timedelta

from ..core import worklog
from . import common


def clean(command):
    """heredoc·따옴표·리다이렉션을 지운 뼈대."""
    s = str(command or "").replace("\\\n", " ")
    s = re.sub(r"""<<-?\s*(['"]?)([A-Za-z_]\w*)\1([^\n]*)\n[\s\S]*?\n[ \t]*\2[ \t]*(?=\n|$)""", r" <<H\3", s)
    s = re.sub(r"""'[^']*'|"(?:[^"\\]|\\.)*\"""", "''", s)
    return re.sub(r"\d*>&\d*|&>>?|<&\d*", " ", s).strip()


def last_simple(command):
    parts = [x.strip() for x in re.split(r";|\n|&&", clean(command)) if x.strip()]
    return parts[-1] if parts else ""


def exit_of(payload):
    """모르는 것은 'unknown' — 0 으로 꾸미지 않음."""
    args = payload.get("tool_input") or {}
    if payload.get("tool_name") == "Monitor" or args.get("run_in_background"):
        return "started"
    if payload.get("hook_event_name") == "PostToolUseFailure":
        found = re.search(r"(?:Exit code|exited with code)\s+(\d+)", str(payload.get("error") or ""))
        return int(found[1]) if found else "fail"
    response = payload.get("tool_response")
    if isinstance(response, dict) and response.get("returnCodeInterpretation"):
        return 1
    last = last_simple(args.get("command"))
    if re.search(r"\|\||\|&", last) or re.search(r"(^|[^&])&($|[^&])", last):
        return "unknown"
    pipefail = re.search(r"\bset\s+(?:-[A-Za-z]+\s+)*(?:-o\s+)?pipefail\b|\bset\s+-[A-Za-z]*o\s+pipefail\b", clean(args.get("command")))
    return "unknown" if "|" in last and not pipefail else 0


def push_note(payload, command, code):
    if code != 0 or not re.search(r"\bgit\b[^\n;&|]*\bpush\b", clean(command)):
        return ""
    since = datetime.now(worklog.KST) - timedelta(minutes=10)
    found = [r for r in worklog.read_session(payload.get("session_id"))
             if r.get("kind") == "push" and r.get("allow") and r.get("remote") and r.get("shas")
             and datetime.fromisoformat(r["ts"]) > since]
    if not found:
        return ""
    rec = found[-1]
    listed = common.git(rec.get("cwd") or payload.get("cwd"), "ls-remote", rec["remote"], *rec["refs"])
    if listed is None:
        return "⚠ 올라갔는지 확인 못 함(ls-remote 실패)"
    at = {line.split()[1]: line.split()[0] for line in listed.split("\n") if line}
    bad = [ref for ref, sha in zip(rec["refs"], rec["shas"]) if at.get(ref) != sha]
    return f"⚠ push 했는데 원격에 없음: {' · '.join(bad)}" if bad else f"원격 확인 — {' · '.join(rec['refs'])} 올라감"


def check(payload, role):
    tool, args = payload.get("tool_name"), payload.get("tool_input") or {}
    command = args.get("command")
    if tool not in ("Bash", "Monitor") or not command:
        return None
    code = exit_of(payload)
    no = worklog.next_no()
    worklog.append({"no": no, "ts": worklog.kst_now(), "sid": payload.get("session_id"), "agent": payload.get("agent_id"),
                    "agent_type": payload.get("agent_type"), "role": role, "kind": "cmd", "cwd": payload.get("cwd"), "tool": tool,
                    "cmd": worklog.mask(command), "exit": code, "ms": payload.get("duration_ms"),
                    "err": worklog.mask(str(payload.get("error") or "").split("\n")[0])[:200]})
    if not common.is_dev_scope(payload):
        return None
    return {"context": "\n".join(x for x in [f"cmd#{no} exit={code}", push_note(payload, command, code)] if x)}
