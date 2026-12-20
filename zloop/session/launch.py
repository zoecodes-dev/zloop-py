"""역할 세션 띄우기·이어 열기·VS Code 작업."""
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

from ..core import config, paths, worklog
from ..pc import host as pc_host
from . import roles

CWD_BYTES = 64 * 1024


def handover_dirs():
    places = config.places()
    found = [places.get("handover"), *places.get("old_handovers", [])]
    return [Path(d).expanduser() for d in found if d]


def latest(directories, prefix):
    """이름의 날짜가 먼저, 같으면 고친 시각. 옛 파일을 고쳐도 안 뽑힘."""
    prefixes = tuple(prefix if isinstance(prefix, list) else [prefix])
    found = []
    for directory in directories:
        for path in directory.glob("*.md"):
            if path.name.startswith(prefixes):
                date = re.search(r"\d{8}", path.name)
                found.append(((date.group(0) if date else "", path.stat().st_mtime), path))
    return max(found)[1] if found else None


def find_transcript(sid):
    if not re.fullmatch(r"[\w-]+", sid):
        return None
    return next((Path.home() / ".claude" / "projects").glob(f"*/{sid}.jsonl"), None)


def cwd_of(transcript):
    """이어 열기는 그 대화가 돌던 폴더라야 함."""
    with open(transcript, "rb") as f:
        head = f.read(CWD_BYTES).decode("utf-8", "replace")
    m = re.search(r'"cwd":\s*"((?:[^"\\]|\\.)*)"', head)
    return json.loads(f'"{m.group(1)}"') if m else None


def last_session(role):
    """역할 세션 중 대화 기록을 가장 늦게 고친 것 (sid, cwd)."""
    found = []
    for record in paths.state("sessions").glob("*.json"):
        rec = roles.read_rec(record.stem)
        transcript = rec and rec.get("role") == role and find_transcript(record.stem)
        if transcript:
            found.append((transcript.stat().st_mtime, record.stem, transcript))
    if not found:
        return None
    _, sid, transcript = max(found)
    return sid, cwd_of(transcript)


def _env(config_dir):
    # 앱과 계정 파일을 따로 두는 PC 는 ~/.claude-cli
    directory = Path.home() / (config_dir or ".claude-cli")
    if config_dir and not directory.exists():
        raise ValueError(f"계정 폴더 ~/{config_dir} 없음 — 먼저 로그인")
    extra = f" CLAUDE_CONFIG_DIR={shlex.quote(str(directory))}" if directory.exists() else ""
    return f"CLAUDE_CODE_NO_FLICKER=1{extra}"


def line_for(name, cwd=None, resume=False):
    """그 역할 세션을 여는 셸 한 줄."""
    table = config.roles()
    role = roles.role_by_name(name, table)
    if not role:
        raise ValueError(f"역할표에 없는 역할: {name}")
    r = table[role]
    env = _env(r.get("config_dir"))
    flags = " ".join(f"--{k} {shlex.quote(str(r[k]))}" for k in ("model", "effort") if r.get(k))
    home_dir = cwd or (str(Path(r["cwd"]).expanduser()) if r.get("cwd") else None)
    if resume:
        last = last_session(role)
        where = last and (last[1] or home_dir)
        if where:
            return f"cd {shlex.quote(where)} && {env} claude --resume {last[0]} {flags}".rstrip()
        print(f"{role}: 이어 열 세션 없음 — 인계서로 새로 엶", file=sys.stderr)
    if not home_dir:
        raise ValueError(f"{role} 은 작업 폴더가 정해져 있지 않음 — --cwd <폴더> 로 주세요")
    title = (r.get("names") or [role])[0]
    handover = latest(handover_dirs(), r["handover"]) if r.get("handover") else None
    first = f" {shlex.quote(f'{handover} 의 §0 을 읽고 재개')}" if handover else ""
    return f"cd {shlex.quote(home_dir)} && {env} claude {flags} -n {shlex.quote(title)}{first}"


def open_tab(name, line):
    subprocess.run(pc_host().tab_command(name, line, config.places()), check=True)


def always_on():
    return [role for role, r in config.roles().items() if not r.get("on_demand")]


def _zloop_command():
    return [sys.executable, "-m", "zloop.cli"]


def _tasks(command):
    def task(label, args):
        run = shlex.join([*command, "session", "launch", *args])
        return {"label": label, "type": "shell", "command": f'eval "$({run})"',
                "options": {"shell": {"executable": "/bin/bash", "args": ["-lc"]}},  # 로그인 셸이라야 claude 가 잡힘
                "presentation": {"panel": "dedicated"}}

    everyone = list(config.roles())
    return [*(task(r, [r]) for r in everyone),
            {"label": "모두 재개", "dependsOn": always_on(), "problemMatcher": []},
            *(task(f"resume {r}", [r, "--resume"]) for r in everyone),
            {"label": "모두 resume", "dependsOn": [f"resume {r}" for r in always_on()], "problemMatcher": []}]


def install_tasks(command=None):
    """~/.vscode/tasks.json 을 만들거나 빠진 작업만 더함. (경로, 더한 이름)."""
    command = command or _zloop_command()
    wanted = _tasks(command)
    path = Path.home() / ".vscode" / "tasks.json"
    marker = shlex.join([*command, "session", "launch"])
    text = path.read_text(encoding="utf-8") if path.exists() else None
    if text is not None and marker not in text:
        path = path.with_name("tasks.zloop.json")  # 남의 파일은 안 건드림
        text = None
    if text is None:
        data, added = {"version": "2.0.0", "tasks": wanted}, [t["label"] for t in wanted]
    else:
        data = json.loads(text)
        have = {t.get("label") for t in data["tasks"]}
        new = [t for t in wanted if "command" in t and t["label"] not in have]
        added = [t["label"] for t in new]
        if not added:
            return path, []
        bundles = {t["label"]: t for t in wanted if "command" not in t}
        merged = [{**t, "dependsOn": [*t.get("dependsOn", []),
                                      *(n for n in added if n in bundles[t["label"]]["dependsOn"])]}
                  if t.get("label") in bundles else t for t in data["tasks"]]
        data = {**data, "tasks": [*merged, *new]}
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return path, added
