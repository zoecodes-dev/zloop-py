"""하루 점검 타이머 파일. --install 을 줄 때만 씀."""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from ..core import paths

TEMPLATES = Path(__file__).parent.parent / "templates"


def files(platform, zloop, home):
    """{쓸 경로: 내용}."""
    values = {"zloop": zloop, "path": os.environ.get("PATH", ""), "log": str(paths.state("daily.log"))}
    if platform == "darwin":
        names, folder, kind = ["zloop-daily.plist"], Path(home, "Library/LaunchAgents"), "launchd"
        values = {k: escape(v) for k, v in values.items()}
    else:
        names, folder, kind = ["zloop-daily.service", "zloop-daily.timer"], Path(home, ".config/systemd/user"), "systemd"
    return {folder / n: (TEMPLATES / kind / n).read_text(encoding="utf-8").format(**values) for n in names}


def run(install=False):
    zloop = shutil.which("zloop") or str(Path(sys.argv[0]).resolve())
    made = files(sys.platform, zloop, Path.home())
    for path, text in made.items():
        if not install:
            print(f"--- {path}\n{text}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"씀: {path}")
    if not install:
        print("설치하려면 --install")
        return
    paths.state("daily.log").parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        plist = str(next(iter(made)))
        subprocess.run(["launchctl", "unload", plist], capture_output=True)
        subprocess.run(["launchctl", "load", plist], check=True)
    else:
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", "zloop-daily.timer"], check=True)
