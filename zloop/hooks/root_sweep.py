"""고치기 전 계획·셋째 수리 막기, 고친 함수의 층 표. 계획은 `zloop plan`."""
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from ..core import paths, worklog
from . import common

FN = re.compile(r"^(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(|^(?:export\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\("
                r"|^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)"
                r"|^\s+(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(")
CODE = re.compile(r"\.(c|m)?[jt]s$|\.py$")
TEST = re.compile(r"/(test|tests|__tests__|node_modules)/|\.test\.[jt]s$|/test_[^/]*\.py$")
GLOBS = ["*.js", "*.cjs", "*.mjs", "*.ts", "*.py", ":!test/**", ":!**/tests/**", ":!**/node_modules/**"]
MAX = 6
REDO_HOURS, REDO_AT = 48, 2
COLUMNS = ["symptom", "origin", "siblings", "layer"]
INPLACE = re.compile(r"""\bsed\s+(-[a-zA-Z]*i|--in-place)|\bperl\s+-[a-z]*i|^(?=[\s\S]*(\.replace\(|re\.sub\(|replaceAll\())(?=[\s\S]*(write_text|writeFileSync|open\([^)]*['"]w))""")


def enclosing(lines, at):
    for i in range(min(at, len(lines) - 1), -1, -1):
        m = FN.match(lines[i])
        if m:
            return next(g for g in m.groups() if g)
        if i < at and re.match(r"}|[^\s#@)\]}]", lines[i]):
            return None
    return None


def _plan_file(sid):
    return paths.state("plans", re.sub(r"[^\w-]", "", str(sid or "x")) + ".json")


