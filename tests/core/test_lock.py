import subprocess
import sys
import time

import pytest

from zloop.core import lock

HOLD = "import sys,time; from pathlib import Path; from zloop.core import lock\nwith lock.locked(Path(sys.argv[1])):\n print('held', flush=True); time.sleep(30)"


def holder(path):
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(path)], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


def test_held_lock_times_out_and_dead_holder_releases(tmp_path):
    path = tmp_path / "a.flock"
    p = holder(path)
    try:
        with pytest.raises(TimeoutError):
            with lock.locked(path, timeout=0.2):
                pass
    finally:
        p.kill()
        p.wait()
    # 죽은 주인의 잠금 파일은 남아도 막지 않음
    start = time.monotonic()
    with lock.locked(path, timeout=1):
        assert path.exists()
    assert time.monotonic() - start < 0.5
