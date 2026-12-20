import json
import os
import subprocess
import time

import pytest

from zloop.maint import cleanup, daily, order_audit, tidy, timer, tree_sync
from zloop.orders import orders

OLD = time.time() - 30 * 86400


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null",
                           *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def put(path, text="x", age_old=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if age_old:
        os.utime(path, (OLD, OLD))
    return path


MAP = """## 보고
| 이름 | 무엇 | 누가 | 규칙 |
|---|---|---|---|
| `*.md` | 글 | lead | 지난 14일 |
| 지금.md | 현재 | lead | 그대로 |
"""


def test_tidy_moves_only_old_unheld_files_and_never_overwrites(tmp_path):
    for name in ["a.md", "held.md", "지금.md", "몰라.txt"]:
        put(tmp_path / "보고" / name)
    put(tmp_path / "보고" / "new.md", age_old=False)
    plan = tidy.plan(tmp_path, MAP, held="held.md 를 봄")
    assert [m[0].name for m in plan["moves"]] == ["a.md"]
    assert plan["unknown"] == ["보고/몰라.txt"] and len(plan["held"]) == 1
    target = plan["moves"][0][1]
    put(target, "먼저 있던 것")
    assert tidy.move(plan["moves"])["clash"] == ["a.md"] and target.read_text() == "먼저 있던 것"
    target.unlink()
    assert len(tidy.move(plan["moves"])["done"]) == 1 and target.read_text() == "x"


@pytest.fixture
def trees(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    put(repo / "a.py", age_old=False)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "1")
    other = tmp_path / "repo-w1"
    git(repo, "worktree", "add", "-q", "--detach", str(other), "HEAD")
    put(repo / "a.py", "yy", age_old=False)
    git(repo, "commit", "-qam", "2")
    return repo, other


def test_tree_sync_moves_a_clean_detached_tree(trees):
    repo, other = trees
    args = {"trunk": "main", "busy": []}
    assert tree_sync.sync(other, dry=True, **args)["done"] == "옮길 것(dry)" and (other / "a.py").read_text() == "x"
    assert tree_sync.sync(other, **args)["done"] == "옮김 1" and (other / "a.py").read_text() == "yy"


@pytest.mark.parametrize("break_it,why", [
    (lambda t: put(t / "a.py", "mine"), "더러움"),
    (lambda t: git(t, "switch", "-qc", "topic"), "가지 위"),
])
def test_tree_sync_leaves_trees_with_local_state(trees, break_it, why):
    repo, other = trees
    break_it(other)
    got = tree_sync.sync(other, trunk="main", busy=[])
    assert got["done"] == "그대로" and why in got["why"]


def test_tree_sync_leaves_busy_tree(trees):
    repo, other = trees
    got = tree_sync.sync(other, trunk="main", busy=[(1, str(other.resolve()))])
    assert "도는 작업" in got["why"]


def test_cleanup_refuses_protected_and_unsaved_work(trees, tmp_path, zloop_dirs):
    repo, other = trees
    put(other / "new.txt")
    assert cleanup.remove(str(other), repo=repo, roots=[]) == 2 and other.exists()
    scratch = tmp_path / "scratch"
    keep = put(scratch / "scratch_w1" / "job" / ".keep").parent
    loose = put(scratch / "scratch_w1" / "junk" / "f").parent
    roots = [scratch]
    assert cleanup.remove(str(keep), repo=repo, roots=roots) == 2 and keep.exists()
    assert cleanup.remove(str(repo), repo=repo, roots=roots) == 2
    assert cleanup.remove(str(tmp_path), repo=repo, roots=roots) == 2
    assert cleanup.remove(str(loose), repo=repo, roots=roots) == 0 and not loose.exists()


def test_order_audit_lists_missing_directives_and_rechecks(tmp_path, zloop_dirs, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    rows = [{"type": "user", "origin": {"kind": "human"}, "timestamp": "2999-01-01T00:00:00Z",
             "message": {"content": "로그를 날짜별로 나눠 줘"}},
            {"type": "user", "timestamp": "2999-01-01T00:00:00Z", "message": {"content": "훅이 넣은 글"}}]
    put(tmp_path / "claude/projects/p/s.jsonl", "\n".join(map(json.dumps, rows)), age_old=False)
    (zloop_dirs / "roles.toml").write_text("[roles.worker1]\n")
    orders.add("검사 있는 일", "파일이 있음", who="worker1", first="파일부터 만들기", check="false")
    asked = []

    def ask(kind, prompt):
        asked.append(prompt)
        return [{"L": 1, "directive": True, "order": None, "text": "로그 나누기", "end": "날짜별 파일"}] if kind == "classify" else []

    got = order_audit.run(ask=ask, repo=str(tmp_path))
    assert got["utter"] == 1 and "훅이 넣은 글" not in asked[0]
    assert [a["text"] for a in got["added"]] == ["로그 나누기"]
    assert got["checked"][0]["verdict"] == "아직 안 됨"
    assert len([o for o in orders.state() if o["open"]]) == 1


def test_daily_runs_every_step_even_if_one_fails(capsys):
    def boom(dry):
        raise ValueError("깨짐")

    seen = []
    assert daily.run([("하나", boom), ("둘", lambda dry: seen.append(dry))], dry=True) == 1
    assert seen == [True] and "깨짐" in capsys.readouterr().out


def test_timer_files_name_one_daily_job(tmp_path):
    mac = timer.files("darwin", "/opt/zloop/bin/zloop", tmp_path)
    linux = timer.files("linux", "/opt/zloop/bin/zloop", tmp_path)
    assert [p.name for p in mac] == ["zloop-daily.plist"]
    assert sorted(p.name for p in linux) == ["zloop-daily.service", "zloop-daily.timer"]
    text = "".join([*mac.values(), *linux.values()])
    assert "/opt/zloop/bin/zloop" in text and "07:30" in text and "<integer>30</integer>" in text
