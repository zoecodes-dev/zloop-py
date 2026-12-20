import json
import os

import pytest

from zloop.core import paths
from zloop.session import launch


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    handover = tmp_path / "인계서"
    handover.mkdir(parents=True)
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    paths.places_file().write_text(f'handover = "{handover}"\n', encoding="utf-8")
    paths.roles_file().write_text(
        '[roles.lead]\nnames=["lead"]\nmodel="fable"\neffort="xhigh"\ncwd="~/repo"\nhandover="인계서_lead_"\n'
        '[roles.run]\nmodel="opus"\neffort="medium"\n'
        '[roles.review]\nmodel="opus"\neffort="high"\ncwd="/r"\nconfig_dir=".claude-x"\non_demand=true\n',
        encoding="utf-8")
    return home


def handover_file(name, age=0):
    path = paths.places_file().parent / "인계서" / name
    path.write_text("## §0\n")
    if age:
        stamp = path.stat().st_mtime - age
        os.utime(path, (stamp, stamp))
    return path


def test_new_session_reads_latest_handover_by_name_date(home):
    handover_file("인계서_lead_20261201_밤.md")
    newest = handover_file("인계서_lead_20261202_낮.md", age=100)
    line = launch.line_for("lead")
    assert line.startswith(f"cd {home}/repo && CLAUDE_CODE_NO_FLICKER=1 claude --model fable --effort xhigh -n lead ")
    assert f"{newest} 의 §0 을 읽고 재개" in line


def test_separate_config_dir(home):
    with pytest.raises(ValueError, match="claude-x"):
        launch.line_for("review")
    (home / ".claude-x").mkdir()
    assert f"CLAUDE_CONFIG_DIR={home}/.claude-x " in launch.line_for("review")


def test_unknown_role_and_missing_cwd(home):
    with pytest.raises(ValueError, match="없는 역할"):
        launch.line_for("x")
    with pytest.raises(ValueError, match="--cwd"):
        launch.line_for("run")
    assert launch.line_for("run", cwd="/a b").startswith("cd '/a b' && ")


def test_resume_opens_latest_transcript_in_its_folder(home):
    projects = home / ".claude/projects/p"
    projects.mkdir(parents=True)
    sessions = paths.state("sessions")
    sessions.mkdir(parents=True)
    for sid, age, role in (("old", 100, "lead"), ("new", 0, "lead"), ("other", -100, "run")):
        transcript = projects / f"{sid}.jsonl"
        transcript.write_text(json.dumps({"cwd": f"/work/{sid}"}) + "\n")
        stamp = transcript.stat().st_mtime - age
        os.utime(transcript, (stamp, stamp))
        (sessions / f"{sid}.json").write_text(json.dumps({"role": role}))
    assert launch.line_for("lead", resume=True) == (
        "cd /work/new && CLAUDE_CODE_NO_FLICKER=1 claude --resume new --model fable --effort xhigh")


def test_resume_without_session_falls_back_to_new(home, capsys):
    assert " -n lead" in launch.line_for("lead", resume=True)
    assert "이어 열 세션 없음" in capsys.readouterr().err


def test_vscode_tasks_skip_on_demand_in_the_bundle_and_keep_user_file(home):
    path, added = launch.install_tasks(command=["/z/python", "-m", "zloop.cli"])
    data = json.loads(path.read_text())
    tasks = {t["label"]: t for t in data["tasks"]}
    assert tasks["모두 재개"]["dependsOn"] == ["lead", "run"] and "review" in tasks
    assert tasks["resume lead"]["command"] == 'eval "$(/z/python -m zloop.cli session launch lead --resume)"'
    assert launch.install_tasks(command=["/z/python", "-m", "zloop.cli"])[1] == []
    tasks["lead"]["command"] = "손댄 것"
    data["tasks"] = [t for t in data["tasks"] if t["label"] != "run"]
    path.write_text(json.dumps(data))
    assert launch.install_tasks(command=["/z/python", "-m", "zloop.cli"])[1] == ["run"]
    assert "손댄 것" in path.read_text()


def test_existing_foreign_tasks_file_is_not_touched(home):
    theirs = home / ".vscode/tasks.json"
    theirs.parent.mkdir()
    theirs.write_text('{"tasks": []} // 주석')
    path, _ = launch.install_tasks()
    assert path.name == "tasks.zloop.json" and theirs.read_text() == '{"tasks": []} // 주석'
