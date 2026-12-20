"""덧 worktree·스크래치 목록과 지우기. 잃을 것이 있으면 거부."""
import os
import shutil
import time
from pathlib import Path

from ..core import config
from ..suite import scope
from . import procs

KEEP, STALE_DAYS, MAX_N = ".keep", 7, 30


def scratch_roots():
    root = config.places().get("scratch_root")
    return [Path(root).expanduser()] if root else []


def worktrees(repo):
    listed = [line[9:] for line in scope.git(repo, "worktree", "list", "--porcelain").splitlines() if line.startswith("worktree ")]
    return [Path(p).resolve() for p in listed]


def _scratch_of(path, roots):
    """path 가 <root>/scratch_<이름>/… 안이면 그 scratch_<이름> 폴더."""
    for root in map(Path.resolve, roots):
        if path.is_relative_to(root):
            parts = path.relative_to(root).parts
            if len(parts) > 1 and parts[0].startswith("scratch_"):
                return root / parts[0]
    return None


def why_not(path, repo=None, roots=None):
    """지우면 안 되는 까닭. 지워도 되면 ""."""
    path = Path(path).resolve()
    roots = scratch_roots() if roots is None else roots
    trees = worktrees(repo) if repo else []
    tree = path in trees[1:]
    if not path.is_dir() or not (tree or _scratch_of(path, roots)):
        return "목록에 없는 경로(덧 worktree 나 scratch_<이름>/ 안만)"
    if any((p / KEEP).exists() for p in [path, *path.parents]):
        return f"{KEEP} 표식"
    if any(t != path and t.is_relative_to(path) for t in trees):
        return "안에 worktree 가 있음"
    registered = [v for v in (*config.places().values(), *(r.get("cwd") for r in config.roles().values())) if isinstance(v, str)]
    if any(Path(os.path.expanduser(v)).resolve().is_relative_to(path) for v in registered if v.startswith(("/", "~"))):
        return "설정에 등록된 자리"
    if pid := procs.inside(path, procs.cwds()):
        return f"쓰는 프로세스 있음(pid {pid})"
    if tree:
        if dirty := scope.git(path, "status", "--porcelain").splitlines():
            return f"커밋 안 한 것 {len(dirty)}"
        if scope.git(path, "rev-list", "HEAD", "--not", "--branches", "--remotes", "--tags").strip():
            return "어느 가지에도 없는 커밋"
    elif any(path.rglob(".git")):
        return "안에 git 저장소가 있음"
    return ""


def remove(target, repo=None, roots=None):
    if why := why_not(target, repo, roots):
        print(f"{why} — 안 지움: {target}")
        return 2
    path = Path(target).resolve()
    if repo and path in worktrees(repo):
        scope.git(repo, "worktree", "remove", str(path))
    else:
        shutil.rmtree(path)
    print(f"지움: {path}")
    return 0


def _touched(path):
    return max((p.lstat().st_mtime for p in [path, *path.rglob("*")]), default=0)


def stale(roots=None, days=STALE_DAYS, repo=None):
    """한동안 안 손댄 스크래치 폴더 가운데 지워도 되는 것."""
    limit = time.time() - days * 86400
    roots = scratch_roots() if roots is None else roots
    found = [p for root in roots for p in Path(root).glob("scratch_*/*") if p.is_dir() and not p.is_symlink()]
    return [p for p in sorted(found) if _touched(p) < limit and not why_not(p, repo, roots)]


def run(rm=None, stale_only=False, yes=False):
    repo = config.places().get("repo")
    repo = os.path.expanduser(repo) if repo else None
    if rm:
        return remove(rm, repo)
    if stale_only:
        found = stale(repo=repo)
        for path in found[:MAX_N]:
            if yes:
                remove(str(path), repo)
            else:
                print(f"지울 것: {path}")
        print(f"안 손댄 스크래치 {len(found)}" + ("" if yes else " — 지우려면 --yes"))
        return 3 if len(found) > MAX_N else 0
    rows = [("worktree", p) for p in (worktrees(repo)[1:] if repo else [])]
    rows += [("스크래치", p) for root in scratch_roots() for p in sorted(root.glob("scratch_*/*"))]
    for kind, path in rows:
        print(f"{kind}\t{path}\t{why_not(path, repo) or '지울 수 있음'}")
    print(f"{len(rows)} 개 — 지우려면 --rm <경로>")
    return 0
