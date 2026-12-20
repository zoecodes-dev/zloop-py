"""Stop: 근거 없는 완료·원인 없는 단정·영어 답·할 일 두고 멈춤을 되돌림."""
import os
import re

from ..core import config, worklog
from ..ledger import memory_index
from ..orders import orders
from ..session import roles
from . import common, post_tool, waiting_mark

VERIFY_W = re.compile(r"(테스트|잠금|스위트|검증|\bverifier\b|\bsuite\b|\btests?\b|\block\b)", re.I | re.A)
PASS_W = re.compile(r"(통과|\bPASS(?:ED)?\b|초록|\bgreen\b|\b0 ?fail\b|\bfail ?0\b|모두 성공|전부 성공)", re.I | re.A)
NN_PASS = re.compile(r"\d+\s*/\s*\d+\s*(통과|pass)", re.I)
NOT_CLAIM = re.compile(r"(추정|할 거|될 거|예정|하면|되면|이면|조건|기준|여부|주장|\?|나요|까요|[0-9]번안|통과하는|통과시키)")
NEG_AFTER = re.compile(r"통과\s*(?:하지\s*)?(?:못|안|않|전|실패)|\bpass\s*(?:안|못)", re.I)
CAUSE = re.compile(r"(때문|탓|원인|까닭)")
EVIDENCE = re.compile(r"cmd#\d+|[\w./가-힣-]+\.[a-z]{1,5}:\d+", re.I)
ASK = re.compile(r"(할까요|될까요|괜찮을까요|어떻게 할까|정해 주|골라 주|알려 주세요|해 드릴까요|시작할까요)")
CONTINUE = re.compile(r"(할까요|진행할까요|시작할까요|해 드릴까요|돌릴까요|이어갈까요|넘어갈까요|갈까요)")
LEGIT = re.compile(r"(「[^」]+」|ⓐ|ⓑ|①|골라|정해|결정|어느|아니면|PUSH-PLAN|푸시|올릴까요|`!|!\s|승인|허락|지울까요)")
TOMORROW = re.compile(r"내일\s*(이어|마저|다시|할게|하겠|진행|시작|볼게)")

REASON = "\n".join([
    "검증 통과를 말했는데 근거가 안 맞음.",
    "- 근거 = 이번 세션 명령 번호 `cmd#N` (exit=0 인 검증 명령)",
    "- 검증 명령을 맨 끝에 두고 다시 돌림(뒤에 echo·rm 붙이지 않음)",
    "- exit=unknown = 맨 끝 명령에 ||·& 또는 pipefail 없는 파이프",
    "- 배경 실행·Monitor(exit=started)는 근거가 안 됨",
    "- 돌리지 않았으면 「통과」 대신 「추정」으로 고쳐 씀"])
CAUSE_REASON = ("원인을 말한 줄에 근거가 없음 — 그 줄에 명령 cmd#N 또는 파일:줄을 붙이거나, 확인 안 했으면 「추정」 을 붙임")
IDLE_REASON = "\n".join([
    "끝맺음이 이어 갈지만 묻거나 「내일」로 미루거나, 「다음(제가 …)」 라고 써 놓고 멈춤.",
    "- 범위 안 일이면 묻지 말고 이어서 함. 다른 세션 몫이면 채널·SendMessage 로 넘김",
    "- 오너에게 남길 건 셋: 정책 결정(선택지·추천) · 관문 파일 `!` · PUSH-PLAN 승인"])
LANG_REASON = "답이 영어로 나감 — 같은 내용을 한국어로 다시 써 주세요(코드·명령·경로·식별자는 원문 그대로)."


def claims(message):
    return [s for s in re.split(r"(?<=[.!?。])\s+|\n+|\|", str(message or ""))
            if ((VERIFY_W.search(s) and PASS_W.search(s)) or NN_PASS.search(s)) and not NOT_CLAIM.search(s) and not NEG_AFTER.search(s)]


def is_verify(command):
    words = post_tool.last_simple(command).split("|")[0].strip("() ").split()
    while words and (re.match(r"[A-Za-z_]\w*=", words[0]) or words[0] in ("timeout", "env", "time", "nice", "nohup", "command", "exec")):
        wrapper, words = words[0], words[1:]
        if "=" not in wrapper and words and re.fullmatch(r"\d+[smh]?", words[0]):
            words = words[1:]
    if not words:
        return False
    name, args = words[0].rsplit("/", 1)[-1], words[1:]

    def has(pattern):
        return any(re.search(pattern, a.rsplit("/", 1)[-1]) for a in args)

    runner = r"^(verify_|check_|suite|measure)[\w-]*\.sh$"
    if name == "node":
        return "--test" in args or has(r"^(verify_|check_)[\w-]*\.js$|\.test\.js$")
    if name == "npm":
        return args[:1] == ["test"] or (args[:1] == ["run"] and args[1:2] != [] and args[1].startswith("test"))
    if name == "pytest":
        return True
    if name in ("python", "python3"):
        return args[:2] == ["-m", "pytest"] or has(r"^(verify_|check_|test_)[\w-]*\.py$")
    if name in ("bash", "sh"):
        return has(runner)
    if re.search(runner, name) or re.search(r"^(verify_|check_)[\w-]*\.(js|py)$", name):
        return True
    return name == "git" and args[:1] == ["ls-remote"]


