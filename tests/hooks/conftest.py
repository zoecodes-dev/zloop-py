import json
import subprocess

import pytest

from zloop.core import paths, worklog
from zloop.hooks import entry
from zloop.session import roles

ROLES = """
[roles.lead]
[roles.worker1]
scratch = ["w1"]
[roles.run]
cwd = "{tmp}/runtree"
[roles.review]
review = true
send = "block"
"""


@pytest.fixture(autouse=True)
def setup(zloop_dirs, monkeypatch):
    (zloop_dirs / "roles.toml").write_text(ROLES.replace("{tmp}", str(zloop_dirs)))
    (zloop_dirs / "places.toml").write_text("")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(zloop_dirs / "claude"))
    for sid, role in [("w", "worker1"), ("l", "lead"), ("r", "review")]:
        roles.remember(sid, {"role": role})


def hook(event, sid="w", **payload):
    """(종료 코드, 출력 json 또는 {})."""
    code, out = entry.run(event, {"session_id": sid, **payload})
    return code, json.loads(out) if out else {}


def tool(name, sid="w", event="pre-tool", cwd="/", **tool_input):
    return hook(event, sid, tool_name=name, tool_input=tool_input, cwd=cwd)[1]


def bash(command, sid="w", **kw):
    return tool("Bash", sid, command=command, **kw)


def reason(out):
    spec = out.get("hookSpecificOutput", {})
    return spec.get("permissionDecisionReason") if spec.get("permissionDecision") == "deny" else None


def context(out):
    return out.get("hookSpecificOutput", {}).get("additionalContext", "")


def records(kind, sid="w"):
    return [r for r in worklog.read_session(sid) if r.get("kind") == kind]


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null",
                           *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    (path / "a.py").write_text("def total_price(x):\n    return x\n")
    git(path, "add", "a.py")
    git(path, "commit", "-qm", "init")
    return path
