"""아침 점검 — 어제 열고 닫은 수와 오래 열린 지시."""
import json
from datetime import datetime, timedelta

from ..core import paths, worklog
from . import orders

OLD_DAYS = 3


def yesterday():
    return (datetime.now(worklog.KST) - timedelta(days=1)).strftime("%Y-%m-%d")


def count(day=None):
    day = day or yesterday()
    events, found = orders.events(), orders.state()

    def on(kind):
        return sum(e["kind"] == kind and e["ts"][:10] == day for e in events)

    # 보류는 일부러 멈춘 것 — 밀린 일로 안 셈
    live = [o for o in found if o["open"] and o["status"] != "held"]
    end = datetime.fromisoformat(f"{day}T23:59:59+09:00")
    old = [o["id"] for o in live if end - datetime.fromisoformat(o["ts"]) >= timedelta(days=OLD_DAYS)]
    return {"day": day, "opened": on("add"), "done": on("done"), "dropped": on("drop"), "open": len(live),
            "old3": len(old), "old_ids": old, "held": sum(o["open"] and o["status"] == "held" for o in found),
            "unassigned": sum(not o.get("who") for o in live), "slips": len(orders.slips())}


def line(r):
    return (f"{r['day'][5:]} 연 {r['opened']} · 닫음 {r['done']} · 버림 {r['dropped']} · 열린 {r['open']}"
            f"({OLD_DAYS}일 넘음 {r['old3']} · 보류 {r['held']}) · 배정 대기 {r['unassigned']} · 미루기 청 {r['slips']}")


def save(r):
    path = paths.state("daily_orders.jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
