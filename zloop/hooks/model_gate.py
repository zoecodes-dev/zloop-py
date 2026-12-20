"""PreToolUse Agent·Workflow: 모델을 안 고른 파견을 막음."""
import os
import re
from pathlib import Path

GUIDE = "훑기·계수·읽기 = sonnet · 판정·검증·비평·생성 = opus"
QUOTES = "\"'`"


def definition_model(name, cwd):
    """정의 파일의 model. 정의 없음 None, 있는데 model 없음·inherit 는 ''."""
    if not name:
        return None
    for base in (os.environ.get("CLAUDE_PROJECT_DIR") or cwd or ".", str(Path.home())):
        path = Path(base, ".claude", "agents", f"{name}.md")
        if path.is_file():
            front = re.match(r"---\r?\n([\s\S]*?)\r?\n---", path.read_text(encoding="utf-8", errors="replace"))
            found = re.search(r"(?m)^model:\s*(\S+)", front[1] if front else "")
            return found[1] if found and found[1] != "inherit" else ""
    return None


def _walk(body):
    """(자리, 글자, 괄호 깊이) — 문자열 안은 건너뜀."""
    depth, quote, skip = 0, None, False
    for i, c in enumerate(body):
        if skip:
            skip = False
        elif quote:
            skip = c == "\\"
            quote = None if c == quote else quote
        elif c in QUOTES:
            quote = c
        else:
            depth += 1 if c in "([{" else -1 if c in ")]}" else 0
            yield i, c, depth


def calls(source):
    """agent( … ) 의 (자리, 안쪽). x.agent( 와 빈 괄호는 뺌."""
    out, end = [], 0
    for m in re.finditer(r"(?<![.\w])agent\s*\(", source):
        if m.start() < end:
            continue
        rest = source[m.end():]
        stop = next((i for i, _, depth in _walk(rest) if depth < 0), len(rest))
        end = m.end() + stop
        if rest[:stop].strip():
            out.append((m.start(), rest[:stop]))
    return out


def options(body):
    """마지막 인자. 주석 안 model: 은 명시가 아님."""
    commas = [-1, *(i for i, c, depth in _walk(body) if c == "," and depth == 0), len(body)]
    parts = [body[a + 1:b] for a, b in zip(commas, commas[1:])]
    last = next((p for p in reversed(parts[1:]) if p.strip()), "")
    return re.sub(r"(^|[^:])//[^\n]*", r"\1", re.sub(r"/\*[\s\S]*?\*/", "", last))


def missing(source, cwd):
    bad = []
    for at, body in calls(source):
        opt = options(body)
        if re.search(r"\bmodel\s*:\s*(?!undefined\b)(?!null\b)\S", opt):
            continue
        kind = re.search(r"""\bagentType\s*:\s*['"]([^'"]+)['"]""", opt)
        if not (kind and definition_model(kind[1], cwd)):
            bad.append(f"agent( {source[:at].count(chr(10)) + 1}행")
    return bad


def check(payload, role):
    tool, args, cwd = payload.get("tool_name"), payload.get("tool_input") or {}, payload.get("cwd")
    if tool == "Agent":
        kind = args.get("subagent_type")
        if args.get("model") or kind == "fork" or definition_model(kind, cwd):
            return None
        return {"deny": f"Agent 파견에 model 이 없고 정의({kind or 'general-purpose'})에도 model: 이 없음. 호출에 model 을 적기 — {GUIDE}"}
    source = args.get("script") or ""
    if not source and args.get("scriptPath"):
        try:
            source = Path(cwd or ".", args["scriptPath"]).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return {"deny": f"scriptPath 를 못 읽음 — {args['scriptPath']}. 대본을 못 보면 통과시키지 않음"}
    bad = missing(source, cwd)
    if not bad:
        return None
    return {"deny": f"Workflow 대본의 agent( 호출 {len(bad)}개에 model: 이 없음 — {', '.join(bad[:8])}. {GUIDE}"}
