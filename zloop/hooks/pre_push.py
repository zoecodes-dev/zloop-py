"""git pre-push 승인 관문과 `zloop push plan|delegate`. 판정이 죽으면 막음."""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..core import paths, worklog
from . import common

TTL = timedelta(minutes=30)
W = r"(응|ㅇㅇ|ㅇ|네|넵|예|좋아|그래|올려|올려줘|올려 줘|푸시해|푸시 해|푸시해줘|푸시해 줘|진행해|진행해줘|진행해 줘|ok|okay|yes|go)"
YES = re.compile(rf"{W}(\s+{W})?[\s.!~]*", re.I)
CANCEL = re.compile(r"(하지|올리지|푸시하지)\s*마|말아|취소|멈춰|중지|보류|기다려")
PLAN = re.compile(r"PUSH-PLAN [^\n]*브랜치=(\S+) tip=([0-9a-f]{8})")


def _when(line):
    return datetime.fromisoformat(str(line.get("timestamp", "1970-01-01T00:00:00+00:00")).replace("Z", "+00:00"))


def _queued(o):
    a = o.get("attachment") or {}
    return (o.get("type") == "attachment" and not o.get("isSidechain") and a.get("type") == "queued_command"
            and (a.get("origin") or {}).get("kind") == "human")


def human_text(o):
    """사람이 친 글이면 그 글, 아니면 None. `!` 대본·시스템 글은 사람 말이 아님."""
    if _queued(o):
        text = str(o["attachment"].get("prompt") or "")
    elif o.get("type") == "user" and (o.get("origin") or {}).get("kind") == "human" and not o.get("isSidechain"):
        text = common.text_of(o.get("message"))
    else:
        return None
    return text if common.is_human_prompt(text) else None


def said_text(o):
    if o.get("type") != "assistant" or o.get("isSidechain"):
        return ""
    content = (o.get("message") or {}).get("content")
    thinking = [x["thinking"] for x in content if isinstance(x, dict) and x.get("type") == "thinking" and x.get("thinking")] \
        if isinstance(content, list) else []
    return "\n".join(x for x in [common.text_of(o.get("message")), *thinking] if x)


def cancels(text):
    """물음 줄의 「취소」 는 취소가 아님."""
    return any(CANCEL.search(s) for s in re.split(r"(?<=[.!?？\n])", text) if not s.rstrip().endswith(("?", "？")))


def _matches(plans, branch, tip):
    return any(b == branch and t == tip for b, t in plans)


def _plan_only(lines, branch, tip, now):
    for o in reversed(lines):
        if now - _when(o) > TTL:
            break
        text = human_text(o)
        if text is not None and cancels(text):
            return "위임 중이나 계획 뒤 오너 취소 말"
        if plans := PLAN.findall(said_text(o)):
            return None if _matches(plans, branch, tip) else "가장 최근 계획 줄이 이 브랜치·tip 이 아님"
    return "30분 안 계획 줄 없음"


def approval_for(lines, branch, sha, now, delegated):
    """승인이면 None, 아니면 까닭."""
    tip = sha[:8]
    if delegated:
        return _plan_only(lines, branch, tip, now)
    humans = [i for i, o in enumerate(lines) if human_text(o) is not None]
    if not humans:
        return "오너 말 없음"
    last = humans[-1]
    answer = human_text(lines[last]).strip()
    if not YES.fullmatch(answer):
        return "마지막 오너 말이 승인 아님"
    if _queued(lines[last]) and not re.search(r"올려|올리|푸시|push", answer, re.I):
        return "턴 도중 오너 말이 푸시를 안 가리킴"
    if now - _when(lines[last]) > TTL:
        return "승인 30분 지남"
    at, plans = -1, []
    for i in range(last - 1, -1, -1):
        if now - _when(lines[i]) > TTL:
            break
        if plans := PLAN.findall(said_text(lines[i])):
            at = i
            break
    if at < 0:
        return "30분 안 계획 줄 없음"
    if not _matches(plans, branch, tip):
        return "가장 최근 계획 줄이 이 브랜치·tip 이 아님"
    previous = humans[-2] if len(humans) > 1 else -1
    if at > previous:
        return None
    reply = "\n".join(said_text(o) for o in lines[previous + 1:last])
    if tip not in reply and "푸시" not in reply:
        return "바로 앞 답이 이 푸시를 말하지 않음"
    for o in lines[at + 1:last]:
        text = human_text(o)
        if text is not None and (cancels(text) or common.is_correction(text)):
            return "계획 뒤 오너 말에 취소·교정 — 계획부터 다시"
    return None


