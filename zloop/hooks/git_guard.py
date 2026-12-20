"""PreToolUse: 위험한 git·pkill, 남의 가지·런 트리, 훅을 끄는 모양."""
import os
import re
from pathlib import Path

from ..core import config, paths
from ..session import roles
from ..suite import ledger
from . import common

X = r"(?:[^\n;&|]|[<>]&|&>)"
HOOKED = r"""\bgit\b(\s+(-[cC]\s*\S+|--[\w-]+(\s+\S+=\S+)?))*\s+["']?(push|commit|merge|rebase|cherry-pick|revert|am|pull)(?![\w-])"""
HOOKS_OFF = [
    (r"\bcommit\b[^\n;&|]*\s-[a-zA-Z]*n[a-zA-Z]*(\s|$)", "-n(--no-verify)"),
    (r"--no-v\w*", "--no-verify"),
    (r"--config-env\b", "--config-env"),
    (r"core\.hooksPath", "core.hooksPath 덮기"),
    (r"\b(HOME|GIT_CONFIG_\w+|CLAUDE_CODE_SESSION_ID|CLAUDECODE|ZLOOP_\w+)=", "환경 바꾸기"),
    (r"\benv\s+-[iu]\b|\bunset\b", "환경 지우기"),
    (r"""(^|[;&|(\n"'`]|\b(sudo|env|exec|nohup|time|xargs)\b)(\s+-\S+|\s*\w+=\S*)*\s*(script|unbuffer|expect|socat)(?=\s|$|[;&|)"'`])""", "가짜 터미널"),
]
ALWAYS = [
    (r"\bpush\s+delegate\b|push_delegation\.json", "push 위임은 오너만"),
    (rf"\bgit\b{X}*\bconfig\b(?!{X}*--get){X}*((?:--|\b)unset{X}*\b(core\.hooksPath|alias\.)|\b(core\.hooksPath|alias\.[\w.-]+)(\s+|=)[^\s;&|)]+)",
     "git 설정으로 훅·별칭 바꾸기"),
    (r"\bgit\b[^\n]*\s-c\s*alias\.", "-c 별칭"),
    (r"\bgit\b[^\n]*\bstash\b[^\n]*(\s-[a-zA-Z]*u[a-zA-Z]*(\s|$)|--include-untracked|--all)", "stash -u(미추적까지 치움)"),
    (r"\bgit\b(?!(?=(?:(?!\s--(?:\s|$))[^\n;&|])*\s(-u|--update)(\s|$))(?![^\n;&|]*\s(-A|--all)(\s|$)))[^\n;&|]*\badd\b[^\n;&|]*"
     r"(\s(-A|--all)(\s|$|[;&|])|\s\.(\s|$|[;&|]))", "git add -A/.(미추적 묶음)"),
    (r"\bgit\b[^\n]*\breset\b[^\n]*--hard", "reset --hard"),
    (r"\bgit\b[^\n;&|]*\b(checkout|restore(?!(?=(?:(?!\s--(?:\s|$))[^\n;&|])*(--staged|\s-S)(\s|$))(?![^\n;&|]*(--worktree|\s-W)(\s|$))))\b"
     r"[^\n;&|]*(\s--\s+\.|\s\.)(\s|$|[;&|])", "checkout/restore .(작업 사본 통째 되돌림)"),
    (r"\bgit\b[^\n]*\bclean\b[^\n]*\s-[a-zA-Z]*[fdx]", "git clean(미추적 삭제)"),
]
RECORD = [(r"\bgit\b(?:\s+(?:-[cC]\s+\S+|-[\w-]+(?:=\S+)?))*\s+(checkout\s+--|restore)\s+\S", "파일 되돌림"),
          (r"\bgit\b[^\n;&|]*\bupdate-ref\b[^\n;&|]*refs/heads/", "update-ref 로 가지 옮김")]
