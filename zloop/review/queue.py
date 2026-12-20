"""회신 없는 질의와 지금 도는 질의."""
import json
import re

from . import codex_watcher as cw

QUERY, REPLIES = "질의_codex_", ("회신_codex_", "회신_반증_")
RESTART = {"initialized", "started", "stopped", "fatal"}


def events(channel=None):
    try:
        lines = cw.events_path(channel).read_text(encoding="utf-8").split("\n")
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def _fits(query, reply):
    return reply == query or bool(re.fullmatch(re.escape(query) + r"(_[0-9a-f]{6,})+", reply))


def pending(channel, since=None):
    """회신 없는 질의, 오래된 것부터. 회신 이름은 가장 긴 질의 이름에 붙임."""
    names = [p.name for p in channel.glob("*.md")]
    queries = [n for n in names if n.startswith(QUERY) and (not since or n[len(QUERY):][:8] >= since)]
    stems = [n[len(QUERY):-3] for n in queries]
    done = {e.get("query_path", "").rsplit("/", 1)[-1] for e in events(channel) if e.get("event") == "succeeded"}
    for name in names:
        for prefix in REPLIES:
            if name.startswith(prefix):
                if hits := [s for s in stems if _fits(s, name[len(prefix):-3])]:
                    done.add(f"{QUERY}{max(hits, key=len)}.md")
    return sorted((channel / n for n in queries if n not in done), key=lambda p: p.stat().st_mtime)


def running(channel=None):
    last, restarted = {}, ""
    for e in events(channel):
        if not e.get("query_path"):
            if e.get("event") in RESTART:
                restarted = e.get("timestamp", "")
            continue
        last[(e["query_path"], e.get("query_sha256"))] = e
    return [e for e in last.values() if e.get("event") == "started" and e.get("timestamp", "") >= restarted]