def _delegation_file():
    return paths.state("push_delegation.json")


def delegation(now):
    """위임 시간 창 안이면 참."""
    try:
        d = json.loads(_delegation_file().read_text(encoding="utf-8"))
        if now < datetime.fromisoformat(d["since"]):
            return None
        if d.get("until"):
            return d if now < datetime.fromisoformat(d["until"]) else None
        hour = now.astimezone(worklog.KST).hour
        return d if d["daily"][0] <= hour < d["daily"][1] else None
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def delegate(until=None, daily=None, off=False, now=None):
    """승인 없이 계획 줄만으로 올리는 시간 창. 사람 터미널에서만 부름."""
    now = (now or datetime.now(timezone.utc)).astimezone(worklog.KST)
    if off:
        _delegation_file().unlink(missing_ok=True)
        return "위임 끔"
    record = {"since": now.isoformat()}
    if daily:
        start, end = (int(x) for x in daily.split("-"))
        record["daily"] = [start, end]
    elif until:
        hour, minute = (int(x) for x in until.split(":"))
        end = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        record["until"] = (end if end > now else end + timedelta(days=1)).isoformat()
    else:
        raise ValueError("--until HH:MM 또는 --daily 시작-끝 또는 --off")
    path = _delegation_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, json.dumps(record))
    return f"위임 {record.get('until') or daily}"


def plan_line(cwd, remote="origin"):
    branch = common.git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    sha = common.git(cwd, "rev-parse", "HEAD")
    if not sha or branch == "HEAD":
        raise ValueError("가지를 못 읽음")
    count = common.git(cwd, "rev-list", "--count", f"{remote}/{branch}..HEAD")
    return f"PUSH-PLAN 원격={remote} 브랜치={branch} tip={sha[:8]}" + (f" · 새 커밋 {count}" if count else " · 새 가지")


def find_transcript(env, sid):
    if not re.fullmatch(r"[\w-]+", sid or ""):
        return None
    root = Path(env.get("CLAUDE_CONFIG_DIR") or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude", "projects")
    return next(iter(root.glob(f"*/{sid}.jsonl")), None)


def ask_tty(need):
    try:
        tty = open("/dev/tty", "r+")
    except OSError:
        return False
    with tty:
        for ref, sha, why in need:
            tty.write(f"\n푸시 확인 — {ref} {sha[:8]} ({why})\n올리려면 앞 8자리를 치세요: ")
            tty.flush()
            if tty.readline().strip() != sha[:8]:
                return False
    return True


def main(args, stdin, env, cwd, now, ask):
    """(종료 코드, 표준 오류 글)."""
    remote, url = (list(args) + ["", ""])[:2]
    sid = env.get("CLAUDE_CODE_SESSION_ID")

    def record(allow, **fields):
        common.record("push", {"session_id": sid}, url=worklog.mask(url), allow=allow, **fields)

    if common.LOCAL_REMOTE.match(url):
        record(True, via="local")
        return 0, ""
    lines = [line.split() for line in stdin.split("\n") if line.strip()]
    path = find_transcript(env, sid) if sid else None
    said = common.transcript(path) if path else []
    delegated = delegation(now)
    need = []
    for _, local_sha, ref, remote_sha in lines:
        if not local_sha.strip("0"):
            why = "삭제"
        elif not ref.startswith("refs/heads/"):
            why = "브랜치 아님"
        elif remote_sha.strip("0") and common.git(cwd, "merge-base", "--is-ancestor", remote_sha, local_sha) is None:
            why = "강제"
        elif not sid:
            why = "세션 밖"
        elif not path:
            why = "세션 전사 없음"
        else:
            why = approval_for(said, ref.removeprefix("refs/heads/"), local_sha, now, delegated)
        if why:
            need.append((ref, local_sha, why))
    # shortcut: push 전 점검(잠금 묶음·시험)은 suite 단계(7)에서
    refs, shas = [x[2] for x in lines], [x[1] for x in lines]
    if not need:
        record(True, via="plan", remote=remote, cwd=cwd, refs=refs, shas=shas)
        return 0, ""
    outside = not env.get("CLAUDECODE") and not sid
    if outside and ask(need):
        record(True, via="tty", remote=remote, cwd=cwd, refs=refs, shas=shas)
        return 0, ""
    record(False, need=[{"ref": r, "sha": s, "why": w} for r, s, w in need])
    return 1, "\n".join(["", "push 막힘", *(f"  {r} {s[:8]}: {w}" for r, s, w in need), ""])
