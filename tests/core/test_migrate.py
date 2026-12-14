import json
import tomllib

import pytest

from zloop import cli
from zloop.core import config

PLACES = {
    "repo": "/home/u/work/repo", "heavy_slots": 1, "ratio": 1.5, "on": False, "empty": [], "none_yet": "",
    "report_dirs": {"owner": "C:\\docs\\(a) 확인용", "quote": 'say "hi"\n\ttab\x7f'},
    "path_map": {"/home/x/scratch": "${SCRATCH}"},
    "sync_pairs": [{"src": ["a", "b"], "dst": "c", "nested": {"k": 1}}],
    "areas": {"others": []}, "smoke_default": {},
}
ROLES = {"retired": [{"name": "old", "patterns": ["x"]}], "roles": {"조사": {"names": ["조사"], "wait_batch": {"from": ["*"]}}},
         "watch": {"_all": ["cmd <x>"]}}


def old_dir(tmp_path, places=PLACES, roles=ROLES):
    d = tmp_path / "old"
    d.mkdir()
    (d / "places.json").write_text(json.dumps(places), encoding="utf-8")
    (d / "roles.json").write_text(json.dumps(roles), encoding="utf-8")
    return d


def test_migrate_keeps_every_value(tmp_path):
    cli.main(["migrate", "--from", str(old_dir(tmp_path))])
    assert config.places() == PLACES
    assert config.roles() == ROLES["roles"]
    assert tomllib.loads((tmp_path / "roles.toml").read_text(encoding="utf-8")) == ROLES


def test_nulls_are_dropped_and_reported(tmp_path, capsys):
    cli.main(["migrate", "--from", str(old_dir(tmp_path, places={"a": None, "b": {"c": None, "d": 1}}))])
    assert config.places() == {"b": {"d": 1}}
    assert "b.c" in capsys.readouterr().err


def test_existing_toml_is_not_overwritten(tmp_path):
    src = old_dir(tmp_path)
    (tmp_path / "roles.toml").write_text("mine = 1\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        cli.main(["migrate", "--from", str(src)])
    assert (tmp_path / "roles.toml").read_text(encoding="utf-8") == "mine = 1\n"
    assert not (tmp_path / "places.toml").exists()
    cli.main(["migrate", "--from", str(src), "--force"])
    assert config.places() == PLACES


@pytest.mark.parametrize("broken", ["places.json", "roles.json"])
def test_bad_source_writes_nothing(tmp_path, broken):
    src = old_dir(tmp_path)
    (src / broken).write_text("{", encoding="utf-8")
    with pytest.raises(SystemExit):
        cli.main(["migrate", "--from", str(src)])
    assert not (tmp_path / "places.toml").exists() and not (tmp_path / "roles.toml").exists()
