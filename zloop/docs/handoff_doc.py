"""팀원 전달 문서: git 범위에서 초안, 문체 검사, 번호 없는 넘김 검사."""
import re
from pathlib import Path

from ..core import worklog
from ..suite import scope

KINDS = ["수정 요청", "결정 요청", "공유"]
LEFT = re.compile(r"미착수|우리 몫|후속 담당|재현 담당|다음 런에서 (?:보|고치|확인|다시)")
HAS_ID = re.compile(r"(?<![\w-])(?:O|P2-)\d+(?!\d)|장부 ?\d{1,4}(?!\d)|\(지시 아님\)")
MEMO = re.compile(r"(?:^|[\s(·,])(안 (?:만듦|넣음|씀|함|봄|냄|둠|고침|붙임|옮김|더함|돌림|올림|읽음|바꿈|뺌|막음|보냄|지움))(?=[\s.,·)」]|$)")
SESSION = re.compile(r"\b(?:audit|verifier|codex)\b|(?:fix|run|설계|조사) ?세션")
LINT = [(r"우리|저희", "「우리 · 저희」 — 주어 없이"), (r"하지 마세요|해 주세요|주세요", "시키는 말 — 「수정 제안」 명사형으로"),
        (r"추정|재지 않았|안 잼|확인하지 못했|확인 못 함", "검증 상태 — _근거.md 로")]


def _plain_lines(text):
    """(줄 번호, 글) — 코드 울타리와 백틱 안은 뺌."""
    fence = False
    for number, line in enumerate(text.split("\n"), 1):
        if line.strip().startswith("```"):
            fence = not fence
        elif not fence:
            yield number, re.sub(r"`[^`]*`", "", line).strip()


def loose(text):
    """번호 없이 넘긴 남은 일."""
    return [x[:120] for _, x in _plain_lines(text)
            if not x.startswith("#") and LEFT.search(re.sub(r"「[^」]*」", "", x)) and not HAS_ID.search(x)]


def check(text):
    bad = []
    if not re.search(rf"(?m)^문서 종류: (?:{'|'.join(KINDS)})", text):
        bad.append(f"「문서 종류: {' | '.join(KINDS)}」 줄 없음")
    head = re.split(r"(?m)^## ", text)[0]
    if not any(re.match(r"[^#|\-\s<]", x.strip()) and not x.strip().startswith(("문서 종류:", "받는 분:"))
               for x in head.split("\n")):
        bad.append("첫 절 앞에 받는 분이 할 일 · 중요도 기준 문장 없음")
    for number, line in _plain_lines(text):
        bad += [f"{number}: {what} — {line[:40]}" for pattern, what in LINT if re.search(pattern, line)]
        if SESSION.search(line):
            bad.append(f"{number}: 세션 이름 — {line[:40]}")
        if memo := MEMO.search(line):
            bad.append(f"{number}: 메모 말투 「{memo[1]}」 — 「제외·없음」")
        if line and not re.match(r"#|\||-|\d+\.|>|!\[|문서 종류:|받는 분:", line):
            if not re.search(r"(?:니다|세요|시오)(?:\([^)]*\))?[.」]*$|<[^>]+>$", line):
                bad.append(f"{number}: 본문이 공손체로 안 끝남 — {line[-20:]}")
    if any(re.search(r"<[^>\n]{1,30}>", line) for _, line in _plain_lines(text)):
        bad.append("채우지 않은 <자리> 남음")
    return bad


def create(repo, commits, title, kind, folder, to="팀원"):
    """git 범위로 초안. 이미 있으면 안 덮음."""
    if kind not in KINDS:
        raise ValueError(f"--kind 는 {' | '.join(KINDS)}")
    log = scope.git(repo, "log", "--reverse", "--format=%h %s", commits).strip().split("\n")
    files = scope.git(repo, "diff", "--name-only", commits).split()
    day = worklog.kst_date()
    slug = re.sub(r"[\s/]+", "_", title)
    path = Path(folder) / to / f"{day.replace('-', '')}_{slug}.md"
    if path.exists():
        raise ValueError(f"이미 있음: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = [f"# {title} 확인 내용 — {day} 기준", "", "<받는 분이 이 문서로 할 일과 중요도 기준 — 한두 문장>", "",
            f"문서 종류: {kind} · 받는 분: {to}", "", "## <묶음 이름>", "", "<지금 · 맞춰야 할 것 · 수정 제안>", "",
            "## 코드 자리", "", *(f"- `{x}`" for x in log), f"- 범위 `{commits}`", "- 바뀐 파일",
            *(f"  - `{f}`" for f in files), f"- 되돌리기: `git revert {commits}`", ""]
    worklog.write_atomic(path, "\n".join(body))
    return path