HEREDOC = r"""<<-?\s*(['"]?)(\w+)\1[^\n]*\n[\s\S]*?\n\s*\2(?=\s|\)|$)"""
TOKEN = re.compile(r"""\\[\s\S]|"(?:\\.|[^"\\])*"|'[^']*'""")
SPLIT = r"&&|\|\||[;|\n]"
PROTECTED = re.compile(r"(main|master)$")


def strip_messages(s):
    """커밋 메시지·heredoc 본문은 명령이 아님."""
    s = re.sub(HEREDOC, "<<H", s)
    return re.sub(r"""(\s(?:-[a-zA-Z]*m|--message)(?:=|\s+))(?:"(?:\\.|[^"\\])*"|'[^']*'|\S+)""", r"\1M", s)


def arg_stripped(s):
    """따옴표 글을 지움. bash -c·eval 의 것은 남김."""
    s = re.sub(r"""(\b(?:bash|sh|zsh)\b[^\n;&|]*)?<<-?\s*(['"]?)(\w+)\2[^\n]*\n[\s\S]*?\n\s*\3(?=\s|\)|$)""",
               lambda m: m[0] if m[1] else "<<H", s)
    return re.sub(r"""(\b(?:bash|sh|zsh)\s+-c\s+|\beval\s+)?("(?:\\.|[^"\\])*"|'[^']*')""",
                  lambda m: m[0] if m[1] else "Q", s)


def _words(segment):
    words = [re.sub(r"""^["']|["']$""", "", w) for w in segment.split()]
    while words and (re.match(r"[A-Za-z_]\w*=", words[0]) or words[0] in ("sudo", "env", "exec", "nohup", "time", "command")):
        words = words[1:]
    return words


def _deletes(text):
    out = []
    for segment in re.split(SPLIT, text):
        t = _words(segment)
        if t[:1] == ["git"]:
            i = next((k for k in range(1, len(t)) if not t[k].startswith("-") and t[k - 1] not in ("-C", "-c")), None)
            if i is None:
                continue
            sub, rest = t[i], t[i + 1:]
            flags = [x for x in rest if x.startswith("-")]
            names = [x for x in rest if not x.startswith("-")]
            if sub == "branch" and any(re.fullmatch(r"-[a-zA-Z]*[dD][a-zA-Z]*|--delete", f) for f in flags):
                remote = any(re.fullmatch(r"-[a-zA-Z]*r[a-zA-Z]*|--remotes", f) for f in flags)
                out += [re.sub(r"^[^/]+/", "", n) if remote else n for n in names]
            elif sub == "push":
                refs = names[1:]
                if not any(f in ("-d", "--delete") for f in flags):
                    refs = [r[1:] for r in refs if r.startswith(":")]
                out += [r.removeprefix("refs/heads/") for r in refs]
        elif t[:2] == ["gh", "api"] and re.search(r"""(-X|--method)\s*=?\s*["']?DELETE""", segment, re.I):
            out += re.findall(r"""refs/heads/([^\s'"?]+)""", segment)
    return [x for x in out if x]


def _mine(branch, role):
    if PROTECTED.match(branch) or not role:
        return False
    prefixes = [role, *roles.role_conf(role).get("scratch", [])]
    return any(branch.startswith(f"{p}/") for p in prefixes)


def _others_deletes(command, cwd, role):
    names = _deletes(arg_stripped(command))
    for segment in re.split(SPLIT, arg_stripped(command)):
        t = _words(segment)
        if not t:
            continue
        script = next((x for x in t[1:] if not x.startswith("-")), "") if t[0] in ("bash", "sh", "zsh") else t[0]
        if script.endswith(".sh"):
            try:
                body = Path(cwd or ".", os.path.expanduser(script)).read_text(encoding="utf-8", errors="replace")[:262144]
            except OSError:
                continue
            names += _deletes(arg_stripped(re.sub(r"(?m)^\s*#.*$", "", body)))
    return [n for n in dict.fromkeys(names) if not _mine(n, role)]


