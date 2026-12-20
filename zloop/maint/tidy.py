"""자리 지도(md 표)대로 오래된 파일을 지난/<월>/ 로 옮김. 지우지 않고 덮지 않음."""
import fnmatch
import re
import time
from datetime import datetime
from pathlib import Path

from ..core import config, worklog
from ..orders import orders

DAYS, HAND_DAYS, HAND_KEEP, MAX_MOVE = 14, 7, 2, 1000
OLD = "지난"
MARK_A, MARK_B = "<!-- 오늘 점검:tidy 가 씀 — 손으로 고치지 않음 -->", "<!-- /오늘 점검 -->"
RULES = {"그대로", "지난 14일", "설계 규칙", "인계서 규칙"}


def parse_map(text):
    sections, bad, folder = {}, [], None
    for line in text.split("\n"):
        if head := re.match(r"## (.+)$", line):
            folder = head[1].strip()
            continue
        if not folder or not re.match(r"\|.*\|\s*$", line) or re.match(r"\|\s*-", line):
            continue
        cells = [c.strip().strip("`") for c in line.split("|")[1:-1]]
        if cells[0] == "이름":
            continue
        if len(cells) < 4 or cells[3] not in RULES:
            bad.append(f"{folder}: {line.strip()}")
            continue
        sections.setdefault(folder, []).append((cells[0], cells[3]))
    return sections, bad


def _stem(name):
    return re.sub(r"(_근거)?\.(md|html)$", "", name)


def _month(name, mtime):
    found = re.search(r"(?:^|_)(20\d{4})\d{2}(?:_|\.|$)", name)
    return found[1] if found else datetime.fromtimestamp(mtime, worklog.KST).strftime("%Y%m")


def _open_order(folder, files, open_orders):
    main = next((f for f in files if f.endswith(".md") and not f.endswith("_근거.md")), files[0])
    try:
        head = "\n".join((folder / main).read_text(encoding="utf-8", errors="replace").split("\n")[:6])
    except OSError:
        head = ""
    return next((o for o in re.findall(r"(?<![A-Za-z0-9])O\d+(?!\d)", f"{main}\n{head}") if o in open_orders), None)


def plan(root, map_text, held="", open_orders=(), now=None):
    now = now or time.time()
    sections, bad = parse_map(map_text)
    out = {"unknown": [], "moves": [], "held": [], "bad": bad, "missing": []}
    for name, rows in sections.items():
        folder = Path(root) if name == "." else Path(root, name)
        if not folder.is_dir():
            out["missing"].append(name)
            continue
        groups = {}
        for entry in sorted(p.name for p in folder.iterdir()):
            if entry == OLD:
                continue
            rule = next((r for n, r in rows if n == entry), None) or next((r for n, r in rows if fnmatch.fnmatch(entry, n)), None)
            if not rule:
                out["unknown"].append(f"{name}/{entry}")
            elif rule != "그대로":
                key = _stem(entry) if rule == "설계 규칙" else entry
                groups.setdefault(key, (rule, []))[1].append(entry)
        mtime = {k: max((folder / f).stat().st_mtime for f in files) for k, (_, files) in groups.items()}
        # 인계서는 역할마다 새것 둘을 둠
        by_role = {}
        for key, (rule, _) in groups.items():
            if rule == "인계서 규칙":
                by_role.setdefault((key.split("_") + [""])[1], []).append(key)
        newest = {k for keys in by_role.values() for k in sorted(keys, key=mtime.get, reverse=True)[:HAND_KEEP]}
        for key, (rule, files) in groups.items():
            if key in newest or now - mtime[key] < (HAND_DAYS if rule == "인계서 규칙" else DAYS) * 86400:
                continue
            why = ""
            if any(f in held or _stem(f) in held for f in files):
                why = "이름이 열린 지시·기억·지금.md 에 나옴"
            elif rule == "설계 규칙" and (order := _open_order(folder, files, set(open_orders))):
                why = f"지시 {order} 열림"
            if why:
                out["held"].append(f"{name}/{key} — {why}")
                continue
            target = folder / OLD / _month(key, mtime[key])
            out["moves"] += [(folder / f, target / f) for f in files]
    return out


def move(moves, limit=MAX_MOVE):
    done, clash = [], []
    for source, target in moves[:limit]:
        if target.exists():
            clash.append(source.name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        done.append((source, target))
    return {"done": done, "clash": clash, "over": max(0, len(moves) - limit)}


def report(found, moved, at):
    out = [f"- {at} · 이유 없음 {len(found['unknown'])} · 옮길 것 {len(found['moves'])} · 옮김 {len(moved['done']) if moved else 0}"
           f" · 붙듦 {len(found['held'])}"]
    if found["bad"]:
        out.append(f"- 표 줄 못 읽음 {len(found['bad'])}: {' / '.join(found['bad'][:5])}")
    if found["missing"]:
        out.append(f"- 지도에 있는데 없는 폴더: {', '.join(found['missing'])}")
    if moved and moved["clash"]:
        out.append(f"- 지난/ 에 같은 이름이 있어 안 옮김 {len(moved['clash'])}")
    if moved and moved["over"]:
        out.append(f"- 상한 넘어 다음 날로 {moved['over']}")
    if found["unknown"]:
        out += ["", "이유 없음(표에 한 줄 더하면 사라짐):", "", *(f"- `{u}`" for u in found["unknown"])]
    return "\n".join(out)


def _log_moves(done, at):
    by_folder = {}
    for source, target in done:
        by_folder.setdefault(source.parent, []).append((source, target))
    for folder, moves in by_folder.items():
        path = folder / OLD / "옮긴_목록.md"
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n## {at}\n\n" + "".join(f"- {s.name} → {t.relative_to(folder / OLD)}\n" for s, t in moves))


def _held_text(places):
    """열린 지시·기억·지금.md — 여기 이름이 나오는 파일은 안 옮김."""
    texts = [repr([o for o in orders.state() if o["open"]])]
    files = [Path(places["sangsi"]).expanduser() / "지금.md"] if places.get("sangsi") else []
    from ..ledger import memory_mark
    try:
        files += sorted(Path(memory_mark.folder()).glob("*.md"))
    except ValueError:
        pass
    for path in files:
        if path.is_file():
            texts.append(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(texts)


def run(dry=False):
    places = config.places()
    main = places.get("main")
    default = Path(places["sangsi"]) / "자리_지도.md" if places.get("sangsi") else None
    map_file = Path(places.get("place_map") or default or "").expanduser()
    if not main or not map_file.is_file():
        print("문서 정리: places.toml 의 main 과 place_map(자리 지도)이 없어 건너뜀")
        return
    text = map_file.read_text(encoding="utf-8")
    found = plan(Path(main).expanduser(), text, _held_text(places), [o["id"] for o in orders.state() if o["open"]])
    at = worklog.kst_now()[:16].replace("T", " ")
    moved = None if dry else move(found["moves"])
    body = report(found, moved, at)
    if not dry:
        _log_moves(moved["done"], at)
        a, b = text.find(MARK_A), text.find(MARK_B)
        worklog.write_atomic(map_file, text[:a + len(MARK_A)] + f"\n{body}\n" + text[b:] if 0 <= a < b
                             else f"{text.rstrip()}\n\n{MARK_A}\n{body}\n{MARK_B}\n")
    print(body)
    for source, _ in found["moves"][:50] if dry else []:
        print(f"  옮길 것: {source}")
    for line in found["held"][:50]:
        print(f"  붙듦: {line}")
