import json

from conftest import bash, context, git, hook, reason, records, tool

from zloop.core import paths
from zloop.hooks import entry
from zloop.orders import orders


def test_session_without_role_gets_nothing():
    for event in ["session-start", "prompt", "stop", "subagent-start", "permission", "notification", "post-tool"]:
        assert hook(event, "none", prompt="왜 또 그래", tool_name="Bash", tool_input={"command": "ls"},
                    last_assistant_message="I am done, all tests pass") == (0, {}), event
    assert records("cmd", "none") == []


def test_a_crashing_check_does_not_block(monkeypatch):
    from zloop.hooks import git_guard
    monkeypatch.setattr(git_guard, "_bash_check", lambda *a: 1 / 0)
    assert hook("pre-tool", tool_name="Bash", tool_input={"command": "ls"}) == (0, {})
    assert "ZeroDivision" in paths.state("errors.jsonl").read_text()


def test_broken_config_does_not_block(tmp_path):
    (tmp_path / "roles.toml").write_text("[[[")
    assert entry.run("stop", {"session_id": "new"}) == (0, "")


def test_session_start_injects_rules_charter_and_orders(tmp_path):
    (tmp_path / "charter.md").write_text("---\nname: c\n---\n헌장 본문")
    (tmp_path / "places.toml").write_text(f'charter = "{tmp_path}/charter.md"\n')
    orders.add("로그 고치기", "시험 통과", who="worker1", first="로그 파일 보기")
    text = context(hook("session-start", source="startup")[1])
    assert text.index("로그 고치기") < text.index("역할 규칙")
    assert "헌장 본문" in text and "name: c" not in text
    assert "압축 직후" not in text
    assert "압축 직후" in context(hook("session-start", source="compact")[1])


def test_session_start_is_capped(tmp_path):
    (tmp_path / "w.md").write_text("가" * 20000)
    (tmp_path / "places.toml").write_text(f'work_order = "{tmp_path}/w.md"\n')
    text = context(hook("session-start")[1])
    assert len(text) <= 19000 and "잘림" in text


def test_prompt_adds_clock_and_records_correction():
    text = context(hook("prompt", prompt="왜 또 그렇게 했어")[1])
    assert "지금 시각" in text
    assert records("turn")[0]["human"] is True
    assert records("correction")[0]["text"].startswith("왜 또")
    hook("prompt", prompt="<system-reminder>왜 또</system-reminder>")
    assert len(records("correction")) == 1


def test_prompt_shows_closed_ledger_rows_once(monkeypatch):
    from zloop.ledger import decisions
    rows = [{"n": 3, "role": "worker1", "st": "열림", "what": "w", "why": ""}]
    monkeypatch.setattr(decisions, "all_rows", lambda: rows)
    assert "장부 3" not in context(hook("prompt", prompt="하나")[1])
    rows[0] = {**rows[0], "st": "닫힘 — 끝"}
    assert "장부 3" in context(hook("prompt", prompt="둘")[1])
    assert "장부 3" not in context(hook("prompt", prompt="셋")[1])


def test_command_gets_number_and_exit():
    out = hook("post-tool", tool_name="Bash", tool_input={"command": "pytest -q"}, tool_response={})[1]
    (r,) = records("cmd")
    assert r["exit"] == 0 and f"cmd#{r['no']}" in context(out)
    hook("post-tool-fail", tool_name="Bash", tool_input={"command": "false"}, error="Exit code 2\nboom",
         hook_event_name="PostToolUseFailure")
    assert records("cmd")[-1]["exit"] == 2
    hook("post-tool", tool_name="Bash", tool_input={"command": "pytest | tail"}, tool_response={})
    assert records("cmd")[-1]["exit"] == "unknown"


def test_waiting_mark_and_permission_log():
    hook("permission", tool_name="Bash", tool_input={"command": "cd /x && TOKEN=abc curl http://h"})
    mark = json.loads(paths.state("waiting", "w.json").read_text())
    assert mark["kind"] == "허락" and mark["word"] == "curl"
    assert "abc" not in records("perm_prompt")[0]["cmd"]
    hook("notification", notification_type="idle_prompt")
    hook("notification", notification_type="elicitation_dialog")
    assert json.loads(paths.state("waiting", "w.json").read_text())["kind"] == "물음"


def test_subagent_gets_rules_only_when_dev(tmp_path, monkeypatch):
    monkeypatch.setenv("PONYTAIL_SUBAGENT_MATCHER", "coder")
    (tmp_path / "style.md").write_text("x\n<!-- 서브에이전트:시작 -->\n짧게 씀\n<!-- 서브에이전트:끝 -->\n")
    (tmp_path / "places.toml").write_text(f'style_md = "{tmp_path}/style.md"\n')
    assert "짧게 씀" in context(hook("subagent-start", agent_type="coder", agent_id="a")[1])
    assert "짧게 씀" not in context(hook("subagent-start", agent_type="Explore", agent_id="b")[1])
    assert [r["injected"] for r in records("subagent")] == [True, False]


def test_health_reports_missing_hooks(tmp_path):
    from zloop.hooks import health
    bad = health.check(settings=tmp_path / "no.json", githooks=tmp_path, hooks_path="")
    assert "settings" in bad and "pre-push" in bad and "core.hooksPath" in bad


def test_templates_cover_every_event(tmp_path):
    from zloop.hooks import health
    settings = json.loads((health.TEMPLATES / "settings.hooks.json").read_text())
    used = {h["command"].split()[-1] for groups in settings["hooks"].values() for g in groups for h in g["hooks"]}
    assert used == set(entry.EVENTS)
    for name in ["commit-msg", "pre-push"]:
        assert (health.TEMPLATES / "githooks" / name).stat().st_mode & 0o111


def test_health_accepts_the_template_settings():
    from zloop.hooks import health
    assert "settings" not in health.check(settings=health.TEMPLATES / "settings.hooks.json", githooks=health.TEMPLATES / "githooks",
                                          hooks_path=str(health.TEMPLATES / "githooks"))
