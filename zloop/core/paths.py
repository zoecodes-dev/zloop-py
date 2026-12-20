"""설정과 상태 자리. 시험은 환경 변수로 바꾸므로 부를 때마다 읽음."""
import os
from pathlib import Path


def base():
    return Path.home() / ".zloop"


def claude_home():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def places_file():
    return Path(os.environ.get("ZLOOP_PLACES") or base() / "places.toml")


def roles_file():
    return Path(os.environ.get("ZLOOP_ROLES") or base() / "roles.toml")


def state(*parts):
    return Path(os.environ.get("ZLOOP_HOME") or base() / "state").joinpath(*parts)
