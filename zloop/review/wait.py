"""질의 하나의 회신을 기다림. 배경으로 돌리면 끝날 때 알림."""
import calendar
import time
from pathlib import Path

from . import codex_watcher as cw
from . import queue


def _find(query, digest, since):
    for e in reversed(queue.events(query.parent)):
        if e.get("query_path") != str(query) or e.get("query_sha256") != digest:
            continue
        if e["event"] == "succeeded":
            return e
        if e["event"] == "failed" and calendar.timegm(time.strptime(e["timestamp"], "%Y-%m-%dT%H:%M:%SZ")) >= since:
            return e
    return None


def wait(query, timeout=3900, poll=10.0):
    """(0 회신 | 1 감시기 실패 | 3 시간 넘김, 글)."""
    query = Path(query).resolve(strict=True)
    since = int(time.time())
    end = time.monotonic() + timeout
    while True:
        if e := _find(query, cw.sha256_file(query), since):
            if e["event"] == "succeeded":
                return 0, f"회신 {e['response_path']}"
            return 1, f"감시기 실패: {e.get('error') or '(사유 없음)'} — {query}"
        if time.monotonic() >= end:
            return 3, f"시간 넘김 {timeout}초 — {query}"
        time.sleep(min(poll, max(0.0, end - time.monotonic())))
