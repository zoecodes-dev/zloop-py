"""PreToolUse AskUserQuestion: 오너에게 가는 물음은 종류 표지를 달고 옴. lead 는 그대로 물음."""
import re

from . import common

TAG = re.compile(r"\s*\[(결정|푸시|PR|손|오너 결정|관문)\]")


def check(payload, role):
    if role == "lead" or not common.is_dev_scope(payload):
        return None
    questions = (payload.get("tool_input") or {}).get("questions") or []
    texts = [(str(q.get("question", "")), " ".join(str(o.get("description", "")) for o in q.get("options", []))) for q in questions]
    bad = [q for q, extra in texts
           if not (tag := TAG.match(q)) or (tag[1] == "결정" and "대조:" not in q + extra)]
    if not bad:
        if any(re.match(r"\s*\[(결정|푸시)\]", q) and not re.search(r"장부 ?\d", q + extra) for q, extra in texts):
            common.record("ask_no_ledger", payload, role)
        return None
    common.guard(payload, "표지 없는 오너 물음", "deny", bad[0], role)
    return {"deny": "오너 물음은 [결정|푸시|PR|손|오너 결정|관문] 표지로 시작하고, [결정] 은 「대조:」 로 장부·기억과 맞춰 본 것을 적기. "
                    f"범위 안 일이면 묻지 말고 하기 — 걸린 물음: {bad[0][:80]}"}
