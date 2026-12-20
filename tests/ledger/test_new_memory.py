from datetime import datetime, timedelta

import pytest

from zloop.core import paths, worklog
from zloop.ledger import decisions as d
from zloop.ledger import memory_index as mi
from zloop.ledger import memory_mark as mm
from zloop.ledger import recall

HEAD = "| 번호 | 날짜 | 올린 역할 | 무엇 | 왜 | 선택지 | 추천 | 상태 |\n|---|---|---|---|---|---|---|---|\n"


def md(ago):
    return (datetime.now(worklog.KST) - timedelta(days=ago)).strftime("%m%d")


def row(n, ago, status):
    return f"| {n} | {md(ago)} | x | 무엇 {n} | 왜 | 가 | 가 | {status} |"


@pytest.fixture
def places(tmp_path):
    (tmp_path / "mem").mkdir()
    paths.places_file().write_text(
        f'ledger = "{tmp_path / "장부.md"}"\nchannels = "{tmp_path / "ch"}"\nmemory_dir = "{tmp_path / "mem"}"\n',
        encoding="utf-8")
    return tmp_path


def book(places, *rows):
    (places / "장부.md").write_text("# 장부\n\n" + HEAD + "\n".join(rows) + "\n", encoding="utf-8")


def numbers(places):
    return [r["n"] for r in d.rows((places / "장부.md").read_text(encoding="utf-8"))]


def test_archive_moves_only_long_closed_rows_and_loses_none(places):
    book(places, row(1, 40, f"닫힘 {md(39)} 10:0x — 답"), row(2, 40, "열림"),
         row(3, 20, f"닫힘 {md(5)} — 답"), row(4, 30, "결정됨"))
    assert not d.archive()["done"]
    assert d.archive(force=True)["done"]
    assert numbers(places) == [2, 3] and sorted(r["n"] for r in d.all_rows()) == [1, 2, 3, 4]
    d.archive(force=True)
    assert len(d.all_rows()) == 4


def test_numbering_search_and_supersede_reach_the_archive(places, monkeypatch):
    book(places, row(3, 1, "열림"), row(9, 40, f"닫힘 {md(30)} — 답"))
    d.archive(force=True)
    assert d.add("lead", "[손] 새 일", "왜 대조: 해당 없음", "가", "가")["n"] == 10
    assert not d.supersede(9, 10)["already"]
    assert "⤳ 뒤집힘(→ 장부 10)" in d.show(9)
    assert next(h for h in recall.search(["무엇"], sources=["장부"]) if h["id"] == "9")["head"].startswith("⤳ ")
    with pytest.raises(ValueError, match="보관"):
        d.close(9, "lead", "답")
    monkeypatch.setattr(d, "ARCHIVE_MAX", 10)
    book(places, row(1, 40, f"닫힘 {md(30)} — 답"), row(2, 1, "열림"))
    assert d.add("lead", "[손] 또", "왜 대조: 해당 없음", "가", "가")["archive"]["done"]


def memory(places, name, description, extra="", date="2026-11-01"):
    (places / "mem" / name).write_text(
        f"---\nname: {name}\ndescription: {description}\nmetadata:\n  type: feedback\n  modified: {date}T00:00:00Z\n"
        f"{extra}---\n\n본문\n", encoding="utf-8")


@pytest.fixture
def topics(places):
    memory(places, "a-word.md", "낱말 규칙")
    memory(places, "b-push.md", "푸시는 계획 줄 뒤")
    memory(places, "c-old.md", "옛 결정", "  superseded_by: b-push\n")
    memory(places, "d-new.md", "오늘 생긴 질의서 규칙", date=worklog.kst_date())
    mi.tag("a-word.md", "말", always=True, title="낱말 지킴")
    mi.tag("b-push.md", "브랜치 · 푸시")
    mi.tag("c-old.md", "브랜치 · 푸시")
    (places / "mem/MEMORY.md").write_text("- [인계](/x/인계서.md) — 밖 링크\n- [낱말 지킴](a-word.md) — 손\n",
                                          encoding="utf-8")
    return places / "mem"


def test_index_is_rebuilt_from_topics_without_losing_anything(topics):
    mi.write()
    index = (topics / "MEMORY.md").read_text(encoding="utf-8")
    assert "## 늘 지킴\n- [낱말 지킴](a-word.md)" in index and "- [오늘 생긴 질의서 규칙](d-new.md)" in index
    assert "- 브랜치 · 푸시 2 — [목록](_주제/브랜치_푸시.md)" in index and "(/x/인계서.md)" in index
    assert "⤳ 뒤집힘(→ b-push) [옛 결정](../c-old.md)" in (topics / "_주제/브랜치_푸시.md").read_text(encoding="utf-8")
    assert mi.check() == [] and mi.maybe() is None
    assert "밖 링크" in paths.state("MEMORY.md.before").read_text(encoding="utf-8")
    (topics / "MEMORY.md").write_text(index.replace("낱말 지킴", "낱말 금지"), encoding="utf-8")
    mi.write()
    assert "[낱말 금지](a-word.md)" in (topics / "MEMORY.md").read_text(encoding="utf-8")


def test_related_needs_two_words_and_skips_superseded(topics):
    assert "d-new.md" in mi.related("오늘 생긴 질의서 를 다시")[0]
    assert mi.related("전혀 상관없는 글") == [] and not any("c-old" in line for line in mi.related("옛 결정 정리"))


def test_memory_listed_only_in_a_topic_file_is_still_found_and_marked(topics):
    mi.write()
    assert [h["id"] for h in recall.search(["계획 줄"], sources=["기억"])] == ["b-push.md"]
    mm.supersede("b-push.md", "a-word.md")
    assert "superseded_by: a-word" in (topics / "b-push.md").read_text(encoding="utf-8")
    assert mm.check()["missing"] == []