def judge(message, records):
    """(맞음, 인용한 번호)."""
    if not claims(message):
        return True, []
    cited = [int(n) for n in re.findall(r"cmd#(\d+)", message)]
    by = {r["no"]: r for r in records if r.get("kind") == "cmd"}
    return any(n in by and by[n].get("exit") == 0 and is_verify(by[n].get("cmd", "")) for n in cited), cited


def causes(message):
    body = re.sub(r"```[\s\S]*?```", " ", str(message or ""))
    lines = (re.sub(r"「[^」]*」|`[^`]*`", "", line) for line in body.split("\n"))
    return [line for line in lines if CAUSE.search(line) and not EVIDENCE.search(line) and not NOT_CLAIM.search(line)]


def _last_line(message):
    lines = [x.strip() for x in str(message or "").split("\n") if x.strip()]
    return lines[-1] if lines else ""


def idles(message):
    last = _last_line(message)
    waits = re.search(r"끝나면|기다|도는 중|돌고 있|오면|그 전에는 할 일 없|대기", last)
    return bool((CONTINUE.search(last) and not LEGIT.search(last)) or TOMORROW.search(last)
                or (re.match(r"다음\s*\(제가", last) and not waits))


def english(message):
    s = re.sub(r"```[\s\S]*?```|`[^`]*`|\b\w+://\S+|\S*[/\\]\S*|\b\w*[_\d]\w*\b", " ", str(message or ""))
    ko, en = len(re.findall(r"[가-힣]", s)), len(re.findall(r"[A-Za-z]", s))
    return en >= 40 and ko / (ko + en) < 0.15


def idle_workers():
    """(할 일 없는 팔, 맡을 사람 없는 열린 지시)."""
    live = [o for o in orders.state() if o["open"] and o["status"] != "held"]
    busy = {o.get("who") for o in live}
    workers = [r for r in config.roles() if r.startswith("worker") and r not in busy]
    return workers, [o for o in live if o.get("who") in (None, "lead")]


def _block(reason):
    return {"block": reason}


def check(payload, role):
    message = str(payload.get("last_assistant_message") or "")
    again = bool(payload.get("stop_hook_active"))
    if common.has_memory():
        common.part("stop.memory_index", memory_index.maybe)
    if role == "lead" and not again:
        workers, free = idle_workers()
        if workers and free:
            rows = "\n".join(f"- {o['id']} {' '.join(str(o.get('text', '')).split())[:70]}" for o in free[:8])
            return _block(f"할 일 0 인 팔 {'·'.join(workers)} — 맡을 사람 없는 열린 지시 {len(free)}.\n{rows}\n- 배정하거나(`zloop order who <지시> <팔>`) 비워 두는 까닭을 한 줄")
    last = message.strip()
    if english(message):
        common.record("lang", payload, role, text=worklog.mask(last[:200]))
        if not again:
            return _block(LANG_REASON)
    tail = re.split(r"[.?!]\s*|\n+", last.rstrip(".?!"))[-1]
    if ASK.search(tail):
        common.record("ask", payload, role, text=worklog.mask(last[-200:]))
        waiting_mark.mark(payload, role, "글 물음", word=worklog.mask(_last_line(message))[:80])
    conf = roles.role_conf(role)
    ok, cited = judge(message, worklog.read_session(payload.get("session_id")))
    if not ok:
        if conf["stop"] == "record" or again:
            common.record("claim", payload, role, cited=cited, text=worklog.mask(message[:300]))
            return None
        return _block(REASON)
    soft = conf["stop"] == "record" or again
    if found := causes(message):
        common.record("cause", payload, role, n=len(found), text=worklog.mask(" / ".join(found[:3])[:300]))
        if not soft:
            return _block(CAUSE_REASON + "\n" + "\n".join(f"- 걸린 줄: {x.strip()[:100]}" for x in found[:3]))
    if idles(message):
        common.record("idle", payload, role, text=worklog.mask(last[-200:]))
        if not soft:
            return _block(IDLE_REASON)
    return None
