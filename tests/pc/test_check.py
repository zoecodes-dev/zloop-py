from types import SimpleNamespace

from zloop import cli
from zloop.pc import check

GIB = 1024 ** 3
HOST = SimpleNamespace(
    memory=lambda: {"total": 16 * GIB, "available": 3 * GIB, "swap_used": 4 * GIB,
                    "pressure": "주의", "pressed": True},
    extra_rows=lambda: [("추가", "1", "")],
    DISK_FLOOR_GB=1e9, DOCS_DEFAULT="~/Documents/zloop", SKIP_DIRS=("Library",))


def test_count_dirs_includes_root_and_skips_named_and_links(tmp_path):
    for name in ("work/a", "Library/x", ".cache"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "work")
    assert check.count_dirs(tmp_path, ("Library",)) == 4


def test_rows_cover_the_stage_end_condition(tmp_path):
    rows = {name: (value, warn) for name, value, warn in check.rows(HOST, {}, tmp_path)}
    assert list(rows) == ["남은 메모리", "메모리 압박", "스왑 사용", "디스크 여유", "추가", "홈 폴더 수", "문서 폴더"]
    assert rows["남은 메모리"][0] == "3.0 / 16.0 GiB"
    assert rows["메모리 압박"] == ("주의", "압박")
    assert rows["디스크 여유"][1]
    assert rows["문서 폴더"][1] == "없음"


def test_rows_use_places_vault_and_disk_floor(tmp_path):
    rows = {r[0]: r for r in check.rows(HOST, {"vault": str(tmp_path), "disk_floor_gb": 0}, tmp_path)}
    assert rows["문서 폴더"] == ("문서 폴더", str(tmp_path), "")
    assert rows["디스크 여유"][2] == ""


def test_cli_pc_check_prints_table(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    cli.main(["pc", "check"])
    out = capsys.readouterr().out
    assert out.startswith("| 항목 | 값 | 경보 |") and "| 홈 폴더 수 | 1 |" in out
