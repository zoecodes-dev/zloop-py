import os
import plistlib
import sys

import pytest

from zloop.pc import macos

VM_STAT = (
    "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
    "Pages free: 10.\nPages inactive: 20.\nPages purgeable: 2.\n"
    '"Translation faults": 5.\nPages occupied by compressor: 4.\n'
)


def fake_out(*cmd):
    return {"vm_stat": VM_STAT, "hw.memsize": "1048576\n", "vm.swapusage": "used = 2.00M\n",
            "kern.memorystatus_vm_pressure_level": "2\n"}[cmd[-1]]


def test_memory_reads_vm_stat_swap_and_pressure():
    assert macos.memory(fake_out) == {
        "total": 1048576, "available": 32 * 16384, "swap_used": 2 * 1024 ** 2,
        "pressure": "주의", "pressed": True}


def test_group_pids_picks_one_process_group():
    assert macos.group_pids(" 7 100\n 8 999\n 7  50\n", 7) == [100, 50]


@pytest.mark.skipif(sys.platform != "darwin", reason="libproc 은 macOS 만")
def test_footprint_of_self_is_nonzero():
    assert macos.footprint(os.getpid()) > 1024 ** 2


def test_tab_command_passes_line_as_argument_not_script_text():
    line = 'cd \'/a b\' && claude -n "x"; echo'
    for terminal, app in (("", "Terminal"), ("iterm", "iTerm")):
        argv = macos.tab_command("worker1", line, {"terminal": terminal})
        assert argv[0] == "osascript" and argv[-2:] == [line, "worker1"]
        assert f'application "{app}"' in argv[2] and line not in argv[2]


def test_install_daily_writes_plist_and_reloads_it(tmp_path):
    calls = []
    path = macos.install_daily("zloop-daily", ["/x/zloop", "daily"], directory=tmp_path,
                               run=lambda cmd, **kw: calls.append((cmd[1], kw.get("check", False))))
    job = plistlib.loads(path.read_bytes())
    assert job == {"Label": "zloop-daily", "ProgramArguments": ["/x/zloop", "daily"],
                   "StartCalendarInterval": {"Hour": 7, "Minute": 30}}
    assert calls == [("bootout", False), ("bootstrap", True)]


def test_keep_awake_wraps_with_caffeinate():
    assert macos.keep_awake(["pytest", "-q"]) == ["caffeinate", "-i", "pytest", "-q"]
