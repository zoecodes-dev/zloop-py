r"""하루치 재료를 한 번만 뽑아 한 폴더에 모은다.

js-python-review 와 team-report 가 같은 재료를 각자 파던 것을 앞으로 뺐다.
이걸 먼저 돌리면 두 스킬을 병렬로 실행할 수 있다.

사용:
    python gather_day.py --date 2026-08-25 --out "<스크래치패드>\material-2026-08-25"

산출(폴더 안):
    00-README.md        시작점·커밋 수·파일 목록 요약. 에이전트는 이것부터 읽는다
    digest.md           세션 대화 다이제스트 (mine_transcript.py)
    git-log.txt         당일 커밋 전문(본문 포함) — 의사결정 근거
    git-stat.txt        커밋별 추가·삭제 파일
    git-deleted.txt     당일 삭제된 파일만
    git-diff.patch      파이프라인 코드 범위 diff (DIFF_PATHS)
"""
import argparse, json, os, shutil, subprocess, sys, re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import digest_archive

# 레포는 한 곳이 아니다 — 같은 origin 의 클론을 넷까지 띄워놓고 폴더마다 세션을 돌린다
# (my_repo · -run · -A · -obs). 하드코딩하면 일과가 옮겨간 날 커밋 0건으로 보인다:
# 2026-09-04~09 이 그렇게 빠졌다(실제 zloop 커밋 4·16·76·119·156·101건).
# 그래서 그날 커밋이 가장 많은 클론과, 그 커밋을 가장 많이 담은 ref 를 그때그때 고른다.
WORK = "~/work"
REPO = "~/work/my-project"   # pick_repo() 가 그날 것으로 바꾼다

# 일과 diff 를 뜰 범위. 파이프라인 코드만 담는다.
# webui 는 따로 도는 작업이라 뺐다 — 넣으려면 목록에 'webui' 를 더한다.
# 2026-08-31 실측: 아래 범위 1.2MB/199파일, webui 포함 시 1.8MB/300파일.
OWNER_EMAILS = {"you@example.com"}
# zloop 의 성과로 세는 커밋은 이 이메일 author 만(2026-10-04 오너 결정).
# 「프로젝트 dev」 명의(<계정>@ 등)는 Claude 세션이 낸 커밋이라 세지 않는다 — 이름이 같아도
# 계정이 여럿 섞인다(<계정>@·<계정>@·<계정>@). 이름 첫 단어로 묶으면 이 구분이 사라진다.

DIFF_PATHS = ["lib", "src", "test", "scripts", "tools"]


WSL_SHARE = "//wsl$/Ubuntu/home/<사용자>/"
_wsl_down = False


def _git_bash():
    """Windows Git 에 딸린 bash. PATH 의 bash 는 System32 의 WSL bash 일 수 있어 쓰지 않는다."""
    # git.exe 는 설치에 따라 cmd\ 또는 mingw64\bin\ 아래 — 위로 올라가며 bin\bash.exe 를 찾는다
    git = shutil.which("git")
    for up in (Path(git).resolve().parents if git else []):
        if (up / "bin" / "bash.exe").exists():
            return str(up / "bin" / "bash.exe")
    return None


