"""설계 문서 틀을 <main>/설계/ 에 만듦."""
import re
from pathlib import Path

from ..core import config, worklog

TEMPLATE = Path(__file__).parent.parent / "templates" / "design.md"


def create(role, name):
    if not role or not name or re.search(r"[/\\\s]", role):
        raise ValueError("사용: zloop docs new <역할> <일 이름>")
    main = config.places().get("main")
    if not main:
        raise ValueError("places.toml 의 main 이 없음")
    day = worklog.kst_date().replace("-", "")
    safe = re.sub(r'[/\\:*?"<>|\s]+', "_", name)[:60]
    path = Path(main).expanduser() / "설계" / f"{role}_{day}_{safe}.md"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        worklog.write_atomic(path, TEMPLATE.read_text(encoding="utf-8").format(role=role, name=name, day=day))
    return path
