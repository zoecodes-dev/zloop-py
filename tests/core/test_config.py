from zloop.core import config, paths


def test_missing_files_read_as_empty():
    assert config.places() == {}
    assert config.roles() == {}


def test_reads_places_and_roles(zloop_dirs):
    (zloop_dirs / "places.toml").write_text('heavy_slots = 1\nchannels = "/tmp/채널"\n', encoding="utf-8")
    (zloop_dirs / "roles.toml").write_text('[roles."조사"]\nnames = ["조사"]\n', encoding="utf-8")
    assert config.places() == {"heavy_slots": 1, "channels": "/tmp/채널"}
    assert config.roles() == {"조사": {"names": ["조사"]}}


def test_broken_file_reads_as_empty_but_leaves_a_trace(zloop_dirs):
    (zloop_dirs / "places.toml").write_text("= broken", encoding="utf-8")
    assert config.places() == {}
    assert "places.toml" in paths.state("errors.jsonl").read_text(encoding="utf-8")


def test_default_locations(monkeypatch):
    for k in ("ZLOOP_HOME", "ZLOOP_PLACES", "ZLOOP_ROLES"):
        monkeypatch.delenv(k)
    home = paths.base()
    assert home.name == ".zloop"
    assert paths.places_file() == home / "places.toml"
    assert paths.roles_file() == home / "roles.toml"
    assert paths.state() == home / "state"
