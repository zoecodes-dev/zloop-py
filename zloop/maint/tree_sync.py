"""역할의 상시 작업 트리(떨어진 HEAD)를 기본 가지 끝으로 옮김. 잃을 것이 있으면 그대로."""
import os
import subprocess
from pathlib import Path

from ..core import config, paths, worklog
from ..suite import scope
from . import procs

RESTART = ["CLAUDE.md", ".claude/rules", ".claude/settings.json"]


def _ok(tree, *args):
    return subprocess.run(["git", "-C", str(tree), *args], capture_output=True).returncode == 0


def _count(tree, *args):
    return int(scope.git(tree, "rev-list", "--count", *args).strip())


def keep_name(tree, day):
    """어느 가지에도 없는 커밋에 이름을 붙임. 붙였으면 그 이름."""
    if _ok(tree, "symbolic-ref", "-q", "HEAD") or not _count(tree, "HEAD", "--not", "--remotes", "--branches"):
        return None
    name = f"keep/{Path(tree).name}-{day}"
    if not _ok(tree, "rev-parse", "--verify", "-q", f"refs/heads/{name}"):
        scope.git(tree, "branch", name, "HEAD")
    return name


def _blocked(tree, trunk, busy):
    branch = scope.git(tree, "symbolic-ref", "-q", "--short", "HEAD", check=False).strip()
    if branch:
        return f"가지 위({branch}) — 떨어진 HEAD 만 옮김"
    gitdir = Path(scope.git(tree, "rev-parse", "--absolute-git-dir").strip())
    if lock := next((n for n in ("index.lock", "HEAD.lock") if (gitdir / n).exists()), None):
        return f"git 잠금 파일 있음({lock})"
    if dirty := scope.git(tree, "status", "--porcelain", "--untracked-files=no").splitlines():
        return f"더러움 {len(dirty)}"
    if not _ok(tree, "merge-base", "--is-ancestor", "HEAD", trunk):
        return f"{trunk} 쪽 이동이 아님 — 한 번 손으로 전환"
    added = scope.git(tree, "diff", "--name-only", "--diff-filter=A", "HEAD", trunk).splitlines()
    if clash := [f for f in added if Path(tree, f).exists()]:
        return f"새로 추적될 경로에 로컬 파일 {len(clash)}"
    if pid := procs.inside(tree, busy):
        return f"도는 작업 있음(pid {pid})"
    return None


def sync(tree, trunk, busy, dry=False, day="x"):
    row = {"dir": str(tree)}
    if not Path(tree, ".git").exists():
        return {**row, "done": "그대로", "why": "트리 없음"}
    kept = None if dry else keep_name(tree, day)
    if why := _blocked(tree, trunk, busy):
        return {**row, "done": "그대로", "why": why + (f" — 이름 없는 커밋을 {kept} 로 남김" if kept else "")}
    behind = _count(tree, f"HEAD..{trunk}")
    if not behind:
        return {**row, "done": "이미 맞음"}
    if dry:
        return {**row, "done": "옮길 것(dry)", "why": f"{behind} 커밋"}
    changed = scope.git(tree, "diff", "--name-only", "HEAD", trunk, "--", *RESTART).split()
    scope.git(tree, "checkout", "-q", "--detach", trunk)
    return {**row, "done": f"옮김 {behind}", "why": f"규칙 파일 바뀜({' '.join(changed)}) — 세션 재시작" if changed else ""}


def standing(repo):
    """roles.toml 의 cwd 가운데 이 저장소의 덧 worktree."""
    listed = [line[9:] for line in scope.git(repo, "worktree", "list", "--porcelain").splitlines() if line.startswith("worktree ")]
    wanted = {os.path.realpath(os.path.expanduser(r["cwd"])) for r in config.roles().values() if r.get("cwd")}
    return [p for p in listed[1:] if os.path.realpath(p) in wanted]


def unpushed(repo):
    """원격에 없는 커밋이 있는 로컬 가지."""
    heads = scope.git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
    return [(b, n) for b in heads if (n := _count(repo, b, "--not", "--remotes"))]


def run(dry=False, fetch=True):
    places = config.places()
    if not places.get("repo"):
        print("트리 맞춤: places.toml 에 repo 가 없어 건너뜀")
        return
    repo = os.path.expanduser(places["repo"])
    trunk = places.get("trunk", "origin/main")
    day = worklog.kst_date()
    failed = ""
    if fetch and not dry and "/" in trunk:
        got = subprocess.run(["git", "-C", repo, "fetch", "-q", "--prune", trunk.split("/")[0]], capture_output=True,
                             text=True, timeout=300)
        failed = got.stderr.strip()[:200] if got.returncode else ""
    trees = standing(repo)
    busy = procs.cwds() if trees else []
    # 받기에 실패했으면 낡은 기준으로 옮기지 않음
    rows = [sync(t, trunk, busy, dry=dry or bool(failed), day=day.replace("-", "")) for t in trees]
    out = [f"# 트리 동기화 — {day}", ""]
    out += [f"- ⚠ 받기 실패 — {failed}"] if failed else []
    out += ["| 트리 | 결과 | 까닭 |", "|---|---|---|"]
    out += [f"| {Path(r['dir']).name} | {r['done']} | {r.get('why', '')} |" for r in rows]
    out += ["", "## 원격에 없는 커밋이 있는 가지", "", *([f"- {b} · {n}" for b, n in unpushed(repo)] or ["- 없음"])]
    text = "\n".join(out) + "\n"
    if not dry:
        folder = places.get("sangsi") or places.get("main")
        target = Path(folder).expanduser() / "트리_동기화.md" if folder else paths.state("트리_동기화.md")
        target.parent.mkdir(parents=True, exist_ok=True)
        worklog.write_atomic(target, text)
    print(text, end="")
