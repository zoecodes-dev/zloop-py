import os
import re
import subprocess
import sys
import time

import pytest

from zloop.channel import archive, send, win
from zloop.core import paths


@pytest.fixture
def root(tmp_path):
    channels = tmp_path / "ch"
    paths.places_file().write_text(f'channels = "{channels}"\n', encoding="utf-8")
    return channels


def number(path):
    return send.num_of(path.name)


def test_number_follows_existing_files_including_archived(root):
    (root / "세션/지난/202610").mkdir(parents=True)
    (root / "세션/지난/202610/a→b_20261020_500_옮김.md").write_text("")
    f = send.create("design", "lead", "요지 하나")
    assert f.parent == root / "세션" and re.fullmatch(r"design→lead_\d{8}_501_요지_하나\.md", f.name)


def test_reserved_number_is_not_reused_and_no_empty_file(root):
    first, second = send.create("a", "b", "x"), send.create("a", "b", "y")
    assert (number(first), number(second)) == (1, 2)
    assert not first.exists()


def test_long_topic_is_cut_to_200_bytes(root):
    f = send.create("lead", "design", "아주 긴 요지 " * 40)
    assert len(f.name.encode()) <= 200 and f.name.endswith(".md") and not f.stem.endswith("_")
    f.write_text("x")


@pytest.mark.parametrize("sender,to,topic", [("../x", "lead", "t"), ("a", "b c", "t"), ("a", "b", "")])
def test_bad_names_are_rejected(root, sender, to, topic):
    with pytest.raises(ValueError):
        send.create(sender, to, topic)


def test_without_channel_folder_nothing_is_written():
    with pytest.raises(ValueError, match="channels"):
        send.create("a", "b", "t")


def test_twenty_processes_get_different_numbers(root):
    procs = [subprocess.Popen([sys.executable, "-m", "zloop.cli", "channel", "new", "A", "B", f"t{i}"],
                              stdout=subprocess.PIPE, text=True) for i in range(20)]
    outputs = [p.communicate(timeout=60)[0].strip() for p in procs]
    assert [p.returncode for p in procs] == [0] * 20
    assert len({send.num_of(os.path.basename(o)) for o in outputs}) == 20


def test_windows_question_is_numbered_in_win_folder(root):
    first = win.question("lead", "확인")
    first.write_text("q")
    second = win.question("lead", "또")
    assert first.parent == root / "win"
    assert re.fullmatch(r"질의_win세션_\d{8}_1_lead_확인\.md", first.name) and "_2_lead_" in second.name


def test_archive_moves_only_old_files_and_never_overwrites(root):
    session = root / "세션"
    session.mkdir(parents=True)
    old, new, clash = "a→b_20260901_1_옛.md", "a→b_20261201_2_새.md", "a→b_20260901_3_겹침.md"
    for name in (old, new, clash):
        (session / name).write_text(name)
    past = time.time() - 15 * 86400
    os.utime(session / old, (past, past))
    os.utime(session / clash, (past, past))
    (session / "지난/202609").mkdir(parents=True)
    (session / "지난/202609" / clash).write_text("먼저 있던 것")
    assert archive.archive(dry=True) == ([old], [clash]) and (session / old).exists()
    assert archive.archive() == ([old], [clash])
    assert (session / "지난/202609" / old).read_text() == old
    assert (session / new).exists() and (session / clash).read_text() == clash
    assert old in (session / "지난/옮긴_목록.md").read_text()
