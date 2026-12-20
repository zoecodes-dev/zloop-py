"""roles.toml 의 역할과 세션 → 역할."""
import json
import os
import time
from pathlib import Path

from ..core import config, paths, worklog

RECHECK_SECONDS = 600
TAIL_BYTES = 2 * 1024 * 1024  # 이름 바꾸기는 전사 뒤쪽


def role_by_name(name, table=None):
    if not name:
        return None
    table = config.roles() if table is None else table
    for role, r in table.items():
        if name == role or name in r.get("names", []):
            return role
    return None


def role_conf(role, table=None):
    r = (config.roles() if table is None else table).get(role, {})
    return {**r, "stop": r.get("stop") or "block", "send": r.get("send") or "record"}


def title_from_transcript(path):
    if not path:
        return None
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(-min(f.tell(), TAIL_BYTES), os.SEEK_END)
            lines = f.read().decode("utf-8", "replace").split("\n")
    except OSError:
        return None
    title = None
    for line in lines:
        if "custom-title" in line or "agent-name" in line:
            try:
                record = json.loads(line)
                title = record.get("customTitle") or record.get("agentName") or title
            except (ValueError, AttributeError):
                pass
    return title


def _session_file(sid):
    return paths.state("sessions", f"{Path(sid).name}.json")


def read_rec(sid):
    try:
        return json.loads(_session_file(sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def remember(sid, record):
    path = _session_file(sid)
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, json.dumps(record, ensure_ascii=False))


def role_of(payload):
    """훅 입력의 세션 역할. 환경 변수는 안 봄 — 헤드리스 자식이 물려받음."""
    sid = payload.get("session_id")
    if not sid:
        return None
    record = read_rec(sid)
    if record and record.get("role"):
        return record["role"]
    title, now = payload.get("session_title"), time.time()
    if record and not title and now - record.get("checked", 0) < RECHECK_SECONDS:
        return None
    table = config.roles()
    role = role_by_name(title, table) or role_by_name(title_from_transcript(payload.get("transcript_path")), table)
    remember(sid, {"role": role, "title": title, "checked": now})
    return role
