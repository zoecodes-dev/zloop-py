"""결정 장부(md 표) — add·close·supersede·tidy·월별 보관."""
import re
from datetime import date, datetime
from pathlib import Path

from ..channel import send
from ..core import config, lock, paths, worklog

HEAD = "| 번호 | 날짜 | 올린 역할 |"
TAGS = ("결정", "푸시", "PR", "손")
CONTRAST = re.compile(r"대조\s*[:：]\s*\S")
SAME_DAYS = 14
ARCHIVE_DIR = "중요결정_보관"
ARCHIVE_MAX = 2_000_000  # 바이트 — 넘으면 add 가 닫힌 행을 옮김
# shortcut: 긴 행을 막는 상한. 진짜 장부가 걸리면 올림
ROW_MAX = 1000


def file():
    places = config.places()
    if places.get("ledger"):
        return Path(places["ledger"]).expanduser()
    if places.get("sangsi"):
        return Path(places["sangsi"]).expanduser() / "중요결정_필요_누적.md"
    raise ValueError(f"장부 자리가 없음 — {paths.places_file()} 의 sangsi 나 ledger")


def today():
    return datetime.now(worklog.KST).strftime("%m%d")


def date_of(mmdd):
    """월일만 적힌 칸 — 오늘보다 뒤면 지난해."""
    now = datetime.now(worklog.KST).date()
    try:
        found = date(now.year, int(mmdd[:2]), int(mmdd[2:4]))
        return found if found <= now else found.replace(year=now.year - 1)
    except (ValueError, TypeError):
        return None


def age(mmdd):
    found = date_of(mmdd)
    return None if found is None else (datetime.now(worklog.KST).date() - found).days


def cell(text):
    return re.sub(r"\s*\n\s*", " ", str(text)).replace("|", "\\|").strip()


def cells(line):
    return [c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]]


def rows(text):
    out = []
    for line in text.split("\n"):
        if re.match(r"\| \d+ \|", line):
            c = cells(line) + [""] * 5
            out.append({"n": int(c[0]), "d": c[1], "role": c[2], "what": c[3], "why": c[4], "st": cells(line)[-1],
                        "line": line})
    return out


def is_open(row):
    """머리가 「열림」 이어도 칸 안에 닫힘 표지가 있으면 닫힌 행."""
    return bool(re.match(r"(열림|·\s*덧)", row["st"])) and not re.search(r"닫힘\s*[(（]|\*\*[^*]*닫힘|결정됨", row["st"])


def archive_files(path=None):
    path = path or file()
    return sorted(p for p in (path.parent / ARCHIVE_DIR).glob("*.md") if re.fullmatch(r"\d{4}-\d{2}\.md", p.name))


def _read(path):
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ValueError(f"장부 파일 없음: {path}") from None


def _table(path):
    text = _read(path)
    if HEAD not in text:
        raise ValueError(f"장부 표 머리 없음: {path}")
    return text


def all_rows(path=None):
    """본 장부와 보관 파일의 행, 번호 차례."""
    path = path or file()
    found = [r for p in (path, *archive_files(path)) for r in rows(_read(p))]
    return sorted(found, key=lambda r: r["n"])


def open_rows():
    return [r for r in rows(_read(file())) if is_open(r)]


def _locate(n, path):
    for p in (path, *archive_files(path)):
        for r in rows(_read(p)):
            if r["n"] == n:
                return p, r
    return None, None


def show(n):
    path, row = _locate(int(n), file())
    if not row:
        raise ValueError(f"장부 {n} 행 없음")
    return f"{path}\n{row['line']}"


def keys(text):
    """같은 대상 표지. 코드 파일 이름은 여러 결정이 같이 써서 뺌."""
    return set(re.findall(r"\bO\d{4,6}\b", text)) | set(re.findall(r"[\w가-힣.\-]+\.(?:md|xlsx|html)\b", text))


def tag_of(what):
    m = re.match(r"\s*\[([^\]]+)\]", what or "")
    return re.sub(r"^오너 결정$", "결정", m.group(1) if m else "결정")


def related(found, text):
    """14일 안의 결정 행 가운데 같은 대상."""
    if tag_of(text) != "결정":
        return []
    mine, out = keys(text), []
    for r in found:
        days = age(r["d"])
        if tag_of(r["what"]) == "결정" and days is not None and days <= SAME_DAYS:
            shared = sorted(mine & keys(f"{r['what']} {r['why']}"))
            if shared:
                out.append({**r, "shared": shared})
    return out


def brief(r):
    return f"장부 {r['n']}({r['role']}, {r['d']}) {r['what'][:50]} — 상태: {r['st'][:70]}"


