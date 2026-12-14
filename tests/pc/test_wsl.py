import pytest

from zloop.pc import wsl

GIB = 1024 ** 3


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def proc(tmp_path):
    root = tmp_path / "proc"
    put(root / "meminfo", "MemTotal: 2048 kB\nMemAvailable: 1024 kB\nSwapTotal: 100 kB\nSwapFree: 60 kB\n")
    put(root / "pressure/memory", "some avg10=12.50 avg60=1.00 avg300=0.00 total=1\nfull avg10=0.00 total=0\n")
    put(root / "sys/fs/inotify/max_user_watches", "10\n")
    for pid, comm, fds in (("101", "code", [("anon_inode:inotify", 5), ("anon_inode:inotify", 1), ("/tmp/x", 9)]),
                           ("202", "node", [("anon_inode:inotify", 2)]),
                           ("303", "bash", [("/dev/null", 0)])):
        put(root / pid / "comm", comm + "\n")
        (root / pid / "fd").mkdir()
        for fd, (target, wd) in enumerate(fds):
            (root / pid / "fd" / str(fd)).symlink_to(target)
            put(root / pid / "fdinfo" / str(fd), "pos: 0\n" + "inotify wd:1 ino:1\n" * wd)
    return root


def test_memory_reads_proc(proc):
    assert wsl.memory(proc) == {"total": 2048 * 1024, "available": 1024 * 1024, "swap_used": 40 * 1024,
                                "pressure": "PSI some 12.50%", "pressed": True}


def test_watches_counts_inotify_lines_busiest_first(proc):
    assert wsl.watches(proc) == (8, [("code(101)", 6), ("node(202)", 2)])


def test_extra_rows_warns_past_half_of_watch_limit(proc, tmp_path):
    tmp_row, watch_row = wsl.extra_rows(proc, tmp_path)
    assert tmp_row[0] == "/tmp 여유"
    assert watch_row[1] == "8 / 10" and "code(101) 6" in watch_row[2]


def test_unreadable_proc_does_not_raise(tmp_path):
    assert wsl.memory(tmp_path)["available"] == 0
    assert wsl.extra_rows(tmp_path / "none", tmp_path)[1][1] == "못 읽음"


def test_tab_command_escapes_semicolon_for_windows_terminal():
    places = {"wt_exe": "/mnt/c/wt.exe"}
    assert wsl.tab_command("w1", "a; b", places, distro="Ubuntu") == [
        "/mnt/c/wt.exe", "-w", "0", "new-tab", "--title", "w1",
        "wsl.exe", "-d", "Ubuntu", "--", "bash", "-lic", r"a\; b"]


def test_tab_command_needs_wt_exe():
    with pytest.raises(ValueError, match="wt_exe"):
        wsl.tab_command("w1", "a", {})
