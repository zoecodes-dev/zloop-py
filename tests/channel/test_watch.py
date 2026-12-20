import os
import subprocess
import sys
import time

import pytest

from zloop.channel import watch
from zloop.core import paths

ROLES = '[roles.lead]\nnames=["audit"]\nwait_batch={from=["*"], hold_min=60}\n[roles.design]\n[roles.run]\n'


@pytest.fixture
def root(tmp_path):
    channels = tmp_path / "ch"
    for name in ("세션", "codex", "win"):
        (channels / name).mkdir(parents=True)
    paths.places_file().write_text(f'channels = "{channels}"\n', encoding="utf-8")
    paths.roles_file().write_text(ROLES, encoding="utf-8")
    return channels


def put(root, folder, name, mtime=None):
    path = root / folder / name
    path.write_text("")
    if mtime:
        os.utime(path, (mtime, mtime))


def once(me="design", **kwargs):
    return "\n".join(watch.once(me, **kwargs))


def test_first_watch_ignores_old_files(root):
    put(root, "세션", "lead→design_20261104_4000_옛것.md")
    put(root, "codex", "회신_design_옛것.md")
    assert once() == ""


def test_only_new_files_for_me_and_only_once(root):
    once()
    for name in ("lead→design_20261104_4001_새것.md", "lead→run_20261104_4002_남의것.md",
                 "design→lead_20261104_4003_내가보냄.md", "a→lead·design_20261104_4004_여럿.md"):
        put(root, "세션", name)
    out = once()
    assert "4001_새것" in out and "4004_여럿" in out and "4002" not in out and "4003" not in out
    assert once() == ""


def test_lower_number_written_late_is_still_reported(root):
    once()
    put(root, "세션", "lead→design_20261104_6_먼저씀.md")
    assert "먼저씀" in once()
    put(root, "세션", "run→design_20261104_5_늦게씀.md")
    assert "늦게씀" in once()


def test_after_reports_replies_that_already_arrived(root):
    put(root, "세션", "lead→design_20261104_250_회신.md")
    put(root, "세션", "lead→design_20261104_249_옛것.md")
    out = once(after=250)
    assert "250_회신" in out and "249" not in out


def test_codex_and_win_replies_naming_me(root):
    once()
    later = time.time() + 5
    for folder, name in (("codex", "회신_design_새질의.md"), ("codex", "회신_run_남의질의.md"),
                         ("win", "회신_win세션_20261104_design_답.md")):
        put(root, folder, name, later)
    out = once()
    assert "새질의" in out and "design_답" in out and "남의질의" not in out
    assert once() == ""


def test_batching_reader_wakes_on_star_reply_or_age(root):
    once("lead")
    put(root, "세션", "run→lead_20261125_1_진행.md")
    assert once("lead") == ""
    put(root, "세션", "run→lead_20261125_2_★멈춤.md")
    out = once("lead")
    assert "1_진행" in out and "2_★멈춤" in out
    put(root, "세션", "run→lead_20261125_3_묵음.md", time.time() - 3700)
    assert "3_묵음" in once("lead")
    put(root, "세션", "lead→run_20261125_4_물음.md")
    put(root, "세션", "run→lead_20261125_5_4_답.md")
    assert "5_4_답" in once("lead")


def test_alias_name_receives_role_mail(root):
    once("audit")
    put(root, "세션", "run→audit_20261125_1_★.md")
    assert "★" in once("audit")


def test_unknown_name_is_rejected(root):
    with pytest.raises(ValueError, match="run"):
        watch.once("nobody")


def test_until_wakes_once_for_one_new_file(root):
    proc = subprocess.Popen([sys.executable, "-m", "zloop.cli", "channel", "watch", "design",
                             "--until", "--every", "0.05"], stdout=subprocess.PIPE, text=True)
    state = paths.state("channel_seen", "design.json")
    deadline = time.time() + 10
    while not state.exists() and time.time() < deadline:
        time.sleep(0.02)
    put(root, "세션", "lead→design_20261104_1_끝.md")
    out = proc.communicate(timeout=10)[0]
    assert proc.returncode == 0 and out.count("\n") == 1 and "1_끝" in out
    assert once() == ""
