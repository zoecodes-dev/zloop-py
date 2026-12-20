"""훅이 같이 쓰는 것: 기록, git, 전사 읽기, 사람 말 판정."""
import json
import os
import re
import subprocess

from ..core import config, worklog
from ..ledger import memory_mark

LOCAL_REMOTE = re.compile(r"^(/|\.\.?/|file://)")


def part(where, make):
    """한 조각이 죽어도 나머지는 주입."""
    try:
        return make()
    except Exception as e:
        worklog.log_error(where, e)
        return ""


def has_memory():
    try:
        return memory_mark.folder().is_dir()
    except ValueError:
        return False  # 기억 폴더를 안 정한 PC


def record(kind, payload, role=None, **fields):
    rec = {"no": worklog.next_no(), "ts": worklog.kst_now(), "sid": payload.get("session_id"), "kind": kind}
    if role:
        rec["role"] = role
    worklog.append({**rec, **fields})


def guard(payload, what, decision, cmd="", role=None):
    record("guard", payload, role, what=what, decision=decision, cmd=worklog.mask(cmd))


def places_path(key):
    value = config.places().get(key)
    return os.path.expanduser(value) if value else None


def git(cwd, *args, timeout=3):
    """실패하면 None."""
    try:
        r = subprocess.run(["git", "-C", cwd or ".", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def transcript(path, limit=2 * 1024 * 1024):
    """전사 꼬리의 json 줄."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(-min(f.tell(), limit), os.SEEK_END)
            lines = f.read().decode("utf-8", "replace").split("\n")
    except (OSError, TypeError):
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return [x for x in out if isinstance(x, dict)]


def text_of(message):
    content = (message or {}).get("content")
    if isinstance(content, str):
        return content
    return "\n".join(x.get("text", "") for x in content or [] if isinstance(x, dict) and x.get("type") == "text")


NEVER_DEV = {"general-purpose", "workflow-subagent"}


def is_dev_type(kind):
    pattern = os.environ.get("PONYTAIL_SUBAGENT_MATCHER")
    if not pattern or not kind or kind in NEVER_DEV:
        return False
    try:
        return bool(re.search(pattern, kind, re.I))
    except re.error:
        return False


def is_dev_scope(payload):
    """메인은 참, 서브에이전트는 개발용만."""
    return not payload.get("agent_id") or is_dev_type(payload.get("agent_type"))


SYSTEM_HEAD = re.compile(r"\s*(<(cross-session-message|agent-message|task-notification|local-command|command-|system-reminder|bash-)"
                         r"|Another Claude session sent a message:|\[Cross-session [a-z ]*notice\])")


def is_human_prompt(text):
    return bool(str(text or "").strip()) and not SYSTEM_HEAD.match(str(text))


STRONG = re.compile(r"누가\s*.{0,12}하랬|하라고\s*한\s*적|라고\s*한\s*적\s*없|말했잖|왜\s*또|또\s+.{0,10}했|왜\s+.{0,15}했어|그게\s*아니|내가\s+.{0,10}말"
                    r"|왜\s+.{0,20}안\s*(받|해|하|했|돼)|필요\s*없는\s*건데|하지\s*말(라|고|아|랬)|지\s*말라고\s*했|라고\s*했는데|반영\s*안\s*(됐|돼|되)")
WEAK = re.compile(r"^\s*(아니|아냐)[,.]?\s+(?!괜찮|됐|좋|맞)|거\s*아니(야|잖|라)")
BLAME = re.compile(r"왜\s+.{0,25}(했|넣|만들|안\s*되|저렇게|그렇게)|아닌\s*(거|것)\s*같|잖아|(거|게)\s*아니라|지\s*말(고|라|아)"
                   r"|(빼|지워|고쳐)(?=[\s.,!~]|$)|(넣|하)지\s*마")
ASKING = re.compile(r"\?|궁금|거\s*같아|거야|라서\s*그래")
OWN = re.compile(r"(나도|내가)\s.{0,40}줄\s*알았")


def is_correction(text):
    s = str(text or "")
    return bool(STRONG.search(s) or WEAK.search(s))


def is_correction_signal(text):
    """교정으로 적어 둘 말 — 묻기만 한 것은 뺌."""
    s = str(text or "")
    return not OWN.search(s) and is_correction(s) and bool(STRONG.search(s) or BLAME.search(s) or not ASKING.search(s))
