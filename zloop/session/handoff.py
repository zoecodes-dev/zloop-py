"""전원 인계서·전원 재개에서 도구 몫: 누가 썼나, 무슨 글을 보내나, 다시 움직였나.

보내기는 세션의 SendMessage 가 함.
"""
import json
from datetime import datetime

from ..core import config, paths, worklog
from . import launch, roles

ACTIVE = ("cmd", "turn", "intent")


def _wanted(names, table):
    return [roles.role_by_name(n, table) or n for n in names] if names else list(table)


def _handover(table, role):
    prefix = table.get(role, {}).get("handover")
    return launch.latest(launch.handover_dirs(), prefix) if prefix else None


def today_start():
    return datetime.now(worklog.KST).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def written(names, since):
    """이름의 날짜가 아니라 고친 시각으로 — 낮에 쓴 판을 마감 판으로 착각하지 않게."""
    table = config.roles()
    out = []
    for role in _wanted(names, table):
        path = _handover(table, role)
        out.append({"role": role, "done": bool(path) and path.stat().st_mtime >= since,
                    "file": path and path.name})
    return out


def resume_plan(names):
    table = config.roles()
    out = []
    for role in _wanted(names, table):
        path = _handover(table, role)
        out.append((role, f"재개 — 인계서 §0 을 읽고 이어서: {path}" if path
                    else "재개 — 인계서 없음, 마지막 일을 이어서(손에 든 일이 없으면 lead 에 물음)"))
    return out


def moved(names, since):
    """since 뒤에 명령·턴·의도 기록이 있는 역할."""
    want = _wanted(names, config.roles())
    seen = set()
    for day in sorted(paths.state("days").glob("*.jsonl"))[-2:]:
        for line in day.read_text(encoding="utf-8").split("\n"):
            try:
                r = json.loads(line)
                if r.get("kind") in ACTIVE and datetime.fromisoformat(r["ts"]).timestamp() >= since:
                    seen.add(r.get("role"))
            except (ValueError, KeyError, TypeError, AttributeError):
                pass  # 쓰다 끊긴 줄
    return {role: role in seen for role in want}