def _via_share(cmd, repo):
    """WSL 을 거치지 않고 Windows git 으로 \\\\wsl$ 너머의 레포를 읽는다.
    worktree 는 .git 파일이 리눅스 경로를 가리켜 못 열지만, 클론들이 저장소를 함께 써서
    본 레포의 --all 에 다 잡힌다."""
    bash = _git_bash()
    if not bash:
        sys.exit("WSL 연결 실패 + Git Bash 없음 — 재료를 만들지 않음.")
    # 이미 //wsl$/Ubuntu/home/<사용자>/ 인 경로(clones() 결과)의 ${HOME}/ 는 다시 바꾸지 않는다
    to_share = lambda s: re.sub(r"(?<!/Ubuntu)${HOME}/", WSL_SHARE, s).replace("~/", WSL_SHARE)
    line = f"cd '{to_share(repo)}' && {cmd}" if repo else to_share(cmd)
    env = dict(os.environ, GIT_CONFIG_COUNT="1",
               GIT_CONFIG_KEY_0="safe.directory", GIT_CONFIG_VALUE_0="*")
    return subprocess.run([bash, "-c", line], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def sh(cmd, repo=None):
    """repo 를 주면 그 폴더에서, 안 주면 홈에서 실행한다."""
    global _wsl_down
    r = None
    if not _wsl_down:
        r = subprocess.run(["wsl.exe", "-e", "bash", "-lc",
                            f"cd {repo} && {cmd}" if repo else cmd],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        # wsl.exe 자체가 못 붙으면 -1(0xFFFFFFFF) 에 UTF-16 안내문만 온다. 빈 출력을 그대로 넘기면
        # 「그날 커밋 0건」 재료가 된다(2026-10-03 실측: 10-01·10-02 가 214·88건인데 0건으로 나옴).
        # Ubuntu 가 Running 이고 \\wsl$ 도 열리는데 새 연결만 시간 초과(0x8007274c)인 때가 있다.
        if r.returncode in (-1, 0xFFFFFFFF):
            _wsl_down = True
            sys.stderr.write("[warn] WSL 연결 실패 — 이후 git 은 Windows git 으로 \\\\wsl$ 경로를 읽는다\n")
    if _wsl_down:
        r = _via_share(cmd, repo)
    if r.returncode:
        sys.stderr.write(f"[warn] {cmd}\n{r.stderr[:400]}\n")
    return r.stdout


def wsl(cmd):
    return sh(cmd, REPO)


def clones():
    """~/work 아래 git 레포 전부."""
    out = sh(f"ls -d {WORK}/*/.git 2>/dev/null")
    return [l.strip()[:-5] for l in out.splitlines() if l.strip().endswith("/.git")]


def day_lines(repo, date, ref="--all"):
    """그날 커밋 (author 시각 기준, 새것부터). ref 를 안 주면 모든 ref."""
    out = sh(f"git log {ref} --format='%h %ad %ae %s' --date=format:'%Y-%m-%d %H:%M'", repo)
    day = [l for l in out.splitlines() if re.match(rf"^\S+ {re.escape(date)} ", l)]
    return sorted(day, key=lambda l: l.split()[1:3], reverse=True)


def pick_repo(date):
    """그날 커밋이 가장 많은 클론. 없으면 (None, [])."""
    best = (0, None, [])
    for r in clones():
        day = day_lines(r, date)
        if len(day) > best[0]:
            best = (len(day), r, day)
    return best[1], best[2]


def start_point(date):
    """당일 범위 (첫 커밋의 부모, 마지막 커밋). author 시각으로 찾는다 — commit 시각은
    리베이스가 다시 찍는다. 끝을 HEAD 로 두면 소급 실행 시 그 뒤 날짜까지 딸려 온다."""
    global REPO
    repo, day_all = pick_repo(date)
    if not repo:
        return None, None, [], None, []
    REPO = repo
    if not day_all:
        return None, None, [], repo, []

    # 브랜치가 여럿이라 HEAD 만 보면 놓친다. 당일 마지막 커밋을 담은 ref 중
    # 그날 커밋을 가장 많이 담은 것을 고른다.
    newest = day_all[0].split()[0]
    refs = sh(f"git for-each-ref --contains {newest} "
              f"--format='%(refname:short)' refs/heads refs/remotes", repo).split()
    best = (len(day_all), "--all", day_all)
    for ref in refs:
        day_ref = day_lines(repo, date, ref)
        if len(day_ref) > best[0] or (len(day_ref) == best[0] and best[1] == "--all"):
            best = (len(day_ref), ref, day_ref)
    day = best[2]

    first, last = day[-1].split()[0], day[0].split()[0]
    parent = sh(f"git rev-parse {first}^", repo).strip()
    picked = {l.split()[0] for l in day}
    missing = [l for l in day_all if l.split()[0] not in picked]
    return (parent or None), last, day, repo, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--refresh", action="store_true",
                    help="지난 날짜라도 보관본을 무시하고 다시 캔다")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    sp, last, day, repo, missing = start_point(a.date)
    rng = f"{sp}..{last}" if sp else None

    # 축은 다이제스트다. 커밋 0건인 날에도 재료를 만든다 — 커밋 없이 대화로만
    # 진행한 날이 실제로 있고(2026-09-01 실측), 그날 일과는 전사에만 남는다.
    files = {}
    if rng:
        files = {
            "git-log.txt":     f"git log {rng} --format='%h %ad %s%n%b' --date=format:'%m-%d %H:%M'",
            "git-stat.txt":    f"git log {rng} --stat --format='%h %s'",
            "git-deleted.txt": f"git log {rng} --diff-filter=D --name-only --format='%h %s'",
            "git-diff.patch":  f"git diff {rng} -- "
                               + " ".join(f"'{p}/**'" for p in DIFF_PATHS),
        }
        for name, cmd in files.items():
            (out / name).write_text(wsl(cmd), encoding="utf-8")
        # 범위(parent..last)는 한 줄기만 훑는다 — 가지 위 커밋과 고른 ref 밖 커밋이
        # 조용히 빠진다(2026-09-09 실측: Codex watcher 7건이 README 목록엔 있는데
        # git-log.txt 본문엔 없었다). 빠진 것을 찾아 본문째 붙인다.
        logged = (out / "git-log.txt").read_text(encoding="utf-8", errors="replace")
        gap = [l for l in day + missing if l.split()[0] not in logged]
        if gap:
            hashes = " ".join(l.split()[0] for l in gap)
            extra = wsl(f"git log --no-walk {hashes} --format='%h %ad %s%n%b' "
                        f"--date=format:'%m-%d %H:%M'")
            stat = wsl(f"git log --no-walk {hashes} --stat --format='%h %s'")
            with (out / "git-log.txt").open("a", encoding="utf-8") as f:
                f.write(f"\n\n### 범위 밖의 당일 커밋 {len(gap)}건 — 가지 위 또는 다른 ref\n{extra}")
            with (out / "git-stat.txt").open("a", encoding="utf-8") as f:
                f.write(f"\n\n### 범위 밖의 당일 커밋 {len(gap)}건\n{stat}")
        missing = gap

    digest = out / "digest.md"
    if digest_archive.reuse(a.date, "parser", digest, a.refresh):
        kept, how = digest_archive.path_for(a.date, "parser"), "보관본 재사용"
    else:
        subprocess.run([sys.executable, str(Path(__file__).with_name("mine_transcript.py")),
                        "--date", a.date, "--projects-root", "wsl", "--projects-root", "win",
                        "--tag-source", "--out", str(digest)], check=False)
        kept, how = digest_archive.keep(a.date, "parser", digest, a.refresh)

    # 작업 기록(역할 세션 훅이 남긴 의도·커밋·푸시·실수) — 있으면 축, 전사는 보조(2026-09-29 결정)
    wl = Path.home() / ".claude" / "zloop" / "state" / "days" / f"{a.date}.jsonl"
    if not wl.exists():  # Windows 세션에서 돌 때 — 기록은 WSL 홈에 있음
        wl = Path(r"\\wsl$\Ubuntu\home\zloop\.claude\zloop\state\days") / f"{a.date}.jsonl"
    wl_n = 0
    if wl.exists():
        keep = []
        for ln in wl.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                j = json.loads(ln)
            except Exception:
                continue
            k = j.get("kind")
            if k in ("intent", "commit", "push", "mistake", "claim", "ask") or (k == "guard" and j.get("decision") == "deny"):
                t = str(j.get("ts", ""))[11:16]
                body = j.get("text") or j.get("subject") or j.get("what") or ""
                keep.append(f"{t} [{j.get('role') or '-'}] {k}: {' / '.join(str(body).split())[:300]}")
        wl_n = len(keep)
        (out / "worklog.md").write_text(f"# {a.date} 작업 기록(zloop)\n\n" + "\n".join(keep) + "\n", encoding="utf-8")
        files = list(files) + ["worklog.md"]

    lines = [f"# {a.date} 재료", "",
             ("**축은 `worklog.md` 다**(의도·커밋·푸시·실수, 세션이 그 자리에서 남긴 기록). `digest.md` 는 보조 — 전사 요약은 길고 알림이 섞인다."
              if wl_n else "**축은 `digest.md` 다.** git 은 뒷받침이다 — 커밋이 0건인 날에도 일과는 있다."), ""]
    if rng:
        authors = {}
        for l in day:
            authors[l.split()[3]] = authors.get(l.split()[3], 0) + 1
        zloop_n = sum(v for k, v in authors.items() if k in OWNER_EMAILS)
        lines += [f"- 레포 `{repo}`",
                  f"- 범위 `{rng}` — 시작점은 당일 첫 커밋의 부모, 끝은 당일 마지막 커밋",
                  f"- 당일 커밋 {len(day)}건 (author 시각 기준) — "
                  + ", ".join(f"{k} {v}건" for k, v in sorted(authors.items(), key=lambda x: -x[1])),
                  f"- ★**zloop 커밋 = {', '.join(sorted(OWNER_EMAILS))} 만 — {zloop_n}건.** 나머지는 그날 성과로 적지 않는다.",
                  "  `프로젝트 dev` 명의(<계정>@ 등)도 남의 커밋과 같이 뺀다 — 맥락으로만 쓴다.", ""]
        if missing:
            lines += [f"- ⚠ 범위 밖 커밋 {len(missing)}건 — `git-log.txt`·`git-stat.txt` 끝에 붙여둠", ""]
        lines += ["```"] + day[::-1] + ["```", ""]
    else:
        lines += [f"- 훑은 클론: {', '.join(clones()) or '(없음)'}",
                  "- **당일 커밋 0건** — git 재료 없음. 일과는 `digest.md` 에서 뽑는다.",
                  "  커밋이 없다는 것이 일이 없었다는 뜻은 아니다.", ""]
    lines += ["## 파일", ""]
    for n in list(files) + ["digest.md"]:
        f = out / n
        lines.append(f"- `{n}` — {f.stat().st_size:,} bytes" if f.exists() else f"- `{n}` — 부재")
    lines += ["", "재료는 여기까지다. git 을 다시 돌리거나 원본 트랜스크립트를 열지 않는다."]
    (out / "00-README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"재료 폴더: {out}")
    print(f"{repo} · 범위 {rng} · 커밋 {len(day)}건" if rng else "커밋 0건 — 다이제스트만")
    print(f"전사 {how}: {kept}" if kept else f"전사: {how}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
