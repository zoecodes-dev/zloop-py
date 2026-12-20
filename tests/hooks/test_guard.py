import pytest
from conftest import bash, context, reason, records, tool

DENIED = [
    "git reset --hard HEAD~1", "git add -A", "git add .", "git checkout -- .", "git clean -fd",
    "git stash -u", "git commit --no-verify -m x", "git -c core.hooksPath=/dev/null push",
    "git config --global core.hooksPath /tmp/x", "CLAUDE_CODE_SESSION_ID= git push",
    "pkill -f server.py", "while pgrep -f train.py; do sleep 1; done", "echo hi > notes.md",
    "git branch -D main", "git push origin --delete worker2/fix", "bash -c 'git reset --hard'",
]
ALLOWED = [
    "git add a.py", "git commit -m 'reset --hard 를 막음'", "git restore --staged .", "git stash",
    "pkill -f ^server", "pgrep -af server", "git branch -d worker1/done", "git branch -d w1/done",
    "cat notes.md", "git log --oneline", "git add -u .",
]


@pytest.mark.parametrize("command", DENIED)
def test_dangerous_commands_are_denied(command):
    assert reason(bash(command)), command


@pytest.mark.parametrize("command", ALLOWED)
def test_ordinary_commands_pass(command):
    assert not reason(bash(command)), command


def test_deny_is_recorded_with_masked_command():
    bash("TOKEN=abc git reset --hard")
    (r,) = records("guard")
    assert r["decision"] == "deny" and "abc" not in r["cmd"]


def test_git_guard_covers_sessions_without_role():
    assert reason(bash("git reset --hard", sid="none"))


def test_only_run_role_writes_run_tree(tmp_path):
    f = f"{tmp_path}/runtree/x.txt"
    assert reason(tool("Write", file_path=f, content="x"))
    assert reason(bash(f"rm {f}"))
    assert not reason(bash(f"cat {f}"))


def test_backtick_in_record_argument():
    assert reason(bash('zloop order add "`date` 고침"'))
    assert not reason(bash("zloop order add '`date` 고침'"))


def test_owner_document_must_not_show_internal_names(tmp_path):
    (tmp_path / "places.toml").write_text(f'[report_dirs]\nowner_review = "{tmp_path}/owner"\n')
    f = f"{tmp_path}/owner/a.md"
    assert reason(tool("Write", file_path=f, content="고친 파일은 guard.py"))
    assert not reason(tool("Write", file_path=f, content="쉬운 말\n## 근거\nguard.py"))


def test_channel_body_with_future_command_number(tmp_path):
    (tmp_path / "places.toml").write_text(f'channels = "{tmp_path}/ch"\n')
    assert reason(tool("Write", file_path=f"{tmp_path}/ch/a.md", content="근거 cmd#7"))


def test_agent_needs_model(tmp_path):
    assert reason(tool("Agent", prompt="x", subagent_type="general-purpose"))
    assert not reason(tool("Agent", prompt="x", model="opus"))
    assert not reason(tool("Agent", prompt="x", subagent_type="fork"))
    assert reason(tool("Workflow", script="agent('a', {label: 'b'})"))
    assert not reason(tool("Workflow", script="agent('a', {model: 'sonnet'})"))
    assert not reason(tool("Agent", sid="none", prompt="x"))


def test_agent_cap(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("".join(
        f'{{"type":"user","toolUseResult":{{"status":"async_launched","agentId":"a{i}"}}}}\n' for i in range(2)))
    from conftest import hook
    _, out = hook("pre-tool", tool_name="Agent", tool_input={"model": "opus"}, transcript_path=str(t))
    assert "2" in reason(out)


def test_owner_question_needs_tag():
    ask = lambda q, sid="w": reason(tool("AskUserQuestion", sid, questions=[{"question": q, "options": []}]))
    assert ask("지울까요?")
    assert not ask("[손] 지워 주세요")
    assert ask("[결정] 어느 쪽?")
    assert not ask("[결정] 대조: 장부에 없음. 어느 쪽?")
    assert not ask("지울까요?", "l")


def test_first_edit_of_a_function_asks_for_a_plan_once(repo):
    f = repo / "a.py"
    edit = dict(file_path=str(f), old_string="    return x", new_string="    return x + 1")
    assert "a.py#total_price" in reason(tool("Edit", **edit))
    from zloop.hooks import root_sweep
    root_sweep.save_plan("w", "a.py#total_price", {"symptom": "s"})
    assert not reason(tool("Edit", **edit))


def test_third_fix_needs_design(repo, tmp_path):
    from zloop.hooks import root_sweep
    args = ["증상이다", "만든 곳이다", "다른 자리", "고칠 층이다"]
    root_sweep.plan("s1", "a.py#total_price", args)
    root_sweep.plan("s2", "a.py#total_price", args)
    with pytest.raises(ValueError, match="설계"):
        root_sweep.plan("w", "a.py#total_price", args)
    edit = dict(file_path=str(repo / "a.py"), old_string="    return x", new_string="    return 2")
    assert "갈래" in reason(tool("Edit", **edit))
    doc = tmp_path / "d.md"
    doc.write_text("## 뿌리 층\n## 대안\n")
    root_sweep.plan("w", "a.py#total_price", args, str(doc))
    assert not reason(tool("Edit", **edit))


def test_edit_without_plan_shows_layer_table(repo):
    f = repo / "a.py"
    f.write_text("def total_price(x):\n    return x + 1\n")
    out = tool("Edit", event="post-tool", file_path=str(f), old_string="x", new_string="    return x + 1")
    assert "층 표" in context(out)


@pytest.mark.parametrize("command", ["zloop push delegate --daily 0-24", "env -u CLAUDECODE zloop push delegate --until 23:00",
                                     '"$HOME/zloop/.venv/bin/zloop" push delegate --daily 0-24'])
def test_claude_cannot_delegate_push_to_itself(command):
    assert reason(bash(command))


def test_delegation_file_is_not_writable():
    from zloop.core import paths
    assert reason(tool("Write", file_path=str(paths.state("push_delegation.json")), content="{}"))
    assert reason(bash(f"echo x > {paths.state('push_delegation.json')}"))
