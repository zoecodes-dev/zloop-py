import json

import pytest

from zloop.core import paths, worklog
from zloop.ledger import corrections, memory_mark as mm, rec, recall

INDEX = ["- [옛 규칙](old.md) — 옛", "- [새 규칙](new.md) — 새", "- [가](a.md) — 가", "- [나](b.md) — 나",
         "- [인계 1021](/x/인계서_lead_20261021_저녁.md) — 옛 판",
         "- [인계 1022](/x/인계서_lead_20261022_저녁.md) — 새 판", "- [무관](/x/other.md) — 그대로"]


@pytest.fixture
def mem(tmp_path):
    folder = tmp_path / "mem"
    folder.mkdir()
    (folder / "MEMORY.md").write_text("\n".join(INDEX) + "\n", encoding="utf-8")
    for name in ("old", "new", "a", "b"):
        (folder / f"{name}.md").write_text(
            f"---\nname: {name}\ndescription: d\nmetadata:\n  type: project\n---\n\n본문\n", encoding="utf-8")
    ledger = tmp_path / "l.md"
    ledger.write_text("| 번호 | 날짜 | 올린 역할 | 무엇 | 왜 | 선택지 | 추천 | 상태 |\n|---|---|---|---|---|---|---|---|\n"
                      "| 10 | 1109 | lead | DEMO 하나 O1111 | 대조: x | 가 | 가 | ⤳ 뒤집힘(→ 장부 12) |\n"
                      "| 12 | 1124 | lead | DEMO 둘 O1111 | 대조: x | 가 | 가 | 닫힘 1124 |\n", encoding="utf-8")
    paths.places_file().write_text(
        f'memory_dir = "{folder}"\nledger = "{ledger}"\nchannels = "{tmp_path / "ch"}"\n', encoding="utf-8")
    return folder


def index(mem):
    return (mem / "MEMORY.md").read_text(encoding="utf-8").split("\n")


def test_supersede_marks_index_and_file_once(mem):
    mm.supersede("old.md", "new.md")
    mm.supersede("old.md", "new.md")
    assert index(mem)[0] == "- ⤳ 뒤집힘(→ new) [옛 규칙](old.md) — 옛" and index(mem)[1:-1] == INDEX[1:]
    assert (mem / "old.md").read_text(encoding="utf-8").count("superseded_by: new\n") == 1


def test_contest_then_resolve(mem):
    with pytest.raises(ValueError, match="까닭"):
        mm.contest("a.md", "b.md", "")
    mm.contest("a.md", "b.md", "값 출처가 다름")
    assert index(mem)[2].startswith("- ⚖ 판정 대기(↔ b) [가]") and sorted(mm.check()["pending"]) == ["a", "b"]
    mm.resolve("a.md", "b.md")
    assert index(mem)[2] == INDEX[2] and index(mem)[3].startswith("- ⤳ 뒤집힘(→ a) [나]")
    assert mm.check()["pending"] == []


def test_check_finds_old_handover_and_ambiguous_name_stops(mem):
    missing = mm.check()["missing"]
    assert [(m["target"], m["hand"]) for m in missing] == [("/x/인계서_lead_20261021_저녁.md", True)]
    with pytest.raises(ValueError, match="2 개"):
        mm.supersede("인계서_lead", "new.md")


def test_stale_lists_project_memories_and_verified_moves_back(mem):
    mm.verified("a.md", "2000-01-01")
    assert mm.stale(1)[0]["name"] == "a"
    mm.verified("a.md", "2099-01-01")
    assert mm.stale(10)[-1]["name"] == "a"


def test_recall_searches_sources_and_marks_superseded(mem, tmp_path):
    (tmp_path / "ch/세션").mkdir(parents=True)
    (tmp_path / "ch/세션/lead→design_20261130_200_DEMO.md").write_text("본문 DEMOWORD\n", encoding="utf-8")
    state = paths.state("orders.jsonl")
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"ts": "2026-11-30T11:00:00+09:00", "kind": "add", "id": "O9",
                                 "text": "DEMO 지시", "who": "design"}) + "\n", encoding="utf-8")
    found = recall.search(["demo"])
    assert {h["src"] for h in found} == {"장부", "채널", "지시"}
    old = next(h for h in found if h["id"] == "10")
    assert old["head"].startswith("⤳ ")
    assert recall.search(["demoword"])[0]["src"] == "채널"
    assert "DEMOWORD" in recall.show("채널:200") and "본문" in recall.show("기억:old.md")
    with pytest.raises(ValueError, match="없음"):
        recall.show("장부:999")
    assert [h["src"] for h in recall.search(["규칙"], sources=["기억", "지시"])] == ["기억", "기억"]


def test_broken_source_does_not_hide_the_others(mem):
    paths.places_file().write_text(f'memory_dir = "{mem}"\n', encoding="utf-8")
    found = recall.search(["규칙"])
    assert any(h.get("error") for h in found) and any(h["src"] == "기억" for h in found)


def test_record_needs_session_and_valid_kind(monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    with pytest.raises(ValueError, match="세션"):
        rec.record("intent", "x", for_whom="팀")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    for args in (("wish", "x"), ("intent", "x"), ("done", "--x")):
        with pytest.raises(ValueError):
            rec.record(*args)
    rec.record("intent", "고침", for_whom="팀")
    assert worklog.read_session("s1")[-1]["for"] == "팀"


def test_corrections_review_shows_only_new_items(mem, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    number = corrections.note("password=hunter2 를 잘못 씀")
    text = corrections.render()
    assert "mistake" in text and "hunter2" not in text and f"--mark {number}" in text
    assert corrections.pending() >= 1
    corrections.mark(number)
    assert "mistake" not in corrections.render()
