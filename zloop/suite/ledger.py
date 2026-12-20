"""(트리, 환경 지문, 파일) 마다 결과 하나. 예산을 넘기면 같은 명령이 여기서 이어 감."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from ..core import config, paths, worklog


def root():
    chosen = config.places().get("suite_root")
    return Path(chosen).expanduser() if chosen else paths.state("suite")


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def fingerprint(settings, env):
    """결과를 바꿀 수 있는 것: 명령·환경·도구 판."""
    tool = shutil.which(settings["run"][0]) or settings["run"][0]
    try:
        version = subprocess.run([tool, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        version = "none"
    parts = {"run": settings["run"], "env": env, "version": version, "copy": settings["copy"],
             "fail_pattern": settings["fail_pattern"]}
    return _hash(parts)[:16]


def _file(tree, fp, name):
    return root() / "ledger" / tree / fp / f"{hashlib.sha1(name.encode()).hexdigest()}.json"


def get(tree, fp, name):
    try:
        found = json.loads(_file(tree, fp, name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if found.get("file") == name else None


def put(tree, fp, record):
    path = _file(tree, fp, record["file"])
    path.parent.mkdir(parents=True, exist_ok=True)
    worklog.write_atomic(path, json.dumps(record, ensure_ascii=False))
