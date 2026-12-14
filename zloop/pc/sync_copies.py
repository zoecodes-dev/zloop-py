"""정본 → 사본 맞추기(places.toml sync_pairs). 사람이 고친 사본은 덮지 않음."""
import hashlib
import json
import re
from pathlib import Path

from ..core import paths, worklog

# 경로 토큰만 바꿈 — 글 전체의 Claude→Codex 치환은 없는 경로를 만들었음
CODEX = ((".claude/skills/", ".Codex/skills/"), (".claude\\skills\\", ".Codex\\skills\\"),
         ("볼트 `CLAUDE.md`", "볼트 `AGENTS.md`"), ("팀 `CLAUDE.md`", "팀 `AGENTS.md`"),
         ("Claude Code 세션에서", "Codex 세션에서"))
RULES = {"codex": CODEX}
SKIP = {"__pycache__", "node_modules"}
NAMES = {"no-block": "사본에 sync 구역 표시 없음 — 보고만", "missing": "사본 없음", "behind": "뒤처짐",
         "edited": "사본이 고쳐짐 — 거부", "unknown": "기록 없음 — 거부(--overwrite-unknown)",
         "extra": "정본에 없음 — 보고만", "yaml": "정본 머리말 값에 따옴표 없는 「: 」 — 값을 따옴표로 감쌈"}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _state_file():
    return paths.state("sync_copies.json")


def _load_state():
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}  # 기록이 없으면 다른 사본은 모두 거부


def _files(directory):
    return sorted(f for f in directory.rglob("*")
                  if f.is_file() and not SKIP.intersection(f.relative_to(directory).parts))


def _sources(pair):
    src = pair["src"]
    return [Path(s).expanduser() for s in (src if isinstance(src, list) else [src])]


def _live(pairs):
    # 원본 없는 짝은 뺌 — 기준 글을 안 둔 PC
    return [p for p in pairs if all(s.exists() for s in _sources(p))]


def _block_item(pair):
    """사본 안 표시 구역만 정본으로 바꿈. 나머지는 사본 고유 글."""
    dst = Path(pair["dst"]).expanduser()
    start, end = f"<!-- sync:{pair['block']} 시작 — 자동, 손대지 말 것 -->", f"<!-- sync:{pair['block']} 끝 -->"
    data = _read(dst)
    have = "" if data is None else data.decode("utf-8")
    s, e = have.find(start), have.find(end)
    item = {"dst": str(dst), "want": None}
    if s < 0 or e < s:
        return {**item, "status": "no-block"}
    body = "\n\n".join(f.read_text(encoding="utf-8") for f in _sources(pair))
    want = f"{have[:s + len(start)]}\n{body.strip()}\n{have[e:]}"
    return {**item, "status": "same" if want == have else "behind", "want": want.encode("utf-8")}


def _file_item(src, dst, rules, state):
    want = src.read_bytes()
    if rules and src.suffix == ".md":
        text = want.decode("utf-8")
        for old, new in RULES[rules]:
            text = text.replace(old, new)
        want = text.encode("utf-8")
    have = _read(dst)
    if have == want:
        status = "same"
    elif have is None:
        status = "missing"
    elif str(dst) not in state:
        status = "unknown"
    else:
        status = "behind" if _sha(have) == state[str(dst)] else "edited"
    return {"dst": str(dst), "want": want, "status": status}


def plan(pairs):
    """파일마다 상태. 정본에 없는 사본 파일은 지우지 않고 extra 로."""
    state, items = _load_state(), []
    for pair in _live(pairs):
        if "block" in pair:
            items.append(_block_item(pair))
            continue
        src, dst = _sources(pair)[0], Path(pair["dst"]).expanduser()
        if not src.is_dir():
            items.append(_file_item(src, dst, pair.get("rules"), state))
            continue
        items += [_file_item(f, dst / f.relative_to(src), pair.get("rules"), state) for f in _files(src)]
        if dst.is_dir():
            items += [{"dst": str(f), "want": None, "status": "extra"}
                      for f in _files(dst) if not (src / f.relative_to(dst)).exists()]
    return items


def _bad_front(path):
    # 따옴표 없는 값의 「: 」 는 Claude Code 는 넘기지만 codex 는 못 읽음
    if path.suffix != ".md":
        return None
    m = re.match(r"---\n(.*?)\n---", path.read_text(encoding="utf-8"), re.S)
    for line in m.group(1).split("\n") if m else []:
        found = re.match(r"([\w-]+): (?![\"'|>])(.*)", line)
        if found and ": " in found.group(2):
            return found.group(1)
    return None


def check(pairs):
    out = [x for x in plan(pairs) if x["status"] != "same"]
    for pair in _live(pairs):
        if "block" in pair:
            continue
        src = _sources(pair)[0]
        for f in _files(src) if src.is_dir() else [src]:
            key = _bad_front(f)
            if key:
                out.append({"dst": str(f), "status": "yaml", "key": key})
    return out


def sync(pairs, overwrite_unknown=False):
    """(맞춘 것, 거부·보고한 것)."""
    state, done, refused = _load_state(), [], []
    for x in plan(pairs):
        status = x["status"]
        if status in ("extra", "no-block", "edited") or (status == "unknown" and not overwrite_unknown):
            refused.append(x)
            continue
        if status != "same":
            dst = Path(x["dst"])
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(x["want"])
            done.append(x)
        state = {**state, x["dst"]: _sha(x["want"])}
    _state_file().parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(_state_file(),json.dumps(state, ensure_ascii=False, indent=1))
    return done, refused


def line(x):
    key = f" ({x['key']})" if "key" in x else ""
    return f"- {NAMES[x['status']]}: {x['dst']}{key}"