def _locked():
    return lock.locked(paths.state("ledger.flock"), timeout=30)


def _set_status(path, n, status):
    lines = _read(path).split("\n")
    i = next(i for i, line in enumerate(lines) if line.startswith(f"| {n} |"))
    lines[i] = f"| {' | '.join([*cells(lines[i])[:-1], cell(status)])} |"
    worklog.write_atomic(path, "\n".join(lines))


def _check_new(role, what, why, options, recommend):
    if not all(str(x).strip() for x in (role, what, why, options, recommend)):
        raise ValueError("역할·무엇·왜·선택지·추천에 빈 칸 없이")
    tag = tag_of(what)
    if tag not in TAGS:
        raise ValueError(f"「무엇」 머리 표지는 {' · '.join(f'[{t}]' for t in TAGS)} 가운데 하나(없으면 [결정])")
    if tag == "푸시" and not re.search(r"브랜치=\S+ tip=[0-9a-f]{8}", f"{what} {why}"):
        raise ValueError("[푸시] 행은 「브랜치=<가지> tip=<8자>」 를 그대로")
    if tag != "결정" and all(re.search(rf"(^|\s){k}\s*[.:：)—]", options) for k in ("가", "나")):
        raise ValueError("선택지가 가 · 나로 갈리면 [결정] 행")
    if tag != "결정" and not CONTRAST.search(f"{why} {options}"):
        why = f"{why} · 대조: 해당 없음 — 승인 요청"
    if not CONTRAST.search(f"{why} {options}"):
        raise ValueError("왜·선택지 칸에 「대조: <본 자리 또는 해당 없음 — 까닭>」 — 이미 정해지는 일은 올리지 않음")
    return why


def add(role, what, why, options, recommend, separate=None):
    why = _check_new(role, what, why, options, recommend)
    path = file()
    with _locked():
        text = _table(path).rstrip()
        if not text.split("\n")[-1].startswith("|"):
            raise ValueError(f"표가 파일 끝이 아님: {path}")
        same = related(rows(text), f"{what} {why}")
        other = [r for r in same if r["role"] != role and is_open(r)]
        if other and not separate:
            listed = "\n".join(f"  {brief(r)} [{','.join(r['shared'])}]" for r in other)
            raise ValueError("다른 역할이 같은 대상으로 연 장부 행 있음 — 같은 결정이면 그 행에 잇고, "
                             f"다른 결정이면 --separate \"<까닭>\"\n{listed}")
        n = max([0, *(r["n"] for r in all_rows(path))]) + 1
        status = f"열림 · 따로({separate})" if separate else "열림"
        line = f"| {n} | {today()} | " + " | ".join(map(cell, (role, what, why, options, recommend, status))) + " |"
        if len(line) > ROW_MAX:
            raise ValueError(f"행이 {len(line)}자 — {ROW_MAX}자까지. 근거는 문서에 두고 이름만")
        worklog.write_atomic(path, f"{text}\n{line}\n")
        numbers = [r["n"] for r in rows(f"{text}\n{line}")]
        moved = _archive(path, dry=False, force=False)
    return {"n": n, "file": path, "dups": sorted({x for x in numbers if numbers.count(x) > 1}),
            "related": same, "archive": moved}


def _month(row):
    found = date_of(row["d"])
    return f"{found.year}-{found.month:02d}"


def _archive(path, dry, force):
    text = _table(path)
    go = []
    for r in rows(text):
        closed = re.search(r"닫힘\s*(\d{4})\b", r["st"])
        days = age(closed.group(1) if closed else r["d"])
        if not is_open(r) and date_of(r["d"]) and days is not None and days >= SAME_DAYS:
            go.append(r)
    result = {"size": len(text.encode()), "max": ARCHIVE_MAX, "moved": len(go), "done": False}
    if dry or not go or (not force and result["size"] <= ARCHIVE_MAX):
        return result
    folder = path.parent / ARCHIVE_DIR
    folder.mkdir(exist_ok=True)
    head = next(i for i, line in enumerate(text.split("\n")) if line.startswith(HEAD))
    table = "\n".join(text.split("\n")[head:head + 2])
    for month in sorted({_month(r) for r in go}):
        target = folder / f"{month}.md"
        old = target.read_text(encoding="utf-8").rstrip() if target.exists() else f"# 중요결정 보관 {month}\n\n{table}"
        have = {r["line"] for r in rows(old)}
        new = [r["line"] for r in go if _month(r) == month and r["line"] not in have]
        worklog.write_atomic(target, "\n".join([old, *new]) + "\n")
    # 보관을 다 쓴 뒤 본 파일 — 중간에 끊겨도 행을 잃지 않음
    gone = {r["line"] for r in go}
    worklog.write_atomic(path, "\n".join(line for line in text.split("\n") if line not in gone))
    return {**result, "done": True}


