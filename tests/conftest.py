import pytest


@pytest.fixture(autouse=True)
def zloop_dirs(tmp_path, monkeypatch):
    """모든 시험은 진짜 ~/.zloop 를 안 건드림."""
    monkeypatch.setenv("ZLOOP_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("ZLOOP_PLACES", str(tmp_path / "places.toml"))
    monkeypatch.setenv("ZLOOP_ROLES", str(tmp_path / "roles.toml"))
    return tmp_path
