import json
import subprocess
from datetime import datetime, timedelta

import pytest

from zloop.core import paths, worklog
from zloop.orders import daily, orders


@pytest.fixture(autouse=True)
def table():
    paths.roles_file().write_text("[roles.design]\n[roles.lead]\n", encoding="utf-8")


def add(**kwargs):
    return orders.add(**{"text": "고쳐", "end": "시험 0 실패", "who": "design", "first": "시험부터", **kwargs})


def get(order_id):
    return orders.find(order_id)


@pytest.mark.parametrize("kwargs,match", [
    ({"end": ""}, "끝 조건"), ({"who": "아무개"}, "who"), ({"first": ""}, "first"),
    ({"by": "오너", "who": None, "first": None}, "quote"),
    ({"recheck": "내일"}, "recheck"), ({"after": "O999"}, "after"),
])
def test_add_rejects_incomplete_orders(kwargs, match):
    with pytest.raises(ValueError, match=match):
        add(**kwargs)
    assert orders.state() == []


def test_done_reruns_the_check_command(tmp_path):
    flag = tmp_path / "flag"
    order_id = add(check=f"test -f {flag}")
    with pytest.raises(ValueError, match="검사 실패"):
        orders.done(order_id, "cmd#1")
    assert get(order_id)["open"]
    flag.write_text("")
    orders.done(order_id, "cmd#1")
    assert get(order_id)["status"] == "done"
    with pytest.raises(ValueError, match="열린 지시"):
        orders.done(order_id, "cmd#1")


def test_hold_drop_reopen_end_and_who():
    order_id = add()
    orders.hold(order_id, "답 대기", "답 오면", recheck="2099-01-01 09:00")
    assert get(order_id)["status"] == "held" and get(order_id)["open"]
    orders.unhold(order_id, "답 옴")
    orders.add_end(order_id, "문서도", "합침")
    orders.assign(order_id, "lead", "먼저 읽기")
    orders.drop(order_id, "겹침")
    assert get(order_id)["status"] == "dropped" and "문서도" in get(order_id)["end"]
    with pytest.raises(ValueError, match="오너"):
        orders.reopen(order_id, "다시", "lead")
    orders.reopen(order_id, "다시", "오너")
    assert get(order_id)["open"] and get(order_id)["who"] == "lead"


def test_due_by_time_and_by_earlier_order():
    first = add()
    past = (datetime.now(worklog.KST) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    timed, chained = add(recheck=past), add(after=first)
    assert [d["id"] for d in orders.due()] == [timed]
    orders.done(first, "cmd#2")
    assert [d["id"] for d in orders.due()] == [timed, chained]
    orders.when(timed, clear=True, by="오너", quote="미뤄")
    assert [d["id"] for d in orders.due()] == [chained]


def test_old_node_ledger_is_read_and_unknown_events_ignored():
    path = paths.state("orders.jsonl")
    path.parent.mkdir(parents=True)
    events = [{"ts": "2026-11-01T10:00:00+09:00", "kind": "add", "id": "O1", "text": "옛", "end": "e", "task": 5},
              {"ts": "2026-11-01T11:00:00+09:00", "kind": "line", "id": "O1", "line": "x"},
              {"ts": "2026-11-01T12:00:00+09:00", "kind": "hold", "id": "O1", "why": "w", "resume": "r"}]
    path.write_text("\n".join(map(json.dumps, events)) + "\n{깨진 줄\n", encoding="utf-8")
    assert [(o["id"], o["status"]) for o in orders.state()] == [("O1", "held")]


def test_daily_counts_and_long_open():
    old = add()
    add()
    orders.done(old, "cmd#3")
    today = worklog.kst_date()
    counted = daily.count(today)
    assert (counted["opened"], counted["done"], counted["open"], counted["old3"]) == (2, 1, 1, 0)
    later = (datetime.now(worklog.KST) + timedelta(days=4)).strftime("%Y-%m-%d")
    assert daily.count(later)["old3"] == 1


def test_date_can_only_be_postponed_by_the_owner():
    order_id = add(recheck="2099-01-01 09:00")
    with pytest.raises(ValueError, match="why"):
        orders.when(order_id, recheck="2099-02-01 09:00")
    with pytest.raises(ValueError, match="quote"):
        orders.when(order_id, recheck="2099-02-01 09:00", by="오너")
    orders.when(order_id, recheck="2099-02-01 09:00", why="못 끝냄")
    assert get(order_id)["recheck"].startswith("2099-01-01") and get(order_id)["slip"]["why"] == "못 끝냄"
    orders.when(order_id, recheck="2099-02-01 09:00", by="오너", quote="미뤄")
    assert get(order_id)["recheck"].startswith("2099-02-01") and not get(order_id)["slip"]


def test_hold_needs_a_date_and_cannot_move_it_later():
    with pytest.raises(ValueError, match="recheck"):
        orders.hold(add(), "w", "r")
    order_id = add(recheck="2099-01-01 09:00")
    with pytest.raises(ValueError, match="못 미룸"):
        orders.hold(order_id, "w", "r", recheck="2099-02-01 09:00")
    orders.hold(order_id, "w", "r")
    assert get(order_id)["recheck"].startswith("2099-01-01")


def test_now_replaces_the_state_and_next_shows_one_task():
    add(text="남의 것", who="lead")
    add(text="먼 날", recheck="2099-01-01 09:00")
    late = add(text="지난 것", recheck="2020-01-01 09:00")
    with pytest.raises(ValueError, match="500"):
        orders.set_now(late, "가" * 501, "장부 1")
    orders.set_now(late, "첫 글", "장부 1")
    orders.set_now(late, "새 글", "장부 2")
    text = orders.next_text("design", rows=[])
    assert text.startswith(f"지금 할 일 — {late}") and "새 글" in text
    assert "2 = 지남 1 + 오늘 0 + 뒤 1 + 날짜 없음 0 + 기다림 0 + 보류 0" in text
    assert "첫 글" in orders.history(late)


def test_next_follows_the_latest_decision_about_the_order():
    rows = [{"n": 1780, "what": "[결정] 안 만들지", "why": "O1", "st": "닫힘 1216"},
            {"n": 1805, "what": "[결정] 다시(장부 1780)", "why": "", "st": "닫힘 1217"},
            {"n": 1806, "what": "[결정] 다른 일(장부 17805)", "why": "", "st": "닫힘 1217"},
            {"n": 1807, "what": "[결정] 또(장부 1805)", "why": "", "st": "열림"}]
    assert orders.decision_of({"id": "O1", "text": "", "end": ""}, rows)["n"] == 1805
    assert orders.decision_of({"id": "O9", "text": "", "end": ""}, rows) is None


def test_done_runs_the_check_where_the_cited_commit_exists(tmp_path):
    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                              capture_output=True, text=True, check=True).stdout.strip()
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "a")
    old = git("rev-parse", "HEAD")
    (tmp_path / "ok").write_text("")
    git("add", "ok")
    git("commit", "-q", "-m", "b")
    new = git("rev-parse", "HEAD")
    order_id = add(check="test -f ok")
    git("checkout", "-q", old)
    with pytest.raises(ValueError, match="없음"):
        orders.done(order_id, new, at=tmp_path)
    git("checkout", "-q", new)
    orders.done(order_id, new, at=tmp_path)
    assert get(order_id)["status"] == "done"