def _backtick_in_record(command):
    for line in re.sub(HEREDOC, "<<H", command).split("\n"):
        bare = TOKEN.sub(lambda m: "" if m[0][0] == "\\" else "''" if m[0][0] == "'" else re.sub(r"\\.", "", m[0]), line)
        found = re.search(r"\bzloop\s+(ledger|order|channel|plan)\b", bare)
        if found and "`" in re.split(r"&&|\|\||;|\|", bare[found.start():])[0]:
            return True
    return False


def _self_kill(s):
    for m in re.finditer(r"""\b(pgrep|pkill)((?:\s+--?[\w-]+)+)\s+['"]?(.)""", s):
        if not re.search(r"(^|\s)(-\w*f\w*|--full)(?=\s|$)", m[2]) or m[3] == "^":
            continue
        if m[1] == "pkill" or re.search(r"\bkill\b", s):
            return "kill"
        if re.search(r"\b(while|until)\s+(!\s*)?$", s[:m.start()]):
            return "wait"
    return None


def _run_tree():
    cwd = config.roles().get("run", {}).get("cwd")
    return os.path.expanduser(cwd).rstrip("/") if cwd else None


def _writes_tree(command, role):
    tree = _run_tree()
    if not tree or role == "run" or tree not in command:
        return False
    t, seg = re.escape(tree), r"[^\n;|&]*"
    return bool(re.search(rf"""(>>?\s*|\b(rm|touch|mkdir|tee|kill|git|ln|truncate)\b{seg}\s|\bsed\s+(-\w+\s+)*-i{seg}\s)['"]?{t}""", command)
                or re.search(rf"""\b(cp|mv|rsync|install)\b{seg}\s['"]?{t}[^\s;|&'"]*['"]?\s*(;|\||&|$)""", command))


def _md_write(s):
    """md 를 Bash 로 쓰면 권한 창이 매번 뜸."""
    if re.search(r""">>?\s*("[^"\n]*\.md"|'[^'\n]*\.md'|[^\s;&|<>"']*\.md)(?![\w.])""", s):
        return True
    if re.search(r"\btee\b[^\n;&|]*\.md\b", s) or (re.search(r"\bsed\s+-i\b", s) and re.search(r"\.md\b", s)):
        return True
    return bool(re.search(r"\bpython3?\b[^\n]*<<", s) and re.search(r"\.md\b", s)
                and re.search(r"""\.write\(|write_text\(|open\([^)]*['"][wa]['"]""", s))


def _gate_file(path):
    """관문을 이루는 파일 — 막지 않고 적어 둠."""
    home = str(Path.home())
    mine = str(Path(__file__).parent)
    return path.startswith((f"{home}/.git-hooks/", f"{mine}/")) or path in (f"{home}/.gitconfig", f"{home}/.claude/settings.json")


