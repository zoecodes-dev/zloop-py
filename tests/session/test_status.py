import json
import os
from datetime import datetime, timedelta

from zloop.core import paths, worklog
from zloop.session import handoff, status

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=worklog.KST)


def record(role, minutes_ago, **extra):
    return {"role": role, "ts": (NOW - timedelta(minutes=minutes_ago)).isoformat(), "kind": "cmd", **extra}


def test_who_says_resume_only_when_quiet():
    records = [record("lead", 10), record("run", 1), record("design", 5, agent="a1"), record("worker1", 30)]
    rows = {r["role"]: r for r in status.who(records, {"worker1": {"min": 4, "word": "pytest"}}, NOW)}
    assert [rows[r]["ok"] for r in ("lead", "run", "design", "worker1")] == [True, False, False, False]
    assert "resume 가능" in status.line(rows["lead"]) and "4분째 — pytest" in status.line(rows["worker1"])


def test_shells_are_matched_to_role_sessions():
    ps = ("  10   1 01:00:00 claude --model opus -n worker1\n"
          "  11  10    05:30 /bin/zsh -c source x/shell-snapshots/s.sh && eval 'cd /a && FOO=1 pytest -q'\n")
    assert status.shells_from(ps) == {"worker1": {"min": 5, "word": "pytest"}}


def test_first_word_hides_arguments():
    assert status.first_word("cd /a && TOKEN=abc curl -H x") == "curl"
    assert status.first_word("python3 tools/run.py --key abc") == "python3 run.py"
    assert status.first_word("for f in *; do rm $f; done") == "rm"


def test_waiting_drops_marks_once_the_transcript_moves(tmp_path):
    folder = paths.state("waiting")
    folder.mkdir(parents=True)
    moved, still = tmp_path / "moved.jsonl", tmp_path / "still.jsonl"
    for path, offset in ((moved, 60), (still, -60)):
        path.write_text("")
        stamp = (NOW + timedelta(seconds=offset - 300)).timestamp()
        os.utime(path, (stamp, stamp))
    for sid, transcript, minutes in (("a", moved, 5), ("b", still, 5), ("c", None, 45)):
        (folder / f"{sid}.json").write_text(json.dumps(
            {"role": "lead", "kind": "허락", "ts": (NOW - timedelta(minutes=minutes)).isoformat(),
             "transcript": transcript and str(transcript)}))
    assert [(x["sid"], x["min"]) for x in status.waiting(NOW, live=set())] == [("b", 5)]


def setup_handover(tmp_path):
    folder = tmp_path / "h"
    folder.mkdir()
    paths.places_file().write_text(f'handover = "{folder}"\n', encoding="utf-8")
    paths.roles_file().write_text('[roles.lead]\nhandover="h_lead_"\n[roles.design]\nhandover="h_design_"\n'
                                  '[roles.run]\n', encoding="utf-8")
    (folder / "h_lead_20261220.md").write_text("x")
    old = folder / "h_design_20261220.md"
    old.write_text("x")
    os.utime(old, (0, 0))
    return folder


def test_handoff_check_uses_modification_time(tmp_path):
    setup_handover(tmp_path)
    rows = {r["role"]: r["done"] for r in handoff.written([], since=1000)}
    assert rows == {"lead": True, "design": False, "run": False}


def test_resume_plan_and_moved(tmp_path):
    folder = setup_handover(tmp_path)
    plan = dict(handoff.resume_plan(["lead", "run"]))
    assert plan["lead"].endswith(str(folder / "h_lead_20261220.md")) and "인계서 없음" in plan["run"]
    worklog.append({"kind": "cmd", "role": "lead", "sid": "s", "ts": worklog.kst_now()})
    assert handoff.moved(["lead", "run"], since=0) == {"lead": True, "run": False}
