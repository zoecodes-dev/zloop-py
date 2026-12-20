"""who: 역할 세션이 지금 일하나. waiting: 사람 입력을 기다리는 세션."""
import json
import os
import re
import subprocess
from datetime import datetime, timedelta

from ..core import paths, worklog
from ..pc.mem_guard import elapsed_seconds

QUIET_MIN, SUB_MIN, MARK_STALE_MIN = 3, 10, 30


def _when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def records(now):
    out = []
    for day in sorted({worklog.kst_date(now - timedelta(hours=2)), worklog.kst_date(now)}):
        try:
            text = paths.state("days", f"{day}.jsonl").read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        for line in text.split("\n"):
            try:
                r = json.loads(line)
                if r.get("role") and r.get("ts"):
                    out.append(r)
            except (ValueError, AttributeError):
                pass
    return out


def first_word(command):
    """셸 명령에서 무엇이 도는지만. 인자는 비밀 글이 섞여 안 남김."""
    c = command.strip()
    previous = None
    while previous != c:
        previous = c
        c = re.sub(r"^(cd|set|export|source|\.)\s+[^;&|]*(&&|;)\s*", "", c)
        c = re.sub(r"""^[A-Za-z_]\w*=("[^"]*"|'[^']*'|\S*)\s+""", "", c)
        c = re.sub(r"^(time|if|!)\s+|^[{(]\s*", "", c)
        if re.match(r"(for|while|until|select)\b", c):
            body = re.search(r"\bdo\s+([\s\S]*)$", c)
            if not body:
                return "반복"
            c = body.group(1)
    words = [re.sub(r"[;&|)}]+$", "", w) for w in c.split()[:2]] + ["", ""]
    word, following = words[0], words[1]
    if "=" in word:
        return ""
    if re.fullmatch(r"bash|sh|node|python3?", word) and following and not following.startswith("-"):
        return f"{word} {following.split('/')[-1]}"[:40]
    return word.split("/")[-1][:40]


def shells_from(ps_text):
    """claude -n <역할> 의 자식 셸 가운데 가장 오래 도는 것. -n 없이 띄운 세션은 못 짝지음."""
    rows = [m.groups() for line in ps_text.splitlines()
            if (m := re.match(r"\s*(\d+)\s+(\d+)\s+([\d:-]+)\s+(.*)", line))]
    role_of_pid = {}
    for pid, _, _, args in rows:
        m = re.search(r"(?:^|/)claude\s.*?\s-n\s+(\S+)", args)
        if m:
            role_of_pid[pid] = m.group(1)
    out = {}
    for _, parent, elapsed, args in rows:
        role = role_of_pid.get(parent)
        if not role or "shell-snapshots" not in args:
            continue
        command = re.search(r"eval '([^']*)", args)
        shell = {"min": elapsed_seconds(elapsed) // 60, "word": first_word(command.group(1) if command else "")}
        if role not in out or out[role]["min"] < shell["min"]:
            out[role] = shell
    return out


def _ps(columns):
    try:
        return subprocess.run(["ps", "-A", "-ww", "-o", columns], capture_output=True, text=True,
                              check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def shells():
    return shells_from(_ps("pid=,ppid=,etime=,args="))


def who(recs, running, now):
    """조용하고, 도는 서브에이전트·셸이 없을 때만 resume 가능 — resume 하면 그 셸이 끊김."""
    by = {}
    for r in recs:
        t = _when(r["ts"])
        entry = by.setdefault(r["role"], {"last": t, "subs": set()})
        entry["last"] = max(entry["last"], t)
        if r.get("agent") and now - t < timedelta(minutes=SUB_MIN):
            entry["subs"].add(r["agent"])
    out = []
    for role, entry in sorted(by.items(), key=lambda item: item[1]["last"], reverse=True):
        ago = round((now - entry["last"]).total_seconds() / 60)
        shell = running.get(role)
        out.append({"role": role, "ago": ago, "subs": len(entry["subs"]), "shell": shell,
                    "ok": ago >= QUIET_MIN and not entry["subs"] and not shell})
    return out


def line(row):
    shell = row["shell"]
    running = f" · 셸 {shell['min']}분째{' — ' + shell['word'] if shell['word'] else ''}" if shell else ""
    return (f"{row['role']} · 마지막 활동 {row['ago']}분 전 · 서브에이전트 {row['subs']}{running}"
            f" · {'resume 가능' if row['ok'] else '기다림'}")


def live_sessions():
    """켜진 claude 의 -n 역할과 --resume 세션 번호. 못 읽으면 None."""
    text = _ps("args=")
    if not text:
        return None
    out = set()
    for args in text.splitlines():
        if re.search(r"(?:^|/)claude\s", args):
            out.update(re.findall(r"\s(?:-n|--resume)\s+(\S+)", args))
    return out


def waiting(now, live=None):
    """허락·물음 표시(state/waiting). 표시 뒤 대화 기록이 다시 쓰였으면 풀린 것."""
    # shortcut: 턴 끝에 글로 물은 것은 Stop 훅 기록이 있어야 함, 훅 단계(6)에서 더함
    live = live_sessions() if live is None else live
    out = []
    for path in paths.state("waiting").glob("*.json"):
        try:
            r = json.loads(path.read_text(encoding="utf-8"))
            at = _when(r["ts"])
        except (OSError, ValueError, KeyError):
            continue
        try:
            if r.get("transcript") and os.stat(r["transcript"]).st_mtime > at.timestamp() + 2:
                continue
        except OSError:
            pass
        minutes = round((now - at).total_seconds() / 60)
        # 표시는 지우는 훅이 없음 — 오래된 것은 버림
        if minutes >= MARK_STALE_MIN:
            continue
        out.append({**r, "sid": path.stem, "min": minutes})
    return sorted(out, key=lambda x: x["ts"])
