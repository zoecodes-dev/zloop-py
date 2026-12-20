import os
import time
from types import SimpleNamespace

from zloop.core import paths
from zloop.pc import mem_guard, wsl

GIB = 1024 ** 3
PS = """
  10     1  500000       50:00 node /k/serve.js
  11     1  400000       10:00 python3 train.py --fast
  12     1  300000       00:50 /v/bin/python3 /v/bin/zloop pc heavy -- node x
  13    12 2600000       00:20 node child.js
  14     1 2000000  1-02:00:00 claude --resume abc
  15     1 3000000    02:30:00 /home/me/.vscode-server/bin/a/node --dns x
"""


def procs(extra=""):
    return mem_guard.parse_ps(PS + extra, lambda pid, rss: rss)


def test_parse_ps_reads_elapsed_time_forms():
    assert [p["etime"] for p in procs()] == [3000, 600, 50, 20, 93600, 9000]
    assert procs()[0]["bytes"] == 500000 * 1024


def test_loose_big_runtime_is_stopped_first():
    victim = mem_guard.pick_victim(procs("  20 14 3900000 00:40 python3 -I -\n"), ["train\\.py"])
    assert (victim["kind"], victim["pid"]) == ("loose", 20)


def test_then_heavy_then_configured_patterns():
    assert mem_guard.pick_victim(procs(), ["train\\.py"])["pid"] == 12
    without = [p for p in procs() if p["pid"] not in (12, 13)]
    assert mem_guard.pick_victim(without, ["train\\.py"])["kind"] == "victim"
    assert mem_guard.pick_victim(without, []) is None


def fake(available, after_clean=None):
    state = {"available": available}
    seen = SimpleNamespace(stops=[], logs=[], cleans=[])

    def clean():
        seen.cleans.append(1)
        if after_clean is None:
            return None
        state["available"] = after_clean
        return "비움"

    seen.io = SimpleNamespace(available=lambda: state["available"], processes=procs, clean_tmp=clean,
                              stop=lambda v: seen.stops.append(v) or "SIGTERM", log=seen.logs.append)
    return seen


def test_tick_above_low_does_nothing():
    seen = fake(6 * GIB)
    assert mem_guard.tick(4 * GIB, 2 * GIB, [], seen.io) == mem_guard.SLOW
    assert (seen.cleans, seen.logs, seen.stops) == ([], [], [])


def test_tick_below_low_logs_biggest_first():
    seen = fake(3 * GIB)
    assert mem_guard.tick(4 * GIB, 2 * GIB, [], seen.io) == mem_guard.FAST
    assert seen.logs[0]["top"][0]["pid"] == 15 and seen.stops == []


def test_tick_below_floor_stops_one_unless_cleaning_tmp_recovers():
    seen = fake(1 * GIB)
    mem_guard.tick(4 * GIB, 2 * GIB, [], seen.io)
    assert [v["pid"] for v in seen.stops] == [12] and seen.logs[0]["result"] == "SIGTERM"
    recovered = fake(1 * GIB, after_clean=3 * GIB)
    mem_guard.tick(4 * GIB, 2 * GIB, [], recovered.io)
    assert recovered.stops == [] and recovered.logs[0]["tmp"] == "비움"


def test_tick_does_nothing_when_memory_cannot_be_read():
    seen = fake(0)
    mem_guard.tick(4 * GIB, 2 * GIB, [], seen.io)
    assert (seen.logs, seen.stops) == ([], [])


def test_clean_tmp_removes_only_old_unused_mkdtemp_folders(tmp_path):
    root, proc = tmp_path / "tmp", tmp_path / "proc"
    names = ["job-ab12CD", "busy-ab12CD", "fresh-ab12CD", "handmade", "claude-ab12CD"]
    for name in names:
        (root / name / "sub").mkdir(parents=True)
    old = time.time() - 3600
    for name in names:
        for path in (root / name / "sub", root / name):
            os.utime(path, (old, old))
    (root / "fresh-ab12CD" / "sub" / "new").write_text("x")
    outside = tmp_path / "outside"
    outside.mkdir()
    os.utime(outside, (old, old))
    (root / "link-ab12CD").symlink_to(outside)
    (proc / "7" / "fd").mkdir(parents=True)
    (proc / "7" / "cwd").symlink_to(root / "busy-ab12CD" / "sub")
    (proc / "7" / "cmdline").write_bytes(b"sleep\x001\x00")
    assert wsl.clean_tmp(root, proc) == "임시 폴더 1개 지움"
    assert sorted(p.name for p in root.iterdir()) == sorted(
        ["busy-ab12CD", "fresh-ab12CD", "handmade", "claude-ab12CD", "link-ab12CD"])
    assert outside.exists()


def test_clean_tmp_deletes_nothing_without_a_process_list(tmp_path):
    (tmp_path / "tmp" / "job-ab12CD").mkdir(parents=True)
    os.utime(tmp_path / "tmp" / "job-ab12CD", (0, 0))
    assert wsl.clean_tmp(tmp_path / "tmp", tmp_path / "noproc") is None
    assert (tmp_path / "tmp" / "job-ab12CD").exists()


def test_protected_processes_are_never_stopped():
    big = "  20 14 4700000 00:40 python3 -m mlx_lm server\n"
    assert mem_guard.pick_victim(procs(big), [], ["mlx_lm"])["pid"] == 12
    assert mem_guard.pick_victim(procs(), ["train\\.py"], ["zloop pc heavy", "train\\.py"]) is None


def test_stop_is_reported_to_lead_through_the_channel(tmp_path, capsys):
    paths.places_file().write_text(f'channels = "{tmp_path / "ch"}"\n', encoding="utf-8")
    record = {"avail_mb": 900, "stopped": {"kind": "heavy", "pid": 7, "cmd": "node x"}, "result": "SIGTERM"}
    mem_guard._Io(None).log(record)
    [note] = (tmp_path / "ch" / "세션").iterdir()
    assert note.name.startswith("mem-guard→lead_") and "node x" in note.read_text(encoding="utf-8")


def test_stop_without_channel_folder_still_logs(capsys):
    mem_guard._Io(None).log({"avail_mb": 900, "stopped": {"kind": "heavy", "pid": 7, "cmd": "node x"}})
    assert paths.state("mem_guard.jsonl").exists() and "node x" in capsys.readouterr().err
