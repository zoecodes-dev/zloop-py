import json
from datetime import datetime, timedelta, timezone

import pytest
from conftest import git, records

from zloop.core import worklog
from zloop.hooks import commit_gate, pre_push

NOW = datetime(2026, 12, 20, 3, 0, tzinfo=timezone.utc)
SHA = "abcdef12" + "0" * 32
PLAN = "PUSH-PLAN 원격=origin 브랜치=main tip=abcdef12"


def said(text, ago=2):
    return {"type": "assistant", "timestamp": (NOW - timedelta(minutes=ago)).isoformat(),
            "message": {"content": [{"type": "text", "text": text}]}}


def human(text, ago=1):
    return {"type": "user", "origin": {"kind": "human"}, "timestamp": (NOW - timedelta(minutes=ago)).isoformat(),
            "message": {"content": text}}


def approve(lines, delegation=None):
    return pre_push.approval_for(lines, "main", SHA, NOW, delegation)


@pytest.mark.parametrize("answer", ["응", "네 올려", "푸시해 줘", "ok", "올려줘!", "좋아 푸시해"])
def test_yes_after_plan_approves(answer):
    assert approve([said(PLAN), human(answer)]) is None


@pytest.mark.parametrize("lines", [
    [human("응")],
    [said(PLAN), human("잠깐, 올리지 마")],
    [said(PLAN), human("올려도 돼?")],
    [said(PLAN.replace("abcdef12", "11111111")), human("응")],
    [said(PLAN, 90), human("응")],
    [said(PLAN, 50), human("응", 40)],
    [said(PLAN), human("<bash-input>git push</bash-input>")],
    [said(PLAN, 5), human("그건 취소", 4), said("네", 3), human("응")],
    [],
])
def test_not_an_approval(lines):
    assert approve(lines)


def test_question_about_cancel_is_not_a_cancel():
    lines = [said(PLAN, 5), human("푸시 취소도 돼?", 4), said("돼요. 올릴까요? 푸시", 3), human("응")]
    assert approve(lines) is None


def test_delegation_needs_only_the_plan(tmp_path):
    on = {"since": NOW - timedelta(hours=1), "until": NOW + timedelta(hours=1)}
    assert approve([said(PLAN)], on) is None
    assert approve([said(PLAN), human("올리지 마")], on)
    assert approve([], on)
    pre_push.delegate(until="23:59", now=NOW)
    assert pre_push.delegation(NOW)
    assert not pre_push.delegation(NOW + timedelta(days=2))
    pre_push.delegate(off=True, now=NOW)
    assert not pre_push.delegation(NOW)


def push(tmp_path, repo, url="https://example.com/r.git", lines=None, env=None, tty=False):
    sha = git(repo, "rev-parse", "HEAD")
    if lines is not None:
        d = tmp_path / "claude" / "projects" / "p"
        d.mkdir(parents=True, exist_ok=True)
        (d / "w.jsonl").write_text("\n".join(json.dumps(x) for x in lines))
    return pre_push.main(["origin", url], f"refs/heads/main {sha} refs/heads/main {'0' * 40}\n",
                         env if env is not None else {"CLAUDE_CODE_SESSION_ID": "w", "CLAUDECODE": "1"},
                         str(repo), NOW, lambda need: tty)


def test_push_gate(tmp_path, repo):
    assert push(tmp_path, repo)[0] == 1
    plan = pre_push.plan_line(str(repo), "origin")
    assert push(tmp_path, repo, lines=[said(plan), human("응")])[0] == 0
    assert records("push")[-1]["allow"] is True


def test_local_remote_passes_and_outside_claude_asks(tmp_path, repo):
    assert push(tmp_path, repo, url="/some/bare.git")[0] == 0
    assert push(tmp_path, repo, env={}, tty=True)[0] == 0
    assert push(tmp_path, repo, env={}, tty=False)[0] == 1


def commit(repo, tmp_path, sid="w"):
    msg = tmp_path / "msg"
    msg.write_text("고침\n")
    return commit_gate.main(str(msg), {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": sid}, str(repo))


def test_commit_needs_intent_once_per_commit(repo, tmp_path):
    git(repo, "remote", "add", "origin", "https://example.com/r.git")
    (repo / "a.py").write_text("x = 2\n")
    git(repo, "add", "a.py")
    assert commit(repo, tmp_path, "none")[0] == 0
    code, err = commit(repo, tmp_path)
    assert code == 1 and "의도" in err
    worklog.append({"no": worklog.next_no(), "sid": "w", "kind": "intent"})
    assert commit(repo, tmp_path)[0] == 0
    assert commit(repo, tmp_path)[0] == 1
