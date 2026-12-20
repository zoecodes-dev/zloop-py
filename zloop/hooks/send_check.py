"""PreToolUse SendMessage·SubagentHandback: 없는 것을 근거로 보내거나 번호 없이 넘기는 것을 막음."""
import json
import os
import re
from pathlib import Path

from ..core import paths, worklog
from ..orders import orders
from ..session import roles
from . import agent_cap, common, stop

HEX = re.compile(r"(?<![\w/.-])(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}(?![\w/.])")
DIGEST = re.compile(r"(?<![\w가-힣])(?:(md5|sha\d+|digest|seed|key|patch-id|tx)\W{0,4}(?:[0-9a-f]{6,40}\s*[·,]\s*)*|(?:pin|핀)\W{0,4})$", re.I)
ORDER_ID = re.compile(r"(?<![\w-])O\d{4,7}(?!\d)")
HANDOFF = re.compile(r"(미착수|우리 몫|후속 담당|재현 담당|다음에 (보|고치|확인|다시))")
HAS_ID = re.compile(r"(?<![\w-])O\d{4,7}(?!\d)|장부 ?\d{1,4}(?!\d)|\(지시 아님\)")
RELAY = re.compile(r"전언|보고(\s*[:：]|에|로|상|대로|한|된|받)|회신|에 따르면|라고 함|주장")
OTHER, FAIL_TALK = "남의 기록", re.compile(r"실패(?!\s*[=:]?\s*0\b)|exit\s*[1-9]|\bRED\b|막힘(?!\s*=\s*0)|안 ?됨|\bfail(?!\s*[=:]?\s*0\b)|\b0/\d+")


def missing_hashes(text, cwd):
    """어느 저장소에도 없는 커밋 해시. 세션 번호는 뺌."""
    t = re.sub(r"\S*/\S*", " ", text)
    found = dict.fromkeys(m[0] for m in HEX.finditer(t)
                          if not (12 < len(m[0]) < 40) and not DIGEST.search(t[max(0, m.start() - 80):m.start()]))
    repos = [r for r in (cwd, common.places_path("main"), os.environ.get("ZLOOP_HASH_REPO")) if r]
    left = [h for h in found if not any(common.git(r, "cat-file", "-e", h) is not None for r in repos)]
    if left:
        projects = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
        sessions = [p.name for p in projects.glob("*/*.jsonl")]
        left = [h for h in left if not any(s.startswith(h) for s in sessions)]
    return left


def command_records(numbers, days=3):
    """최근 며칠의 cmd 기록."""
    out = []
    for f in sorted(paths.state("days").glob("*.jsonl"))[-days:]:
        for line in f.read_text(encoding="utf-8", errors="replace").split("\n"):
            if '"kind":"cmd"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("no") in numbers:
                out.append({**r, "day": f.stem})
    return out


def missing_channels(text):
    folder = common.places_path("channels")
    if not folder:
        return []
    base = Path(folder, "세션")
    return [n for n in dict.fromkeys(re.findall(r"채널/세션/([^\s/]+\.md)", text))
            if not (base / n).exists() and not list(base.glob(f"지난/*/{n}"))]


def loose_handoffs(text):
    out, fence = [], False
    for raw in text.split("\n"):
        if re.match(r"\s*```", raw):
            fence = not fence
            continue
        line = raw.strip()
        said = re.sub(r"「[^」]*」", "", line)
        if not fence and not line.startswith("#") and HANDOFF.search(said) and not HAS_ID.search(line):
            out.append(line[:120])
    return out


def referenced_docs(text):
    """본문이 가리키는 채널 md."""
    folder = common.places_path("channels")
    found = dict.fromkeys(re.findall(r"""(/[^\s`'"]+?\.md)(?=[\s`'"),]|$)""", text))
    return [Path(f) for f in found if folder and f.startswith(f"{folder}/") and Path(f).is_file()]


