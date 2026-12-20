import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from zloop.core import paths
from zloop.ledger import decisions as d

HEAD = ("# 장부\n\n| 번호 | 날짜 | 올린 역할 | 무엇 | 왜 | 선택지 | 추천 | 상태 |\n"
        "|---|---|---|---|---|---|---|---|\n")
ARGS = ["design", "무엇 | 파이프", "왜\n두 줄", "ⓐ ⓑ 대조: 해당 없음", "ⓐ"]


@pytest.fixture
def book(tmp_path):
    path = tmp_path / "l.md"
    paths.places_file().write_text(f'ledger = "{path}"\nchannels = "{tmp_path / "ch"}"\n', encoding="utf-8")

    def make(*rows, tail="\n\n"):
        path.write_text(HEAD + "\n".join(rows) + tail, encoding="utf-8")
        return path
    return make


def row(n, status="열림", role="x", what="a", why="b", date=None):
    return f"| {n} | {date or d.today()} | {role} | {what} | {why} | c | d | {status} |"


def test_number_is_max_plus_one_and_cells_are_cleaned(book):
    path = book(row(1), row(8), row(8), row(10))
    result = d.add(*ARGS)
    last = path.read_text(encoding="utf-8").rstrip().split("\n")[-1]
    assert result["n"] == 11 and result["dups"] == [8]
    assert "| design | 무엇 \\| 파이프 | 왜 두 줄 |" in last and last.endswith("| 열림 |")


@pytest.mark.parametrize("args,match", [
    (["design", "a", "b", "c", ""], "빈 칸"),
    (["design", "[손] 런", "왜", "가: 지금 · 나: 내일", "가"], "결정"),
    (["design", "그냥", "대조 없음", "가 나", "가"], "대조"),
    (["design", "[푸시] tip 없음", "왜", "응", "응"], "브랜치="),
    (["design", "[몰라] x", "왜", "응", "응"], "표지"),
    (["design", "긴 행", "가" * 2000, "대조: 없음", "가"], "자"),
])
def test_rejected_rows_leave_file_untouched(book, args, match):
    path = book(row(1))
    before = path.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match=match):
        d.add(*args)
    assert path.read_text(encoding="utf-8") == before


def test_table_must_end_the_file(book):
    book(row(1), tail="\n\n## 뒤 절\n- 글\n")
    with pytest.raises(ValueError, match="파일 끝"):
        d.add(*ARGS)


def test_concurrent_adds_get_distinct_numbers(book):
    path = book(row(5))
    procs = [subprocess.Popen([sys.executable, "-m", "zloop.cli", "ledger", "add", "design", f"w{i}", "b",
                               "c 대조: 해당 없음", "d"], stdout=subprocess.DEVNULL) for i in range(10)]
    assert [p.wait(timeout=60) for p in procs] == [0] * 10
    assert sorted(r["n"] for r in d.rows(path.read_text(encoding="utf-8"))) == list(range(5, 16))


def test_same_target_opened_by_another_role_is_blocked(book):
    book(row(359, role="design", why="문서 20261105_부채.md"))
    args = ["lead", "남은 순서", "20261105_부채.md 대조: 해당 없음", "가 나", "가"]
    with pytest.raises(ValueError, match="장부 359"):
        d.add(*args)
    assert d.add(*args, separate="표 모양")["n"] == 360


def test_close_merges_same_and_tells_the_raising_role(book):
    path = book(row(359, role="design", what="부채 순서", why="x_부채.md"),
                row(360, "· 덧(조사) 수", role="lead", why="x_부채.md"))
    result = d.close(360, "lead", "가 — 4단계부터", same=[359])
    text = path.read_text(encoding="utf-8")
    assert "— 가 — 4단계부터 · 덧(조사) 수 |" in text and "360 으로 합침" in text
    assert result["to"] == ["design"] and result["channel"].name.startswith("lead→design_")
    assert "답: 가 — 4단계부터" in result["channel"].read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="이미 닫힘"):
        d.close(360, "lead", "또")


def test_supersede_closes_the_old_row_and_drops_its_open_head(book):
    path = book(row(10, "열림 · 따로(x)"), row(12, "닫힘 1124 — 가"))
    assert not d.supersede(10, 12, "12 가")["already"] and d.supersede(10, 12)["already"]
    old, new = d.rows(path.read_text(encoding="utf-8"))
    assert old["st"] == "⤳ 뒤집힘(→ 장부 12 · 12 가) · 따로(x)" and not d.is_open(old)
    assert new["st"].count("장부 10 뒤집음") == 1
    with pytest.raises(ValueError, match="99 행 없음"):
        d.supersede(10, 99)


STATUSES = ["열림", "· 덧(1027): 확인", "열림  **닫힘(1002 오너: 됨)**", "열림 · 1021 12:3x 닫힘(팀원)",
            "닫힘(1101)", "열림 결정됨", "⤳ 뒤집힘(→ 장부 3) 열림", "열림 · 닫힘 조건은 뒤에", "보류", "열림 **곧 닫힘**",
            "열림 · 닫힘 （전각）", ""]


def test_open_rows_and_tidy(book):
    path = book(*[row(i + 1, s) for i, s in enumerate(STATUSES)])
    assert [r["n"] for r in d.open_rows()] == [1, 2, 8]
    assert d.tidy(dry=True) == [3, 4, 6, 10, 11] == d.tidy()
    assert d.tidy() == [] and "닫힘(칸 안 표지) · **닫힘(1002" in path.read_text(encoding="utf-8")


OLD = Path(os.environ.get("ZLOOP_OLD_REPO", "/nonexistent")) / "tools" / "ledger_add.js"


@pytest.mark.skipif(not (OLD.exists() and shutil.which("node")), reason="옛 저장소 대조는 ZLOOP_OLD_REPO 로")
def test_open_rows_match_the_node_version(book):
    path = book(*[row(i + 1, s) for i, s in enumerate(STATUSES)], row(99, what="칸 \\| 안 막대"))
    script = f"const L=require({json.dumps(str(OLD))});console.log(JSON.stringify(L.rowsOf(require('fs').readFileSync({json.dumps(str(path))},'utf8')).filter(L.isOpen).map(r=>r.n)))"
    node = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert [r["n"] for r in d.open_rows()] == json.loads(node.stdout)
