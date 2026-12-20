import hashlib
import json
import os
import time

import pytest

from zloop import cli
from zloop.hooks import git_guard
from zloop.review import clean, codex_watcher as cw, queue, wait


@pytest.fixture
def channel(zloop_dirs):
    (zloop_dirs / "places.toml").write_text(f'channels = "{zloop_dirs}/ch"\n')
    path = zloop_dirs / "ch" / "codex"
    path.mkdir(parents=True)
    return path


def query(channel, name="질의_codex_1.md", body="q"):
    path = channel / name
    path.write_text(body)
    return path.resolve()


def watcher(channel, runner, clock=time.time):
    return cw.Watcher(channel, cw.StateStore(channel / ".codex-query-watcher"), runner=runner, clock=clock)


def answer(channel):
    def run(q):
        out = channel / f"회신_codex_{q.path.stem[len('질의_codex_'):]}.md"
        out.write_text("푸시 차단 없음")
        return cw.RunResult(True, response_path=out)
    return run


def test_one_reply_per_query_after_it_is_stable(channel):
    query(channel)
    w = watcher(channel, answer(channel))
    assert w.observe() == []
    assert [o.event for o in w.process_pending(w.observe())] == ["succeeded"]
    assert w.process_pending(w.observe()) == []


def test_failure_retries_twice_then_gives_up(channel):
    query(channel)
    now = [0.0]
    w = watcher(channel, lambda q: cw.RunResult(False, error="x"), clock=lambda: now[0])
    w.observe()
    events = []
    for _ in range(5):
        events += [o.event for o in w.process_pending(w.observe())]
        now[0] += 200
    assert events == ["failed", "failed", "exhausted"]


def test_reply_outside_the_channel_is_refused(channel, tmp_path):
    q = cw.PendingQuery(query(channel), "d")
    stray = tmp_path / "회신_codex_1.md"
    stray.write_text("x")
    payload = {"status": "succeeded", "query_path": str(q.path), "query_sha256": "d", "response_path": str(stray)}
    with pytest.raises(ValueError, match="channel"):
        cw.validate_result(payload, q, channel)


def test_queue_shows_only_queries_without_reply(channel):
    for name in ["질의_codex_1.md", "질의_codex_1_b.md", "질의_codex_2.md", "회신_codex_1_abc123.md"]:
        query(channel, name)
    assert [p.name for p in queue.pending(channel)] == ["질의_codex_1_b.md", "질의_codex_2.md"]


def test_wait_and_running_read_watcher_events(channel, capsys):
    q = query(channel)
    w = watcher(channel, answer(channel))
    w.emit_event(cw.ProcessOutcome("started", cw.PendingQuery(q, hashlib.sha256(b"q").hexdigest()), attempt=1))
    assert [e["query_path"] for e in queue.running(channel)] == [str(q)]
    assert wait.wait(q, timeout=0, poll=0)[0] == 3
    w.observe()
    w.process_pending(w.observe())
    code, text = wait.wait(q, timeout=1, poll=0)
    assert code == 0 and "회신_codex_1.md" in text and queue.running(channel) == []
    assert cli.main(["review", "queue"]) is None
    assert "대기 질의 없음" in capsys.readouterr().out


def test_clean_keeps_current_and_one_before_and_recent_runs(channel, tmp_path):
    releases = tmp_path / ".codex/packages/standalone/releases"
    for v in ["0.1.0-a", "0.2.0-a", "0.3.0-a", "0.4.0-a"]:
        (releases / v).mkdir(parents=True)
    (releases.parent / "current").symlink_to(releases / "0.3.0-a")
    runs = channel / ".codex-query-watcher/runs"
    for name, age in [("old", 30), ("new", 1)]:
        (runs / name).mkdir(parents=True)
        os.utime(runs / name, (time.time() - age * 86400,) * 2)
    assert sorted(p.name for _, p in clean.plan(tmp_path, runs)) == ["0.1.0-a", "old"]
    clean.run(tmp_path, runs, apply=False)
    assert (runs / "old").exists()
    clean.run(tmp_path, runs, apply=True)
    assert not (runs / "old").exists() and (releases / "0.2.0-a").exists()


EVIDENCE = "잠금: t cmd#1\nA/B: x cmd#2\n변이: y cmd#3\n"


@pytest.mark.parametrize("body,ok", [("검토 부탁", False), ("스위트 없음: 문서만", True), (EVIDENCE, True)])
def test_query_without_landing_evidence_is_denied(channel, body, ok):
    assert (git_guard.suite_missing(body) is None) == ok


def test_query_may_cite_a_finished_suite_report(channel, zloop_dirs):
    from zloop.suite import ledger
    report = ledger.root() / "results" / "r.md"
    report.parent.mkdir(parents=True)
    head = "# 스위트 abcdef123 (tree 1 · env 2)\n\n- 파일 1 · pass 1 · 남음 {}\n- 재현: `zloop suite --touched a --baseline a`\n"
    report.write_text(head.format(0))
    assert git_guard.suite_missing(f"판 abcdef123 결과 {report}") is None
    assert "없음" in git_guard.suite_missing(f"판 999999999 결과 {report}") or git_guard.suite_missing(f"판 9 {report}")
    report.write_text(head.format(2))
    assert "남음 2" in git_guard.suite_missing(f"판 abcdef123 {report}")
