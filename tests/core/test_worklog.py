import json
import subprocess
import sys
from datetime import datetime, timezone

import pytest

from zloop.core import paths, worklog


def test_kst_time_and_date():
    utc = lambda h, d=29: datetime(2026, 9, d, h, 30, tzinfo=timezone.utc)
    assert worklog.kst_now(utc(0)) == "2026-09-29T09:30:00.000+09:00"
    assert worklog.kst_date(utc(15, 28)) == "2026-09-29"


@pytest.mark.parametrize("cmd,secret", [
    ("APP_ADMIN_PASSWORD=hunter2 node x", "hunter2"), ("GH_TOKEN=abc1 gh api", "abc1"),
    ('curl -H "Authorization: Bearer xyz9" u', "xyz9"), ('curl -H "Authorization: Basic dXNlcjpwdw==" u', "dXNlcjpwdw"),
    ('curl -H "X-Api-Key: kkk7" u', "kkk7"), ("curl --data token=qqq5 u", "qqq5"),
    ("git clone https://user:ghp_s3cr3t@github.com/a/b", "ghp_s3cr3t"), ("curl -u admin:pw123 u", "pw123"),
    ("mysql --password pw456 -e 1", "pw456"), ("""echo '{"password": "pj789"}'""", "pj789"),
    ("PGPASSWORD=pg1 psql", "pg1"), ('curl -H "Authorization: token ghp_aaa111" u', "aaa111"),
    ("git push https://ghp_TOK222@github.com/a/b", "TOK222"), ("curl -uadmin:pw333 u", "pw333"),
    ("curl --user a:pw444 u", "pw444"), ("mysql -pS3cr3t5 db", "S3cr3t5"), ("sshpass -p pw666 ssh h", "pw666"),
    ("tool --api-key sk-abc777", "abc777"), ("gh auth login --with-token <<< ghp_bbb888", "bbb888"),
    ("""echo '{"access_token":"at999"}'""", "at999"), ("git config user.password pwAAA", "pwAAA"),
    ("APP_ADMIN_PW=pwBBB node s", "pwBBB"),
])
def test_mask_hides_secrets(cmd, secret):
    assert secret not in worklog.mask(cmd)


@pytest.mark.parametrize("keep", ["APP_SIBLING_PASS_POLARITY=on", "mkdir -p out", "node -p 1", "MAX_REQS_PER_CHUNK=8"])
def test_mask_keeps_ordinary_text(keep):
    assert keep in worklog.mask(f"{keep} x")


def test_mask_cuts_long_commands_and_accepts_none():
    out = worklog.mask("x" * 900)
    assert len(out) < 560 and "+400" in out
    assert worklog.mask(None) == ""


def test_append_and_read_by_session():
    worklog.append({"no": 1, "sid": "A", "kind": "cmd", "cmd": "한글"})
    worklog.append({"no": 2, "sid": "B", "kind": "cmd"})
    assert [r["no"] for r in worklog.read_session("A")] == [1]
    assert worklog.read_session("none") == []
    day = (paths.state("days") / f"{worklog.kst_date()}.jsonl").read_text(encoding="utf-8")
    # Node 판과 같은 모양: 빈칸 없는 JSON, 한글 그대로
    assert '{"no":1,"sid":"A","kind":"cmd","cmd":"한글"}\n' in day


def test_session_id_cannot_leave_the_state_folder():
    worklog.append({"no": 1, "sid": "../../escape"})
    assert not list(paths.state().parent.glob("escape*"))


def test_log_error_leaves_one_line():
    worklog.log_error("post_tool", ValueError("boom"))
    rec = json.loads(paths.state("errors.jsonl").read_text(encoding="utf-8"))
    assert rec["hook"] == "post_tool" and "boom" in rec["err"]


def test_twenty_processes_get_distinct_numbers():
    code = "from zloop.core import worklog; print(worklog.next_no())"
    ps = [subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True) for _ in range(20)]
    assert sorted(int(p.communicate()[0]) for p in ps) == list(range(1, 21))


def test_broken_counter_is_not_reset():
    worklog.next_no()
    paths.state("seq").write_text("", encoding="utf-8")
    with pytest.raises(ValueError):
        worklog.next_no()
    assert paths.state("seq").read_text(encoding="utf-8") == ""
