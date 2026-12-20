"""PreToolUse Agent: 동시에 도는 서브에이전트 상한(기본 2)."""
import json
import re

from ..core import config
from . import common

HINT = re.compile(r"agentId|resumedAgentId|agent-message|task-notification")


def cap():
    n = config.places().get("agent_cap")
    return n if isinstance(n, int) and n >= 1 else 2


def agents(path):
    """(도는 번호, 아는 번호)."""
    running = {}
    try:
        lines = open(path, encoding="utf-8", errors="replace")
    except (OSError, TypeError):
        return [], set()
    with lines:
        for line in lines:
            if not HINT.search(line):
                continue
            try:
                o = json.loads(line)
                queued = None
                if o.get("type") == "attachment" and o.get("attachment", {}).get("type") == "queued_command":
                    queued = o["attachment"].get("prompt")
                elif o.get("type") == "queue-operation" and o.get("operation") == "enqueue":
                    queued = o.get("content")
                if o.get("type") != "user" and queued is None:
                    continue
                result = o.get("toolUseResult")
                if isinstance(result, dict):
                    if result.get("status") == "async_launched" and result.get("agentId"):
                        running[result["agentId"]] = True
                    if result.get("resumedAgentId"):
                        running[result["resumedAgentId"]] = True
                text = str(queued) if queued is not None else common.text_of(o.get("message"))
                for who in re.findall(r'<agent-message from="([^"]+)">|<task-notification>\s*<task-id>([^<]+)</task-id>', text):
                    done = who[0] or who[1]
                    if done in running:
                        running[done] = False
            except (ValueError, AttributeError, KeyError):
                pass
    return [k for k, on in running.items() if on], set(running)


def over(payload):
    """상한을 넘기게 되면 도는 번호들."""
    running, known = agents(payload.get("transcript_path"))
    to = (payload.get("tool_input") or {}).get("to")
    adds = payload.get("tool_name") == "Agent" or (payload.get("tool_name") == "SendMessage" and to in known and to not in running)
    return running if adds and len(running) >= cap() else None


def check(payload, role):
    running = over(payload)
    if not running:
        return None
    common.guard(payload, "동시 서브에이전트 상한", "deny", " ".join(running), role)
    return {"deny": f"서브에이전트 {len(running)}개가 돌고 있음 — 상한 {cap()}. 하나가 끝난 뒤 다시"}
