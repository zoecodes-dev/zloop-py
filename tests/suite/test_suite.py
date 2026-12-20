import json
import subprocess
import sys

import pytest

from zloop.suite import merge, runner, scope

CONFIG = f"""
tests = ["test_*.py"]
run = ["{sys.executable}", "{{file}}"]
"""
PASS = "from lib import value\nprint('ok')\n"
FAILS = "print('✖ {name}')\nraise SystemExit(1)\n"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null",
                           *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def commit(repo, **files):
    for name, body in files.items():
        path = repo / name.replace("__", "/")
        path.parent.mkdir(exist_ok=True)
        path.write_text(body) if body is not None else path.unlink()
    git(repo, "add", "-A", ".")
    git(repo, "commit", "-qm", "c")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    (path / ".zloop-suite.toml").write_text(CONFIG)
    commit(path, **{"lib.py": "value = 1\n", "other.py": "x = 1\n", "test_ok.py": PASS, "test_other.py": "import other\n",
                    "test_bad.py": FAILS.format(name="old")})
    return path


def run(repo, **kw):
    kw.setdefault("files", scope.all_tests(repo, "HEAD", runner.load(repo)))
    return runner.run_suite(repo, "HEAD", config=runner.load(repo), **kw)


def status(result):
    return {r["file"]: r["status"] for r in result["results"]}


def test_runs_each_file_in_a_copy_and_reuses_the_ledger(repo):
    (repo / "lib.py").write_text("raise SystemExit('작업 사본은 안 봄')\n")
    first = run(repo)
    assert status(first) == {"test_ok.py": "pass", "test_other.py": "pass", "test_bad.py": "fail"}
    assert [r["fails"] for r in first["results"] if r["file"] == "test_bad.py"] == [["old"]]
    second = run(repo)
    assert {r["from"] for r in second["results"]} == {"ledger"}
    assert [r["from"] for r in run(repo, rerun_fail=True)["results"] if r["file"] == "test_bad.py"] == ["run"]


def test_over_budget_leaves_files_and_the_next_call_continues(repo):
    first = run(repo, budget=0, jobs=1)
    assert first["left"] and runner.exit_code(first) == 3
    assert not run(repo)["left"]


def test_timeout(repo):
    commit(repo, **{"test_slow.py": "import time\ntime.sleep(30)\n"})
    assert status(run(repo, files=["test_slow.py"], timeout=1)) == {"test_slow.py": "timeout"}


def test_touched_runs_only_consumers(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, **{"lib.py": "value = 2\n"})
    assert scope.touched_tests(repo, base, "HEAD", runner.load(repo)) == ["test_ok.py"]


def test_baseline_splits_new_from_old_failures(repo):
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, **{"test_ok.py": FAILS.format(name="broke"), "test_new.py": FAILS.format(name="n"),
                    "test_bad.py": "print('✖ old')\nprint('✖ fresh')\nraise SystemExit(1)\n"})
    result = run(repo)
    runner.compare(repo, base, result, runner.load(repo))
    vs = {r["file"]: r.get("vs") for r in result["results"]}
    assert vs["test_ok.py"] == "새 실패" and vs["test_new.py"] == "새 파일 실패" and vs["test_bad.py"] == "새 실패"
    assert next(r for r in result["results"] if r["file"] == "test_bad.py")["new_tests"] == ["fresh"]
    assert runner.exit_code(result) == 1
    old = run(repo, files=["test_bad.py"])
    runner.compare(repo, "HEAD", old, runner.load(repo))
    assert old["results"][0]["vs"] == "기존 실패" and runner.exit_code(old) == 0


def test_single_repeats_without_the_ledger(repo, capsys):
    assert runner.main(["--repo", str(repo), "--single", "test_bad.py", "--times", "3"]) == 1
    assert "fail 3" in capsys.readouterr().out


def test_command_writes_a_report_and_needs_a_config(repo, capsys, tmp_path):
    assert runner.main(["--repo", str(repo), "--all"]) == 1
    path = capsys.readouterr().out.split("→ ")[1].split()[0]
    assert "test_bad.py" in open(path).read() and json.loads(open(path[:-3] + ".json").read())["results"]
    (repo / ".zloop-suite.toml").unlink()
    git(repo, "commit", "-qam", "no config")
    with pytest.raises(ValueError, match="suite"):
        runner.main(["--repo", str(repo), "--all"])


def test_merge_bundle_chains_topic_branches_and_drops_conflicts(repo, tmp_path):
    origin = tmp_path / "origin.git"
    git(repo, "init", "-q", "--bare", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    for name, files in [("fix/1-a", {"lib.py": "value = 2\n"}), ("fix/2-b", {"lib.py": "value = 3\n"}),
                        ("feat/3-c", {"other.py": "x = 2\n"})]:
        git(repo, "switch", "-qc", name, "main")
        commit(repo, **files)
        git(repo, "push", "-q", "origin", name)
    git(repo, "fetch", "-q", "origin")
    made = merge.plan(str(repo), "origin", "main")
    assert [x["branch"] for x in made["in"]] == ["feat/3-c", "fix/1-a"]
    assert [x["branch"] for x in made["out"]] == ["fix/2-b"]
    assert git(repo, "show", f"{made['sha']}:other.py") == "x = 2"


def test_node_summary_heading_is_not_a_test_name(repo):
    body = "print('✖ failing tests:\\n\\n✖ red one (0.47ms)')\nraise SystemExit(1)\n"
    commit(repo, **{"test_node.py": body})
    assert run(repo, files=["test_node.py"])["results"][0]["fails"] == ["red one"]
