"""SessionStart: 훅이 조용히 꺼진 것을 알림. `zloop hook health` 로도 돎."""
# shortcut: 훅이 이 파이썬으로 돌므로 파이썬·zloop 이 통째로 없으면 못 알림
import json
import os
import re
from pathlib import Path

from ..core import config
from . import common

TEMPLATES = Path(__file__).parent.parent / "templates"


def check(settings=None, githooks=None, hooks_path=None):
    """고칠 것. 없으면 ''."""
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    settings = settings or claude / "settings.json"
    githooks = githooks or Path.home() / ".git-hooks"
    if hooks_path is None:
        hooks_path = common.git(None, "config", "--global", "--get", "core.hooksPath") or ""
    bad = []
    try:
        table = json.loads(Path(settings).read_text(encoding="utf-8")).get("hooks", {})
        commands = [h.get("command", "") for groups in table.values() for g in groups for h in g.get("hooks", [])]
        if not any(re.search(r"""zloop["']?\s+hook\s""", c) for c in commands):
            bad.append(f"settings 에 zloop 훅 줄 없음: {settings}")
    except (OSError, ValueError, AttributeError):
        bad.append(f"settings 를 못 읽음: {settings}")
    for name in ("pre-push", "commit-msg"):
        path = Path(githooks) / name
        if not (os.access(path, os.X_OK) and "zloop" in path.read_text(encoding="utf-8", errors="replace")):
            bad.append(f"git {name} 가 zloop 관문을 안 부름: {path}")
    if os.path.expanduser(hooks_path) != str(githooks):
        bad.append(f"전역 core.hooksPath 가 {githooks} 아님: {hooks_path or '(없음)'}")
    charter = common.places_path("charter")
    if charter and not Path(charter).is_file():
        bad.append(f"헌장 없음: {charter}")
    style = common.places_path("style_md")
    if style and "<!-- 서브에이전트:시작 -->" not in (Path(style).read_text(encoding="utf-8") if Path(style).is_file() else ""):
        bad.append(f"문체 파일 서브에이전트 표지 없음: {style}")
    return "zloop 건강 검사 — 고칠 것:\n" + "\n".join(f"- {b}" for b in bad) if bad else ""


def at_start(payload, role):
    text = check()
    return {"context": text, "system": text} if text else None
