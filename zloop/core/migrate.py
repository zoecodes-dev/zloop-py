"""Node 판의 places.json·roles.json → toml. 값은 안 바꾸고, toml 에 없는 null 만 뺌."""
import json
import re
import tomllib
from pathlib import Path

from . import paths
from .worklog import write_atomic


def _key(k):
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _inline(k)


def _inline(v):
    """한 줄 toml 값. 배열 안 표는 한 줄이어야 함."""
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_key(k)} = {_inline(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(map(_inline, v)) + "]"
    if isinstance(v, float):
        return repr(v)
    # JSON 의 글·정수·참거짓은 toml 로도 같은 모양. DEL 만 toml 이 따로 막음
    return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")


def _table(data, head=()):
    plain = {k: v for k, v in data.items() if not isinstance(v, dict)}
    out = [f"[{'.'.join(map(_key, head))}]"] if head and (plain or not data) else []
    for k, v in plain.items():
        if isinstance(v, list) and v:
            rows = "[" + "".join(f"\n  {_inline(x)}," for x in v) + "\n]"
        else:
            rows = _inline(v)
        out.append(f"{_key(k)} = {rows}")
    for k, v in data.items():
        if isinstance(v, dict):
            out += [""] + _table(v, (*head, k))
    return out


def _without_null(v, at, dropped):
    if isinstance(v, dict):
        dropped += [".".join((*at, k)) for k, x in v.items() if x is None]
        return {k: _without_null(x, (*at, k), dropped) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        dropped += [".".join(at)] * (None in v)
        return [_without_null(x, at, dropped) for x in v if x is not None]
    return v


def convert(source):
    """(toml 글, 뺀 null 자리). 다시 읽은 값이 다르면 ValueError."""
    dropped = []
    data = _without_null(json.loads(Path(source).read_text(encoding="utf-8")), (), dropped)
    text = "\n".join(_table(data)).lstrip("\n") + "\n"
    if tomllib.loads(text) != data:
        raise ValueError(f"{source}: 바꾼 값이 원본과 다름")
    return text, dropped


def migrate(source_dir, force=False):
    """둘 다 바꿀 수 있을 때만 씀. (쓴 파일, 뺀 null 자리)."""
    plan = [(Path(source_dir) / "places.json", paths.places_file()),
            (Path(source_dir) / "roles.json", paths.roles_file())]
    existing = [str(dst) for _, dst in plan if dst.exists()]
    if existing and not force:
        raise FileExistsError(f"이미 있음(덮으려면 --force): {', '.join(existing)}")
    done = [(dst, *convert(src)) for src, dst in plan]
    for dst, text, _ in done:
        dst.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(dst, text)
    return [dst for dst, _, _ in done], [f"{dst.name}: {d}" for dst, _, ds in done for d in ds]
