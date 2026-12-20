"""하루 한 번: 오너 말 가운데 장부에 없는 지시를 찾고, 지시의 끝 조건을 다시 잼. 코드는 안 고침."""
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..core import config, paths, worklog
from ..orders import daily, orders

VERIFY_TOOLS = "Read,Grep,Glob,Bash(git log:*),Bash(git show:*),Bash(git grep:*)"
MAX_VERIFY = 20


def utterances(since):
    """사람이 직접 친 말만(훅·알림이 넣은 것은 뺌)."""
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude", "projects")
    out = []
    for path in root.glob("*/*.jsonl"):
        if path.stat().st_mtime < since.timestamp():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
            try:
                row = json.loads(line)
                human = row["type"] == "user" and row["origin"]["kind"] == "human" and not row.get("isSidechain")
                at = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
                content = row["message"]["content"]
            except (ValueError, KeyError, TypeError):
                continue
            if not isinstance(content, str):
                content = "\n".join(x.get("text", "") for x in content if x.get("type") == "text")
            content = content.strip()
            if human and at >= since and content and not content.startswith("<"):
                out.append({"sid": path.stem[:8], "text": worklog.mask_lines(content[:600])})
    return out


def _ask(repo):
    def ask(kind, prompt):
        extra = ["--allowedTools", VERIFY_TOOLS] if kind == "verify" else []
        got = subprocess.run(["claude", "-p", "--model", "opus", *extra], input=prompt, capture_output=True, text=True,
                             cwd=repo, timeout=1800)
        if got.returncode:
            raise ValueError(f"모델 호출 실패({kind}) exit {got.returncode}: {got.stderr[-300:]}")
        text = got.stdout
        start = min((i for i in (text.find("["), text.find("{")) if i >= 0), default=-1)
        if start < 0:
            raise ValueError("모델 답에 JSON 없음")
        return json.loads(text[start:max(text.rfind("]"), text.rfind("}")) + 1])

    return ask


def _short(value, n):
    return " ".join(str(value or "").split())[:n]


def _classify(utter, found):
    return "\n".join([
        "너는 오너 지시 장부 점검자다. [발화]는 오너가 지난 하루 작업 세션에 한 말이다.",
        "발화마다 할 일을 시키는 지시인지 가르고, 지시면 [장부]의 어느 항목과 같은 일인지 고른다.",
        "- 지시 아님: 물음·감상·승인 한마디·잡담. 물음 안에 할 일이 있으면 지시",
        "- 맞는 항목이 없으면 order 는 null, text 는 오너 낱말을 살린 한 줄, end 는 잴 수 있는 끝 상태 한 줄",
        "- kind: 수리(동작·규칙을 바꿈) / 일회성(그 자리에서 끝남)",
        '답은 JSON 배열만: [{"L":번호,"directive":true,"kind":"수리","order":null,"text":"…","end":"…"}]',
        "", "[장부]", *(f"{o['id']} | {_short(o['text'], 200)} | 끝: {_short(o['end'], 150)}" for o in found),
        "", "[발화]", *(f"L{i} [{u['sid']}] {_short(u['text'], 600)}" for i, u in enumerate(utter, 1))])


def _verify(targets):
    return "\n".join([
        "너는 지시 반영 점검자다. 지금 작업 디렉터리의 저장소를 읽기만 한다.",
        "지시마다 끝 조건이 지금 저장소에서 맞는지 확인한다. 판정: 맞음·진행 중·빠짐·되돌려짐·판정불가",
        '답은 JSON 배열만: [{"id":"O1","verdict":"맞음","why":"근거 한 줄"}]',
        "", "[지시]",
        *(f"{o['id']} | {'열림' if o['open'] else '닫힘'} | {_short(o['text'], 400)} | 끝: {_short(o['end'], 300)}" for o in targets)])


def run(ask=None, repo=None, hours=24, dry=False):
    places = config.places()
    repo = repo or os.path.expanduser(places.get("repo") or str(Path.home()))
    ask = ask or _ask(repo)
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    found = [o for o in orders.state() if o["status"] != "dropped"]
    utter = utterances(since)
    out = {"utter": len(utter), "added": [], "checked": [], "errors": []}
    if utter:
        try:
            out["added"] = [{"text": a["text"], "end": a["end"]} for a in ask("classify", _classify(utter, found))
                            if a.get("directive") and not a.get("order") and a.get("text") and a.get("end")
                            and a.get("kind") != "일회성"]
        except (ValueError, subprocess.SubprocessError, OSError) as e:
            out["errors"].append(str(e))
    unchecked = []
    for o in found:
        if not o.get("check"):
            unchecked.append(o)
            continue
        got = subprocess.run(["bash", "-c", o["check"]], cwd=repo, capture_output=True, text=True, timeout=120)
        if got.returncode and not o["open"]:
            unchecked.append(o)  # 닫힌 지시의 검사 실패는 모델이 다시 봄
            continue
        out["checked"].append({"id": o["id"], "verdict": "아직 안 됨" if got.returncode else "맞음",
                               "why": f"검사 exit {got.returncode}"})
    if targets := sorted(unchecked, key=lambda o: o["ts"], reverse=True)[:MAX_VERIFY]:
        try:
            out["checked"] += [a for a in ask("verify", _verify(targets)) if a.get("id") in {o["id"] for o in targets}]
        except (ValueError, subprocess.SubprocessError, OSError) as e:
            out["errors"].append(str(e))
    if not dry:
        out["page"] = str(_write(out, places))
    return out


def _write(out, places):
    day = worklog.kst_date().replace("-", "")
    folder = places.get("report_dirs", {}).get("owner_review")
    path = Path(folder).expanduser() / f"{day}_지시반영_점검.md" if folder else paths.state("order_audit", f"{day}.md")
    missing = [o for o in out["checked"] if o.get("verdict") in ("빠짐", "되돌려짐")]
    lines = [f"# 지시 반영 점검 {day}", "", f"- {daily.line(daily.count())}", "",
             "## 장부에 없는 지시 후보 — 열지 않음", "", *([f"- {a['text']} — 끝: {a['end']}" for a in out["added"]] or ["- 없음"]),
             "", "## 빠지거나 되돌려진 지시", "", *([f"- {o['id']} {_short(o.get('why'), 120)}" for o in missing] or ["- 없음"]),
             "", "## 다시 본 지시", "", "| 지시 | 판정 | 근거 |", "|---|---|---|",
             *(f"| {o['id']} | {o.get('verdict')} | {_short(o.get('why'), 120)} |" for o in out["checked"])]
    lines += ["", "## 오류", "", *(f"- {e}" for e in out["errors"])] if out["errors"] else []
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, "\n".join(lines) + "\n")
    return path