def plans(sid):
    try:
        return json.loads(_plan_file(sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_plan(sid, key, plan):
    path = _plan_file(sid)
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, json.dumps({**plans(sid), key: plan}, ensure_ascii=False))


def _prior_fixes(key, now=None):
    """48시간 안 같은 함수 계획. 설계를 붙인 적이 있으면 None."""
    now = now or datetime.now(worklog.KST)
    found = []
    for back in range(3):
        try:
            text = paths.state("days", f"{worklog.kst_date(now - timedelta(days=back))}.jsonl").read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.split("\n"):
            if '"kind":"plan"' not in line:
                continue
            try:
                r = json.loads(line)
                if r["key"] == key and now - datetime.fromisoformat(r["ts"]) < timedelta(hours=REDO_HOURS):
                    found.append(r)
            except (ValueError, KeyError):
                pass
    if any(r.get("design") for r in found):
        return None
    return [r["ts"][5:16] for r in found] if len(found) >= REDO_AT else None


def _redo_reason(key, prior):
    return (f"갈래 수정 — {key} 를 48시간 안 {len(prior) + 1}번째 고침(앞 계획: {' · '.join(prior)}).\n"
            "같은 자리를 덧대 고치면 뿌리를 놓친 땜질일 수 있음 — 설계 문서(뿌리 층·대안 둘 이상)를 쓰고 "
            "`zloop plan … --design <md>` 로 붙이면 48시간 다시 안 막음")


def plan(sid, key, columns, design=None):
    if not sid:
        raise ValueError("CLAUDE_CODE_SESSION_ID 없음 — Claude Code 세션 안에서만")
    if not re.fullmatch(r"[^#]+#[\w$]+", key or "") or len(columns) != 4:
        raise ValueError("zloop plan '<파일#함수>' '<증상>' '<그 값을 만든 곳>' '<같은 뿌리 다른 자리>' '<고칠 층·까닭>'")
    bad = [name for name, value in zip(COLUMNS, columns) if len(value.strip()) < 4 or re.fullmatch(r"<.*>", value)]
    if bad:
        raise ValueError(f"빈칸·자리표시: {', '.join(bad)}")
    if design:
        # shortcut: 절 이름만 봄 — 설계 문서 검사는 docs 단계(9)에서
        text = Path(design).read_text(encoding="utf-8") if Path(design).is_file() else ""
        if not ("뿌리" in text and "대안" in text):
            raise ValueError(f"설계 문서에 뿌리 층·대안이 없음: {design}")
    elif prior := _prior_fixes(key):
        raise ValueError(_redo_reason(key, prior))
    saved = {**dict(zip(COLUMNS, (c.strip() for c in columns))), **({"design": design} if design else {})}
    save_plan(sid, key, saved)
    worklog.append({"no": worklog.next_no(), "ts": worklog.kst_now(), "sid": sid, "kind": "plan", "key": key, **saved})
    return f"계획 저장 — {key}"


def _list(items):
    return " · ".join(items[:MAX]) + (f" 외 {len(items) - MAX}" if len(items) > MAX else "")


def table(root, rel, name):
    n = re.escape(name)
    define = re.compile(rf"(function\s*\*?\s*{n}\s*\(|(const|let|var)\s+{n}\s*=|def\s+{n}\s*\()")
    hits = common.git(root, "-c", "core.quotePath=false", "grep", "-n", "-w", "-I", name, "--", *GLOBS) or ""
    defs, users = [], {}
    for hit in hits.split("\n"):
        f, _, rest = hit.partition(":")
        if not hit or f == rel:
            continue
        line_no, _, body = rest.partition(":")
        if define.search(body):
            defs.append(f"{f}:{line_no}")
        else:
            users[f] = True
    own = {d.split(":")[0] for d in defs}
    others = [f for f in users if f not in own]
    return [f"  같은 이름 정의 {len(defs)}{f': {_list(defs)} — 사본이면 같은 수리가 필요한지' if defs else ''}",
            f"  부르는 파일 {len(others)}{f': {_list(others)} — 바뀌는 값을 받는 곳' if others else ''}"]


def _target(args, key):
    """고치는 함수의 (저장소, 상대 경로, 이름)."""
    file = str(args.get("file_path") or "")
    if not CODE.search(file) or TEST.search(file) or not Path(file).is_file():
        return None
    root = common.git(str(Path(file).parent), "rev-parse", "--show-toplevel")
    if not root:
        return None
    text = Path(file).read_text(encoding="utf-8", errors="replace")
    s = str(args.get(key) or "")
    probe = next((line for line in s.split("\n") if line.strip()), None)
    if probe is None:
        return None
    whole = text.find(s)
    at = whole + s.find(probe) if whole >= 0 else text.find(probe)
    if at < 0:
        return None
    name = enclosing(text.split("\n"), text[:at].count("\n"))
    if not name or len(name) < 4:
        return None
    return root, str(Path(file).resolve().relative_to(Path(root).resolve())), name


def check(payload, role):
    """PreToolUse Edit."""
    target = _target(payload.get("tool_input") or {}, "old_string")
    if not target:
        return None
    key = f"{target[1]}#{target[2]}"
    if key in plans(payload.get("session_id")):
        return None
    prior = _prior_fixes(key)
    if prior:
        return {"deny": _redo_reason(key, prior)}
    return {"deny": "\n".join([f"고치기 전 계획 — {key} 를 이 세션에서 처음 고침. 층 표(자동):", *table(*target),
                              f"① 계획 한 줄: zloop plan '{key}' '<증상>' '<그 값을 만든 곳>' '<같은 뿌리 다른 자리 — 위 목록에서>' '<고칠 층·안 고른 층의 까닭>'",
                              "② 같은 Edit 다시 — 바로 통과"])}


def _shell_targets(command, cwd):
    moved = re.match(r"""\s*cd\s+("[^"]+"|'[^']+'|\S+)\s*&&""", command)
    base = moved[1].strip("\"'") if moved else cwd or "."
    found = dict.fromkeys(re.findall(r"""['"]([^'"\s]+\.(?:(?:c|m)?[jt]s|py))['"]""", command))
    for segment in re.split(r"&&|;|\|", command):
        if re.search(r"\bsed\s+(-[a-zA-Z]*i|--in-place)", segment):
            found.update(dict.fromkeys(t.strip("\"'") for t in segment.split()))
    out = [Path(base, t) for t in found]
    return [p for p in out if CODE.search(str(p)) and not TEST.search(str(p)) and p.is_file()]


def _shell_functions(payload):
    """셸로 고친 함수 — 막을 수 없었으니 표만."""
    command = str((payload.get("tool_input") or {}).get("command") or "")
    if not INPLACE.search(command):
        return []
    found = {}
    for file in _shell_targets(command, payload.get("cwd")):
        root = common.git(str(file.parent), "rev-parse", "--show-toplevel")
        if not root:
            continue
        rel = str(file.resolve().relative_to(Path(root).resolve()))
        lines = file.read_text(encoding="utf-8", errors="replace").split("\n")
        for start in re.findall(r"(?m)^@@ -\S+ \+(\d+)", common.git(root, "diff", "-U0", "HEAD", "--", rel) or ""):
            name = enclosing(lines, max(0, int(start) - 1))
            if name and len(name) >= 4:
                found[f"{rel}#{name}"] = (root, rel, name)
    return list(found.items())


def after(payload, role):
    """PostToolUse Edit·Bash: 계획 없이 고친 함수의 층 표."""
    sid = payload.get("session_id")
    if payload.get("tool_name") == "Edit":
        target = _target(payload.get("tool_input") or {}, "new_string")
        found = [(f"{target[1]}#{target[2]}", target)] if target else []
    elif payload.get("tool_name") == "Bash":
        found = _shell_functions(payload)
    else:
        return None
    found = [(key, t) for key, t in found if key not in plans(sid)]
    if not found:
        return None
    for key, _ in found:
        save_plan(sid, key, {"auto": True})
    rows = [line for key, t in found[:3] for line in [f"층 표(자동, 계획 없이 고침) — {key}", *table(*t)]]
    return {"context": "\n".join(rows)}
