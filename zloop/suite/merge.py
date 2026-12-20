"""머지 전 묶음: 기본 가지 위에 주제 가지를 차례로 합친 한 커밋에서 소비자 시험."""
import argparse
import re
import subprocess

from . import runner, scope

TOPIC = re.compile(r"(feat|fix|refactor|chore|docs|test)/\d+-\S+")


def plan(repo, remote, base, only=None):
    refs = scope.git(repo, "for-each-ref", "--format=%(refname:short)", f"refs/remotes/{remote}").split()
    names = only or sorted(n for n in (r.removeprefix(f"{remote}/") for r in refs) if TOPIC.fullmatch(n))
    main = scope.git(repo, "rev-parse", f"{remote}/{base}").strip()
    sha, inside, outside = main, [], []
    for branch in names:
        tip = scope.git(repo, "rev-parse", f"{remote}/{branch}").strip()
        if scope.git(repo, "rev-list", "--count", f"{main}..{tip}").strip() == "0":
            continue
        tree = scope.git(repo, "merge-tree", "--write-tree", sha, tip, check=False).split("\n")[0]
        clean = subprocess.run(["git", "-C", repo, "merge-tree", "--write-tree", sha, tip], capture_output=True).returncode == 0
        if not clean:
            outside.append({"branch": branch, "tip": tip})
            continue
        sha = scope.git(repo, "-c", "user.name=zloop", "-c", "user.email=zloop@localhost", "commit-tree", tree,
                        "-p", sha, "-p", tip, "-m", f"머지 전 묶음 + {branch}").strip()
        inside.append({"branch": branch, "tip": tip})
    return {"base": main, "sha": sha, "in": inside, "out": outside}


def main(argv):
    ap = argparse.ArgumentParser(prog="zloop suite-merge", description="머지 전 묶음 시험(--yes 없으면 계획만)")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--base", default="main")
    ap.add_argument("--only", help="가지,가지")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    repo = scope.git(a.repo, "rev-parse", "--show-toplevel").strip()
    scope.git(repo, "fetch", "-q", a.remote)
    made = plan(repo, a.remote, a.base, a.only.split(",") if a.only else None)
    print(f"머지 전 묶음 — {a.base} {made['base'][:10]} + 가지 {len(made['in'])} = {made['sha'][:10]}")
    for x in made["in"]:
        print(f"  든다 {x['branch']} {x['tip'][:10]}")
    for x in made["out"]:
        print(f"  뺌(충돌) {x['branch']} {x['tip'][:10]}")
    if not a.yes:
        print("돌리려면 --yes")
        return 0
    if not made["in"]:
        raise ValueError("묶을 가지 0")
    while True:
        code = runner.main(["--repo", repo, "--sha", made["sha"], "--touched", made["base"], "--baseline", made["base"],
                            "--rerun-fail", "--big"])
        if code != 3:
            return code
