import json

from zloop.core import paths
from zloop.session import roles

ROLES = '[roles.lead]\nnames=["lead","audit"]\n[roles.design]\nstop="record"\n'


def setup():
    paths.roles_file().write_text(ROLES, encoding="utf-8")


def test_name_and_alias():
    setup()
    assert roles.role_by_name("audit") == "lead" and roles.role_by_name("design") == "design"
    assert roles.role_by_name("아무개") is None


def test_title_makes_a_role_session_and_is_remembered(monkeypatch):
    setup()
    assert roles.role_of({"session_id": "s1", "session_title": "audit"}) == "lead"
    assert roles.role_of({"session_id": "s1"}) == "lead"
    monkeypatch.setenv("ZLOOP_ROLE", "lead")
    assert roles.role_of({"session_id": "s2"}) is None
    assert roles.role_of({}) is None


def test_rename_in_transcript(tmp_path):
    setup()
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(json.dumps({"type": "custom-title", "customTitle": "design"}) + "\n")
    assert roles.role_of({"session_id": "s3", "transcript_path": str(transcript)}) == "design"


def test_stop_and_send_defaults():
    setup()
    assert roles.role_conf("design")["stop"] == "record"
    assert roles.role_conf("lead") == {"names": ["lead", "audit"], "stop": "block", "send": "record"}
