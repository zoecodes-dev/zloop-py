"""`zloop hook <이벤트>` 하나가 그 이벤트의 검사를 차례로 부름. 검사가 죽으면 막지 않고 지나감."""
import json
import os
import sys
from datetime import datetime, timezone

from ..core import worklog
from ..session import roles
from . import (agent_cap, ask_guard, charter, commit_gate, git_guard, health, model_gate, owner_docs, perm_log, post_tool,
               pre_push, root_sweep, send_check, session_start, stop, subagent_start, user_prompt, waiting_mark)

FILE_TOOLS = {"Bash", "Monitor", "Write", "Edit", "NotebookEdit"}
BEFORE = [(FILE_TOOLS, git_guard.check), ({"Agent", "Workflow"}, model_gate.check), ({"Edit"}, root_sweep.check),
          ({"AskUserQuestion"}, ask_guard.check), ({"Agent"}, agent_cap.check), ({"SendMessage", "SubagentHandback"}, send_check.check)]
AFTER = [({"Bash", "Monitor"}, post_tool.check), ({"Write", "Edit", "Bash"}, root_sweep.after)]
# 이벤트 → (Claude 이름, [(도구, 검사)])
CLAUDE = {
    "session-start": ("SessionStart", [(None, x) for x in (session_start.check, health.at_start, charter.check, owner_docs.check)]),
    "prompt": ("UserPromptSubmit", [(None, user_prompt.check)]),
    "pre-tool": ("PreToolUse", BEFORE),
    "post-tool": ("PostToolUse", AFTER),
    "post-tool-fail": ("PostToolUseFailure", [({"Bash", "Monitor"}, post_tool.check)]),
    "permission": ("PermissionRequest", [(None, perm_log.check), (None, waiting_mark.check)]),
    "notification": ("Notification", [(None, waiting_mark.check)]),
    "subagent-start": ("SubagentStart", [(None, subagent_start.check)]),
    "stop": ("Stop", [(None, stop.check)]),
}
EVENTS = tuple(CLAUDE)
# 되돌릴 수 없는 것을 막는 검사는 역할 없는 세션에도 돎
ALWAYS = {git_guard.check}


def _who(event, payload):
    sid = payload.get("session_id")
    title = payload.get("session_title")
    if sid and title and event in ("session-start", "prompt"):
        role = roles.role_by_name(title)
        roles.remember(sid, {"role": role, "title": title, "checked": datetime.now(timezone.utc).timestamp()})
        return role
    return roles.role_of(payload)


def run(event, payload):
    """(종료 코드, 표준 출력)."""
    name, checks = CLAUDE[event]
    try:
        role = _who(event, payload)
    except Exception as e:
        worklog.log_error(event, e)
        role = None
    found = []
    for tools, check in checks:
        if (tools and payload.get("tool_name") not in tools) or (not role and check not in ALWAYS):
            continue
        try:
            if result := check(payload, role):
                found.append(result)
        except Exception as e:
            worklog.log_error(check.__module__, e)
    out = {}
    system = "\n".join(x["system"] for x in found if x.get("system"))
    if system:
        out["systemMessage"] = system
    denied = [x["deny"] for x in found if x.get("deny")]
    context = "\n\n".join(x["context"] for x in found if x.get("context"))
    if block := [x["block"] for x in found if x.get("block")]:
        out.update(decision="block", reason="\n\n".join(block))
    if denied:
        out["hookSpecificOutput"] = {"hookEventName": name, "permissionDecision": "deny", "permissionDecisionReason": "\n\n".join(denied)}
    elif context:
        out["hookSpecificOutput"] = {"hookEventName": name, "additionalContext": context}
    return 0, json.dumps(out, ensure_ascii=False) if out else ""


def main(event, args):
    """명령줄 진입."""
    if event == "git-commit":
        try:
            code, err = commit_gate.main(args[0], os.environ, os.getcwd())
        except Exception as e:
            worklog.log_error("commit_gate", e)
            code, err = 0, ""
    elif event == "git-push":
        try:
            code, err = pre_push.main(args, sys.stdin.read(), os.environ, os.getcwd(), datetime.now(timezone.utc), pre_push.ask_tty)
        except Exception as e:
            code, err = 1, f"push 막힘 — 판정 실패: {e}\n"
    elif event == "health":
        print(health.check() or "건강 검사 통과")
        return
    else:
        try:
            code, out = run(event, json.loads(sys.stdin.read()))
            sys.stdout.write(out)
        except Exception as e:
            worklog.log_error(event, e)
            code = 0
        sys.exit(code)
    sys.stderr.write(err)
    sys.exit(code)
