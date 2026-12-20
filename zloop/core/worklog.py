"""실행 번호(cmd#)와 날짜별·세션별 jsonl 기록, 비밀값 가리기."""
import json
import os
import re
import traceback
from datetime import datetime, timedelta, timezone

from . import lock, paths

KST = timezone(timedelta(hours=9))


def kst_now(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(KST).isoformat(timespec="milliseconds")


def kst_date(now=None):
    return kst_now(now)[:10]


def write_atomic(path, text):
    """제자리 쓰기는 실패 때 빈 파일을 남김."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def next_no():
    """전역 번호 하나. 파일이 있는데 숫자가 아니면 0 으로 되돌리지 않고 ValueError."""
    seq = paths.state("seq")
    # Node 판의 seq.lock 은 폴더라 이름을 달리함
    with lock.locked(paths.state("seq.flock")):
        n = int(seq.read_text(encoding="utf-8")) if seq.exists() else 0
        write_atomic(seq, str(n + 1))
    return n + 1


def _line(rec):
    # Node 판과 같은 모양(빈칸 없음) — 근거 번호를 `"no":N,` 글자로 찾음
    return json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n"


def _add(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", errors="replace") as f:
        f.write(text)


def _session_file(sid):
    return paths.state("by_session", re.sub(r"[^\w-]", "_", str(sid)) + ".jsonl")


def append(rec):
    line = _line(rec)
    _add(paths.state("days", f"{kst_date()}.jsonl"), line)
    if rec.get("sid"):
        _add(_session_file(rec["sid"]), line)


def read_session(sid):
    try:
        text = _session_file(sid).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    out = []
    for line in text.split("\n"):
        try:
            out.append(json.loads(line))
        except ValueError:
            pass  # 쓰다 끊긴 줄
    return out


def log_error(where, err):
    """막지는 않되 흔적은 남김."""
    try:
        text = "".join(traceback.format_exception(err)) if isinstance(err, BaseException) else str(err)
        _add(paths.state("errors.jsonl"), _line({"ts": kst_now(), "hook": where, "err": text[-500:]}))
    except OSError:
        pass


_SECRET_WORDS = {"PASSWORD", "PASSWD", "SECRET", "SECRETS", "TOKEN", "CREDENTIAL", "CREDENTIALS", "APIKEY"}
_SECRET_LAST = {"PASS", "URL", "DSN", "PW"}
_SECRET_PAIRS = {("API", "KEY"), ("PRIVATE", "KEY"), ("ACCESS", "KEY")}


def _is_secret_name(name):
    words = [w for w in name.upper().split("_") if w]
    return (name.upper().endswith("PASSWORD") or bool(_SECRET_WORDS & set(words))
            or bool(words and words[-1] in _SECRET_LAST) or bool(_SECRET_PAIRS & set(zip(words, words[1:]))))


_VALUE = r"""("[^"]*"|'[^']*'|\S+)"""
_MASKS = [(re.compile(p, flags | re.ASCII), repl) for p, repl, flags in [
    (r"\b([A-Za-z_]\w*)=" + _VALUE, lambda m: f"{m[1]}=***" if _is_secret_name(m[1]) else m[0], 0),
    (r"\b(password|passwd|token|secret)(\s*[:=]\s*)(?!\*\*\*)" + _VALUE, r"\1\2***", re.I),
    (r'"([\w-]*(?:password|passwd|token|secret|api_?key)[\w-]*)"\s*:\s*"[^"]*"', r'"\1": "***"', re.I),
    (r"(--password|--passwd|--token|--api-key|--apikey|--secret|--with-token)(\s+|=)(\S+)", r"\1\2***", re.I),
    (r"(\s-u\s*)([^\s:]+):(\S+)", r"\1\2:***", 0),
    (r"(--user(?:=|\s+))([^\s:]+):(\S+)", r"\1\2:***", 0),
    (r"(\bmysql\w*\b[^|;&\n]*?\s-p)(\S+)", r"\1***", 0),
    (r"(\bsshpass\s+-p\s*)(\S+)", r"\1***", 0),
    (r"(\.(?:password|token)\s+)(\S+)", r"\1***", re.I),
    (r"\b(ghp_|gho_|ghs_|ghu_|github_pat_|glpat-|sk-ant-|sk-|xox[bp]-)[A-Za-z0-9_\-]+", r"\1***", 0),
    (r"(Authorization:\s*)(token)\s+\S+", r"\1\2 ***", re.I),
    (r"(//[^/\s:@]+):([^@\s/]+)@", r"\1:***@", 0),
    (r"\b(Bearer|Basic)\s+\S+", r"\1 ***", 0),
    (r"""\b(X-Api-Key|X-Auth-Token)(\s*:\s*)[^\s"']+""", r"\1\2***", re.I),
]]
_MAX = 500


def mask_lines(text):
    """비밀값만 가리고 길이는 그대로."""
    s = str(text or "")
    for pattern, repl in _MASKS:
        s = pattern.sub(repl, s)
    return s


def mask(cmd):
    s = mask_lines(cmd)
    return f"{s[:_MAX]} …(+{len(s) - _MAX})" if len(s) > _MAX else s
