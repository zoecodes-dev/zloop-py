import subprocess
from pathlib import Path

import pytest

from zloop import cli
from zloop.docs import design_check, design_new, handoff_doc, impact_table, reader_rounds

EXAMPLE = Path(__file__).parents[2] / "examples" / "설계_예시.md"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null",
                           *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    (path / "price.py").write_text("def total_price(x):\n    return x\n")
    (path / "bill.py").write_text("from price import total_price\nprint(total_price(1))\n")
    git(path, "add", ".")
    git(path, "commit", "-qm", "init")
    return path


def test_example_document_passes(capsys):
    assert design_check.problems(EXAMPLE.read_text(), EXAMPLE) == []
    assert cli.main(["docs", "check", str(EXAMPLE)]) is None
    assert "다 맞음" in capsys.readouterr().out


def test_new_document_is_created_once_and_fails_the_check(zloop_dirs):
    (zloop_dirs / "places.toml").write_text(f'main = "{zloop_dirs}/main"\n')
    path = design_new.create("design", "할인 계산")
    assert path.name.startswith("design_") and path.name.endswith("_할인_계산.md")
    found = design_check.problems(path.read_text(), path)
    assert any("끝 조건" in p for p in found) and any("대안" in p for p in found)
    path.write_text("고친 글")
    assert design_new.create("design", "할인 계산").read_text() == "고친 글"


def test_open_questions_and_alternatives_without_reason():
    text = EXAMPLE.read_text().replace("고르지 않은 까닭:", "까닭 없음") + "\n- 열린 물음: 캐시는?\n## 기록\n- x\n"
    found = "\n".join(design_check.problems(text.replace("## 안 할 것 · 열린 물음", "## 안 할 것 · 열린 물음\n- 열린 물음: 캐시는?"), EXAMPLE))
    assert "고르지 않은 까닭" in found and "열린 물음" in found


def test_impact_table_lists_producer_and_consumer_and_check_wants_them(repo):
    rows = impact_table.scan(repo, ["total_price"], ref="HEAD")
    assert [(r["file"], r["kind"]) for r in rows] == [("price.py", "생산"), ("bill.py", "소비")]
    table = "\n".join(impact_table.render(rows, ["total_price"], "HEAD"))
    assert any("처리 칸" in p for p in impact_table.check(table, repo, "HEAD"))
    filled = table.replace("|  |\n", "| 바꿈 |\n").replace("|  |", "| 바꿈 |")
    assert impact_table.check(filled, repo, "HEAD") == []
    assert any("bill.py" in p for p in impact_table.check(filled.replace("| bill.py", "| other.py"), repo, "HEAD"))


def test_handoff_draft_and_style_check(repo, tmp_path, zloop_dirs):
    (repo / "price.py").write_text("def total_price(x):\n    return x * 2\n")
    git(repo, "commit", "-qam", "가격 두 배")
    out = handoff_doc.create(str(repo), "HEAD~1..HEAD", "가격 계산", "결정 요청", tmp_path / "out", "담당")
    assert "price.py" in out.read_text() and "가격 두 배" in out.read_text()
    assert any("채우지 않은" in p for p in handoff_doc.check(out.read_text()))
    good = "# 가격 확인 — 2026-01-01 기준\n\n값을 정해 주셔야 하는 문서입니다.\n\n문서 종류: 결정 요청 · 받는 분: 담당\n"
    assert handoff_doc.check(good) == []
    assert handoff_doc.check(good + "\n우리 쪽에서 안 넣음.\n")


def test_leftover_work_needs_an_order_number():
    assert handoff_doc.loose("- 정산 검증은 미착수\n- 로그 정리는 후속 담당 O12\n") == ["- 정산 검증은 미착수"]


def test_reader_rounds_converge(zloop_dirs, tmp_path):
    doc = tmp_path / "r.md"
    doc.write_text("# 제목\n\n## 결과\n값이 늘었습니다.\n")
    first = reader_rounds.add(doc, '물음 1개\n- [A] "값이 늘었습니다" — 무슨 값?\n')
    assert first["fresh"] == 1 and first["code"] == 1
    again = reader_rounds.add(doc, '- [A] "값이 늘었습니다" — 여전히?\n')
    assert again["fresh"] == 0 and again["code"] == 0
    with pytest.raises(ValueError):
        reader_rounds.add(doc, "물음 3개인데 형식이 다름")
    assert "2 회" in reader_rounds.note(doc)