def reference_warnings(text, records, sid):
    out = []
    for no in dict.fromkeys(int(n) for n in re.findall(r"cmd#(\d+)", text)):
        found = [r for r in records if r["no"] == no]
        if not found:
            continue
        r = next((x for x in found if x.get("sid") == sid), found[0])
        near = text[max(0, text.find(f"cmd#{no}") - 40):text.find(f"cmd#{no}") + 40]
        if r.get("sid") != sid and OTHER not in near and not (r.get("role") and r["role"] in near):
            out.append(f"cmd#{no} 은 남의 세션({r.get('role') or '?'}) 실행")
        if isinstance(r.get("exit"), int) and r["exit"] != 0 and not FAIL_TALK.search(near):
            out.append(f"cmd#{no} 은 실패한 실행(exit {r['exit']})")
    return out


def check(payload, role):
    args = payload.get("tool_input") or {}
    if args.get("message") is None or not common.is_dev_scope(payload):
        return None
    text, tool, sid = str(args["message"]), payload.get("tool_name"), payload.get("session_id")

    def deny(what, detail, reason):
        common.guard(payload, what, "deny", detail, role)
        return {"deny": reason}

    if ghost := missing_hashes(text, payload.get("cwd")):
        return deny("없는 해시 전송", " ".join(ghost), f"본문의 커밋 해시가 어느 저장소에도 없음: {' · '.join(ghost)} — git 출력에서 그대로 옮기기")
    if lost := missing_channels(text):
        return deny("없는 채널 경로 전송", " / ".join(lost), f"본문의 채널 파일이 없음: {' / '.join(lost)}")
    if tool == "SendMessage" and (busy := agent_cap.over(payload)):
        return deny("동시 서브에이전트 상한(깨움)", " ".join(busy), f"서브에이전트 {len(busy)}개가 돌고 있어 더 깨울 수 없음")
    records = worklog.read_session(sid)
    numbers = {int(n) for n in re.findall(r"cmd#(\d+)", text)}
    recent = command_records(numbers) if numbers else []
    known = recent + [r for r in records if r.get("kind") == "cmd"]
    if guessed := sorted(numbers - {r["no"] for r in known}):
        shown = " · cmd#".join(map(str, guessed))
        return deny("없는 명령 번호 전송", shown, f"본문의 cmd#{shown} 가 작업 기록에 없음 — 명령이 끝난 뒤 붙은 번호를 적기")
    ids = {o["id"] for o in orders.state()}
    if unknown := [i for i in dict.fromkeys(ORDER_ID.findall(text)) if i not in ids]:
        return deny("없는 지시 번호 전송", " ".join(unknown), f"본문의 {' · '.join(unknown)} 가 지시 대장에 없음 — zloop order list")
    notes = []
    if wrong := reference_warnings(text, known, sid):
        common.guard(payload, "근거 번호 어긋남", "warn", " / ".join(wrong[:3]), role)
        notes.append(f"⚠ 근거 번호 — {' / '.join(wrong[:3])}(막지 않음)")
    if tool == "SendMessage":
        loose = loose_handoffs(text)
        for doc in referenced_docs(text):
            loose += [f"{doc.name[:40]}: {x}" for x in loose_handoffs(doc.read_text(encoding="utf-8", errors="replace"))]
        if loose:
            return deny("번호 없는 넘김", " / ".join(loose[:3]),
                        f"번호 없는 넘김 {len(loose)} 줄 — {' / '.join(loose[:3])}\n넘기는 일은 zloop order add 로 열고 번호를 같이. 지시가 아니면 (지시 아님)")
    ok, cited = stop.judge(text, records)
    if not ok:
        if not RELAY.search(text):
            common.guard(payload, "근거 없는 통과 주장", "warn", text[:120], role)
            notes.append("⚠ 근거 없는 통과 주장 — 검증 cmd# 를 적거나, 남의 결과면 「○○ 보고:」 로")
        common.record("claim", payload, role, via=tool, to=args.get("to"), agent=payload.get("agent_id"), cited=cited,
                      text=worklog.mask(text[:300]))
        if roles.role_conf(role)["send"] == "block":
            return {"deny": f"보내기 전 — {stop.REASON}"}
    return {"context": "\n".join(notes)} if notes else None
