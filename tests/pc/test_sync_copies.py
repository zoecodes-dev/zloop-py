import pytest

from zloop.pc import sync_copies as sc


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read(path):
    return path.read_text(encoding="utf-8")


def statuses(pairs):
    return sorted(x["status"] for x in sc.check(pairs))


@pytest.fixture
def pairs(tmp_path):
    s, d = tmp_path / "src", tmp_path / "dst"
    put(s / "style.md", "a\n")
    put(s / "skills/x/SKILL.md",
        'python ".claude/skills/x/run.py" ".claude\\skills\\x\\a.py" · 볼트 `CLAUDE.md` · 팀 `CLAUDE.md` · Claude Code 세션에서\n')
    put(s / "skills/x/run.py", 'P = ".claude/skills/x"\n')
    put(s / "skills/x/__pycache__/a.pyc", "x")
    return [{"src": str(s / "style.md"), "dst": str(d / "style.md")},
            {"src": str(s / "skills"), "dst": str(d / "skills"), "rules": "codex"}]


def test_first_sync_rewrites_path_tokens_in_md_only(tmp_path, pairs):
    done, refused = sc.sync(pairs)
    d = tmp_path / "dst"
    assert refused == []
    assert read(d / "skills/x/SKILL.md") == (
        'python ".Codex/skills/x/run.py" ".Codex\\skills\\x\\a.py" · 볼트 `AGENTS.md` · 팀 `AGENTS.md` · Codex 세션에서\n')
    assert read(d / "skills/x/run.py") == 'P = ".claude/skills/x"\n'
    assert not (d / "skills/x/__pycache__").exists()
    assert sc.check(pairs) == []


def test_behind_is_synced_edited_is_refused_extra_is_reported(tmp_path, pairs):
    s, d = tmp_path / "src", tmp_path / "dst"
    sc.sync(pairs)
    put(s / "style.md", "b\n")
    assert statuses(pairs) == ["behind"]
    assert len(sc.sync(pairs)[0]) == 1
    assert read(d / "style.md") == "b\n"
    put(d / "skills/x/run.py", "손으로 고침\n")
    put(s / "skills/x/run.py", "P = 2\n")
    put(d / "skills/x/extra.md", "사본에만\n")
    refused = sc.sync(pairs)[1]
    assert sorted(x["status"] for x in refused) == ["edited", "extra"]
    assert read(d / "skills/x/run.py") == "손으로 고침\n"
    assert (d / "skills/x/extra.md").exists()


def test_unknown_copy_is_refused_until_overwrite_requested(tmp_path, pairs):
    put(tmp_path / "dst/style.md", "원래 있던 글\n")
    refused = sc.sync(pairs)[1]
    assert [x["status"] for x in refused] == ["unknown"]
    assert read(tmp_path / "dst/style.md") == "원래 있던 글\n"
    sc.sync(pairs, overwrite_unknown=True)
    assert read(tmp_path / "dst/style.md") == "a\n"


def test_front_matter_value_with_unquoted_colon_is_reported(tmp_path, pairs):
    f = tmp_path / "src/skills/fm.md"
    put(f, "---\nname: fm\ndescription: 쓰는 법 — Work model: 메인\n---\n본문\n")
    assert any(x["status"] == "yaml" and x["key"] == "description" for x in sc.check(pairs))
    put(f, '---\nname: fm\ndescription: "쓰는 법 — Work model: 메인"\n---\n본문\n')
    assert not any(x["status"] == "yaml" for x in sc.check(pairs))


def test_block_pair_replaces_only_marked_region(tmp_path):
    a, b, dst, bare = (tmp_path / n for n in ("std.md", "sys.md", "AGENTS.md", "BARE.md"))
    put(a, "# 기준\n- 하나\n")
    put(b, "# 이해\n- 둘\n")
    start, end = "<!-- sync:상시 시작 — 자동, 손대지 말 것 -->", "<!-- sync:상시 끝 -->"
    put(dst, f"# 검토자\n고유 글\n{start}\n옛 글\n{end}\n뒤 고유 글\n")
    put(bare, "# 표시 없음\n")
    pairs = [{"src": [str(a), str(b)], "dst": str(dst), "block": "상시"},
             {"src": [str(a)], "dst": str(bare), "block": "상시"}]
    assert statuses(pairs) == ["behind", "no-block"]
    assert len(sc.sync(pairs)[0]) == 1
    assert read(dst) == f"# 검토자\n고유 글\n{start}\n# 기준\n- 하나\n\n\n# 이해\n- 둘\n{end}\n뒤 고유 글\n"
    assert read(bare) == "# 표시 없음\n"
    assert statuses(pairs) == ["no-block"]


def test_pair_with_missing_source_is_skipped(tmp_path):
    pairs = [{"src": str(tmp_path / "none"), "dst": str(tmp_path / "out")}]
    assert sc.sync(pairs) == ([], [])
    assert not (tmp_path / "out").exists()
