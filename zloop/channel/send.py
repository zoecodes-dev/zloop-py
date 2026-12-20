"""채널 파일 이름과 번호. 번호만 잡고 파일은 보내는 쪽이 본문과 함께 한 번에 씀."""
import re
from datetime import datetime
from pathlib import Path

from ..core import config, lock, paths, worklog

NAME_MAX = 200  # 파일 이름 255바이트를 넘으면 쓰기가 실패하고 번호만 먹음
FOLDER = "세션"


def root():
    channels = config.places().get("channels")
    if not channels:
        raise ValueError(f"채널 자리가 없음 — {paths.places_file()} 의 channels")
    return Path(channels).expanduser()


def num_of(name):
    m = re.search(r"_\d{8}_(\d{1,5})_", name)
    return int(m.group(1)) if m else None


def names_in(folder=FOLDER):
    """폴더와 지난/<월>/ 의 파일 이름."""
    base = root() / folder
    out = []
    for directory in (base, *sorted(base.glob("지난/*/"))):
        if directory.is_dir():
            out += [p.name for p in directory.iterdir()]
    return out


def today():
    return datetime.now(worklog.KST).strftime("%Y%m%d")


def reserve(folder):
    """파일에 쓴 번호와 예약만 한 번호를 모두 넘는 다음 번호."""
    counter = paths.state("channel_seq", folder)
    with lock.locked(paths.state("channel.lock"), timeout=30):
        try:
            last = int(counter.read_text())
        except FileNotFoundError:
            last = 0
        number = max([last, *(n for n in map(num_of, names_in(folder)) if n is not None)]) + 1
        counter.parent.mkdir(parents=True, exist_ok=True)
        worklog.write_atomic(counter, str(number))
    return number


def fit_name(head, topic):
    """이름이 NAME_MAX 바이트를 넘지 않게 요지를 자름."""
    text = re.sub(r'[/\\:*?"<>|\s]+', "_", topic)
    while text and len(f"{head}{text}.md".encode()) > NAME_MAX:
        text = text[:-1]
    return f"{head}{text.rstrip('_')}.md"


def create(sender, to, topic, folder=FOLDER):
    """쓸 파일의 경로를 돌려줌."""
    if not (sender and to and topic):
        raise ValueError("보낸이·받는이·요지가 모두 필요")
    if any(re.search(r"[/\\\s]", name) for name in (sender, to)):
        raise ValueError("보낸이·받는이에 / \\ 빈칸 금지")
    base = root() / folder
    base.mkdir(parents=True, exist_ok=True)
    return base / fit_name(f"{sender}→{to}_{today()}_{reserve(folder)}_", topic)
