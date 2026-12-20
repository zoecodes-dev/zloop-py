"""SubagentStart: 개발용 서브에이전트에 문체·규칙을 넣고 기록."""
import re

from ..core import config, worklog
from . import common, session_start


def check(payload, role):
    kind = payload.get("agent_type")
    text = ""
    if common.is_dev_type(kind):
        parts = []
        for where, pattern in [(common.places_path("style_md"), r"<!-- 서브에이전트:시작 -->([\s\S]*?)<!-- 서브에이전트:끝 -->"),
                               (common.places_path("rules_role") or str(session_start.TEMPLATES / "rules_role.md"),
                                r"(?m)^## 서브에이전트\n([\s\S]*?)(?=^## |\Z)")]:
            found = re.search(pattern, session_start._read(where))
            if found:
                parts.append(found[1].strip())
        parts.append(config.places().get("brief_constraints") or "")
        text = "\n\n".join(x for x in parts if x)
    common.record("subagent", payload, role, agent=payload.get("agent_id"), agent_type=kind, injected=bool(text))
    return {"context": text} if text else None
