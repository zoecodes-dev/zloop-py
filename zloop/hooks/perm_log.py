"""PermissionRequest: 권한 창이 뜬 명령을 적음."""
from ..core import worklog
from . import common


def check(payload, role):
    args = payload.get("tool_input") or {}
    common.record("perm_prompt", payload, role, tool=payload.get("tool_name"), cwd=payload.get("cwd"),
                  cmd=worklog.mask(args.get("command") or args.get("file_path") or ""))
