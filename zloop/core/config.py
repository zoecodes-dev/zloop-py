"""places.toml·roles.toml 읽기. 없거나 깨져도 훅이 막히지 않게 빈 값."""
import tomllib

from . import paths, worklog


def _read(path):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        worklog.log_error("config", f"{path}: {e}")
        return {}


def places():
    return _read(paths.places_file())


def roles():
    return _read(paths.roles_file()).get("roles", {})