def archive(dry=False, force=False):
    path = file()
    with _locked():
        return _archive(path, dry, force)


def close(n, by, answer, same=()):
    """닫고, 올린 역할에 채널 글. 글을 못 써도 닫힘은 남음."""
    if not (n and by and answer):
        raise ValueError("번호·닫는 역할·답이 모두 필요")
    path = file()
    with _locked():
        found = rows(_table(path))
        row = next((r for r in found if r["n"] == int(n)), None)
        if not row:
            where, old = _locate(int(n), path)
            raise ValueError(f"장부 {n} 은 보관 파일에 있음(이미 닫힘): {where}" if old else f"장부 {n} 행 없음")
        if not is_open(row):
            raise ValueError(f"장부 {n} 이미 닫힘 — 상태: {row['st'][:80]}")
        others = []
        for m in same:
            other = next((r for r in found if r["n"] == int(m)), None)
            if not other:
                raise ValueError(f"장부 {m} 행 없음")
            if is_open(other) and other["n"] != row["n"]:
                others.append(other)
        keep = re.sub(r"^열림\s*", "", row["st"])
        hm = datetime.now(worklog.KST).strftime("%H:%M")[:4] + "x"
        _set_status(path, row["n"], f"닫힘 {today()} {hm} — {answer}" + (f" {keep}" if keep else ""))
        for other in others:
            _set_status(path, other["n"],
                        f"닫힘 {today()} — 장부 {row['n']}({row['role']}) 과 같은 결정, {row['n']} 으로 합침")
    skip = {row["n"], *(r["n"] for r in others)}
    near = [r for r in related(found, f"{row['what']} {row['why']}") if r["n"] not in skip and is_open(r)]
    to = [x for x in dict.fromkeys([row["role"], *(r["role"] for r in others + near)]) if x and x != by]
    result = {"row": row, "merged": others, "to": to, "channel": None, "error": None}
    if to:
        try:
            result["channel"] = _tell(by, to, row, answer, others, near)
        except (OSError, ValueError) as e:
            result["error"] = f"채널 글 못 씀: {e}"
    return result


def _tell(by, to, row, answer, merged, near):
    path = send.create(by, "·".join(to), f"장부 {row['n']} 오너 답 — {answer[:40]}")
    body = [f"# {by} → {'·'.join(to)} · 장부 {row['n']} 오너 답", "",
            f"- 장부 {row['n']}({row['role']}): {row['what'][:160]}", f"- 답: {answer}",
            *(f"- 같은 결정이라 합침: 장부 {r['n']}({r['role']})" for r in merged),
            *(f"- 같은 대상 열린 행: {brief(r)} — 이 답으로 닫을지 {r['role']} 판단" for r in near), ""]
    worklog.write_atomic(path, "\n".join(body))
    return path


def supersede(old, new, why=""):
    """지우지 않고 표지. 옛 행은 열림 머리를 떼어 닫힘."""
    if not old or not new or int(old) == int(new):
        raise ValueError("옛 번호와 새 번호(서로 다름)가 필요")
    path = file()
    with _locked():
        old_path, o = _locate(int(old), path)
        new_path, n = _locate(int(new), path)
        if not o or not n:
            raise ValueError(f"장부 {new if o else old} 행 없음")
        if o["st"].startswith("⤳ 뒤집힘"):
            return {"old": o["n"], "new": n["n"], "already": True}
        rest = re.sub(r"^열림\s*", "", o["st"])
        _set_status(old_path, o["n"], f"⤳ 뒤집힘(→ 장부 {n['n']}{f' · {why}' if why else ''}) {rest}".rstrip())
        if f"장부 {o['n']} 뒤집음" not in n["st"]:
            _set_status(new_path, n["n"], f"{n['st']} · 장부 {o['n']} 뒤집음")
    return {"old": o["n"], "new": n["n"], "already": False}


def tidy(dry=False):
    """머리만 「열림」 인 닫힌 행의 머리를 고침."""
    path = file()
    with _locked():
        stale = [r for r in rows(_table(path)) if re.match(r"(열림|·\s*덧)", r["st"]) and not is_open(r)]
        if not dry:
            for r in stale:
                rest = re.sub(r"^열림\s*(·\s*)?", "", r["st"])
                _set_status(path, r["n"], f"닫힘(칸 안 표지) · {rest}")
    return [r["n"] for r in stale]
