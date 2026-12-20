"""프로세스의 작업 자리 — 도는 작업이 있는 트리·폴더는 안 건드림."""
import os
import subprocess
from pathlib import Path

SHELLS = {"sh", "bash", "zsh", "dash", "claude"}


def cwds():
    """[(pid, cwd)] — 셸·Claude 본체·자기 자신은 뺌. 못 재면 ValueError."""
    if Path("/proc/self/cwd").exists():
        out = []
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                if Path(f"/proc/{pid}/comm").read_text().strip() not in SHELLS:
                    out.append((int(pid), os.readlink(f"/proc/{pid}/cwd")))
            except OSError:
                pass
    else:
        try:
            text = subprocess.run(["lsof", "-w", "-d", "cwd", "-Fpcn"], capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.SubprocessError) as e:
            raise ValueError(f"도는 프로세스를 못 잼: {e}")
        out, pid, name = [], 0, ""
        for line in text.split("\n"):
            if line.startswith("p"):
                pid = int(line[1:])
            elif line.startswith("c"):
                name = line[1:]
            elif line.startswith("n") and name.lstrip("-") not in SHELLS:
                out.append((pid, line[1:]))
    return [(pid, cwd) for pid, cwd in out if pid != os.getpid()]


def inside(path, busy):
    path = str(Path(path).resolve())
    return next((pid for pid, cwd in busy if cwd == path or cwd.startswith(path + os.sep)), None)