# 오너용 문서 본문에서 걸러 낼 내부 이름
INTERNAL = [
    (r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b", "커밋 해시"),
    (r"\bO\d{4,6}\b", "지시 번호"), (r"장부 ?\d", "장부 번호"), (r"cmd#\d", "명령 번호"), (r"채널 ?\d{3,4}", "채널 번호"),
    (r"\.(js|py|json|jsonl|sh|tsv)\b", "파일 이름"), (r"(^|[^\w/])(lib|script|scripts|test|tools|hooks)/\w", "코드 경로"),
]


def body_hits(text):
    hits, fence = [], False
    for no, line in enumerate(str(text).split("\n"), 1):
        if re.match(r"#{2,3}\s*근거(\s|$|[^가-힣])", line):
            break
        if re.match(r"\s*```", line):
            fence = not fence
            continue
        if fence:
            continue
        for pattern, what in INTERNAL:
            if re.search(pattern, line) and not (what == "커밋 해시" and "기준" in line):
                hits.append(f"  {no}줄 {what}: {line.strip()[:80]}")
                break
    return hits


def _owner_doc(path):
    dirs = [os.path.expanduser(d) for d in config.places().get("report_dirs", {}).values() if d]
    return path.endswith(".md") and not path.endswith("근거.md") and any(path.startswith(f"{d}/") for d in dirs)


def _after_text(tool, args):
    if tool == "Write":
        return str(args.get("content") or "")
    try:
        current = Path(args["file_path"]).read_text(encoding="utf-8")
    except (OSError, KeyError, UnicodeError):
        return None
    old, new = args.get("old_string") or "", args.get("new_string") or ""
    return current.replace(old, new) if args.get("replace_all") else current.replace(old, new, 1)


def _future_commands(text):
    """아직 안 붙은 cmd# 를 채널에 적으면 받는 쪽이 못 찾음."""
    numbers = [int(n) for n in re.findall(r"cmd#(\d+)", text or "")]
    if not numbers:
        return None
    try:
        last = int(paths.state("seq").read_text())
    except (OSError, ValueError):
        last = 0
    bad = sorted({n for n in numbers if last < n <= last + 200})
    return f"채널 본문에 아직 안 붙은 명령 번호 cmd#{' · cmd#'.join(map(str, bad))} — 지금 마지막 cmd#{last}" if bad else None


EVIDENCE = [rf"(?m)^{k}\s*[:：].*cmd#\d+" for k in ("잠금", "A/B", "변이")]


def suite_missing(text):
    """codex 질의에 착지 검증 근거가 없으면 까닭, 있으면 None."""
    if re.search(r"(?m)^스위트 없음[:：]\s*\S", text) or all(re.search(p, text) for p in EVIDENCE):
        return None
    folder = f"{ledger.root() / 'results'}/"
    bad = []
    for name in dict.fromkeys(re.findall(re.escape(folder) + r"""([^\s`'")\]]+\.md)""", text)):
        try:
            head = "\n".join(Path(folder, name).read_text(encoding="utf-8").split("\n")[:15])
        except OSError:
            bad.append(f"{name} 없음")
            continue
        sha = re.search(r"(?m)^# 스위트 ([0-9a-f]{7,})", head)
        again = re.search(r"(?m)^- 재현: (.*)$", head)
        left = re.search(r"· 남음 (\d+)", head)
        if not again or "--touched" not in again[1] or "--baseline" not in again[1]:
            bad.append(f"{name} — --touched·--baseline 없이 돈 스위트")
        elif not left or left[1] != "0":
            bad.append(f"{name} — 남음 {left[1] if left else '?'}(안 끝남)")
        elif not sha or sha[1] not in text:
            bad.append(f"{name} — 스위트 sha 가 질의에 없음(amend 전 판?)")
        else:
            return None
    return (f"codex 질의에 착지 검증 근거가 없음{' — ' + ' · '.join(bad) if bad else ''}. `zloop suite --touched <기점> --baseline <기점>` 결과 md 경로와"
            " sha 를 적거나, 「잠금: … cmd#N」·「A/B: … cmd#N」·「변이: … cmd#N」 세 줄, 또는 「스위트 없음: <까닭>」")


def _file_check(tool, args, role):
    """(판정, 이름, 까닭) 또는 None."""
    f = str(args.get("file_path") or args.get("notebook_path") or "")
    old = [os.path.expanduser(o) for o in config.places().get("old_mains", [])]
    if any(f.startswith(f"{o}/") for o in old):
        return "deny", "옛 메인 폴더 쓰기", f"옛 메인 폴더는 읽기만. 새 파일은 {config.places().get('main') or '(places.toml main)'} 에."
    if f.endswith("/push_delegation.json"):
        return "deny", "push 위임은 오너만", "위임은 오너가 Claude 밖 터미널에서 zloop push delegate 로"
    tree = _run_tree()
    if tree and role != "run" and f.startswith(f"{tree}/"):
        return "deny", "런 트리 쓰기", "런 트리는 run 역할만 씀. 다른 역할은 읽기만."
    if tool != "NotebookEdit":
        channels = common.places_path("channels")
        if channels and f.startswith(f"{channels}/"):
            why = _future_commands(_after_text(tool, args))
            if why:
                return "deny", "채널 본문 아직 없는 명령 번호", why
        if tool == "Write" and channels and f.startswith(f"{channels}/codex/질의_codex_"):
            if why := suite_missing(str(args.get("content") or "")):
                return "deny", "codex 질의 근거 없음", why
        if _owner_doc(f) and (hits := body_hits(_after_text(tool, args) or "")):
            return "deny", "오너용 문서 본문 내부 번호", (f"오너용 문서 본문에 내부 번호·코드 이름({Path(f).name}):\n" + "\n".join(hits[:5])
                                                  + "\n→ `## 근거` 절 뒤로 옮기거나 쉬운 말로")
    return ("record", "관문 파일 편집", "") if _gate_file(f) else None


def _bash_check(command, cwd, role):
    ran = re.sub(r"(^|\s)#[^\n]*", r"\1", arg_stripped(command))
    for pattern, what in ALWAYS:
        if re.search(pattern, ran):
            return "deny", what, ""
    others = _others_deletes(command, cwd, role)
    if others:
        return "deny", "남의 가지 지우기", f"가지 지우기는 그 가지 주인만 — 막힌 가지: {' · '.join(others[:5])}. 주인 = 가지 이름 접두가 내 역할"
    if _backtick_in_record(command):
        return "deny", "기록 도구 인자 백틱", "기록 도구 인자의 백틱은 셸이 먼저 명령으로 돌림 — 작은따옴표로 감싸기"
    if re.search(r"\bzloop\s+ledger\s+close\b", command) and re.search(r"작업 상태 창|ZLOOP_BOARD", command):
        return "deny", "창 이름으로 장부 닫기", "「작업 상태 창」 닫힘은 오너가 창에서 누른 것만"
    text = strip_messages(command)
    kill = _self_kill(text)
    if kill == "wait":
        return "deny", "앵커 없는 pgrep -f 대기", "-f 패턴이 ^ 로 안 시작하면 자기 셸에도 맞아 끝없이 기다림. 저장한 pid 로 기다리기"
    if kill:
        return "deny", "앵커 없는 pkill -f", "-f 패턴이 ^ 로 안 시작하면 자기 셸도 같이 죽음. pgrep -af 로 pid 를 보고 kill <pid>"
    if _writes_tree(text, role):
        return "deny", "런 트리 쓰기", "런 트리는 run 역할만 씀(git·kill 도)"
    for pattern, what in RECORD:
        if re.search(pattern, text):
            return "record", what, ""
    if re.search(HOOKED, text):
        for pattern, what in HOOKS_OFF:
            if re.search(pattern, text):
                return "deny", what, ""
    if _md_write(strip_messages(command)):
        return "deny", "Bash 로 md 쓰기", "md 파일 내용은 Write · Edit 도구로"
    return None


def check(payload, role):
    tool, args = payload.get("tool_name"), payload.get("tool_input") or {}
    if tool in ("Write", "Edit", "NotebookEdit"):
        hit = _file_check(tool, args, role)
    else:
        hit = _bash_check(str(args.get("command") or ""), payload.get("cwd"), role)
    if not hit:
        return None
    decision, what, why = hit
    common.guard(payload, what, decision, args.get("command") or args.get("file_path") or "", role)
    if decision != "deny":
        return None
    return {"deny": why or f"훅을 끄거나 되돌릴 수 없는 모양({what})은 막혀 있음. 커밋·push 는 보통 명령으로 — push 는 계획 줄(zloop push plan)을 보이고 승인받은 뒤."}
