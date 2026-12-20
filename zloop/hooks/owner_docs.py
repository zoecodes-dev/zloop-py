"""SessionStart: places.toml 의 owner_docs 파일들."""
from pathlib import Path

from ..core import config, worklog

CAP = 9000


def check(payload, role):
    files = config.places().get("owner_docs", [])
    parts = []
    for f in files:
        try:
            parts.append(Path(f).expanduser().read_text(encoding="utf-8").strip())
        except (OSError, UnicodeError) as e:
            worklog.log_error("owner_docs", e)
    text = "\n\n".join(parts)
    if len(text) > CAP:
        text = text[:CAP] + f"\n\n… 잘림 — 전문: {' · '.join(files)}"
    return {"context": text} if text else None
