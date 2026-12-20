import pytest
from conftest import context, hook, reason, records, tool


def stop(message, sid="w", **kw):
    return hook("stop", sid, last_assistant_message=message, **kw)[1].get("reason", "")


def cmd(command="pytest -q", error=None):
    event = "post-tool-fail" if error else "post-tool"
    hook(event, tool_name="Bash", tool_input={"command": command}, tool_response={}, error=error or "",
         hook_event_name="PostToolUseFailure" if error else "PostToolUse")
    return records("cmd")[-1]["no"]


def test_pass_claim_needs_passing_verification_command():
    assert "근거" in stop("테스트 통과했어요.")
    good, bad, other = cmd(), cmd(error="Exit code 1"), cmd("ls")
    assert not stop(f"테스트 통과했어요 cmd#{good}.")
    assert stop(f"테스트 통과했어요 cmd#{bad}.")
    assert stop(f"테스트 통과했어요 cmd#{other}.")
    assert not stop("테스트가 통과하면 올릴게요.")


def test_second_stop_records_instead_of_blocking():
    assert not stop("테스트 통과했어요.", stop_hook_active=True)
    assert records("claim")


@pytest.mark.parametrize("message,word", [
    ("I have finished the whole refactoring of the module and everything works fine now.", "한국어"),
    ("느린 것은 캐시 때문이에요.", "원인"),
    ("다음 단계도 진행할까요?", "끝맺음"),
])
def test_stop_blocks(message, word):
    assert word in stop(message)


def test_lead_keeps_workers_busy():
    from zloop.orders import orders
    orders.add("할 일", "끝", who="lead", first="로그 파일 보기")
    assert "worker1" in stop("정리했어요.", "l")
    assert not stop("정리했어요.", "w")


def send(message, sid="w", name="SendMessage"):
    return tool(name, sid, to="x", message=message)


def test_send_denies_things_that_do_not_exist(tmp_path):
    (tmp_path / "places.toml").write_text(f'channels = "{tmp_path}/ch"\n')
    assert "cmd#99" in reason(send("cmd#99 확인"))
    assert "O999999" in reason(send("O999999 맡아 주세요"))
    assert "abc1234" in reason(send("커밋 abc1234 올림"))
    assert "없는.md" in reason(send("채널/세션/없는.md 를 읽어 주세요"))
    assert not reason(send("확인 부탁해요"))
    assert not reason(send("cmd#99", sid="none"))


def test_send_denies_handoff_without_number():
    assert reason(send("이건 후속 담당이 보면 돼요"))


def test_send_claim_blocks_only_for_block_roles():
    out = send("테스트 통과")
    assert not reason(out) and "근거 없는" in context(out)
    assert reason(send("테스트 통과", "r"))
