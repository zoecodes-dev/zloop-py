"""--config → <저장소>/.zloop-suite.toml → ~/.zloop/suite.toml."""
import os
import tomllib
from pathlib import Path

from ..core import paths

DEFAULTS = {"tests": [], "run": [], "never": [], "solo": [], "nocache": [], "env": {}, "link": ["node_modules", ".venv"],
            "copy": [], "imports": [], "jobs": 2, "budget": 540, "timeout": 900,
            "fail_pattern": r"(?m)^\s*(?:✖|FAILED|not ok \d+ -?)\s+(?!\s|failing tests:)(.+?)(?:\s*\([\d.]+m?s\))?\s*$"}


def load(repo, path=None):
    places = [Path(path)] if path else [Path(repo) / ".zloop-suite.toml", paths.places_file().parent / "suite.toml"]
    for place in places:
        if place.is_file():
            made = {**DEFAULTS, **tomllib.loads(place.read_text(encoding="utf-8"))}
            if not made["tests"] or "{file}" not in " ".join(made["run"]):
                raise ValueError(f"suite 설정에 tests 와 run(「{{file}}」 포함)이 필요: {place}")
            return made
    raise ValueError(f"suite 설정이 없음 — {' 또는 '.join(map(str, places))} (보기: zloop/templates/suite.*.toml)")


def base_env(config):
    """셸의 환경이 결과를 바꾸지 않게 몇 개만 물려줌. 값 "" 는 빈 글자 그대로."""
    keep = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TZ", "SYSTEMROOT") if k in os.environ}
    return {**keep, **{k: str(v) for k, v in config["env"].items()}}
