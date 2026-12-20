"""시험 파일 찾기와 바뀐 파일의 소비자 시험(import 를 거꾸로 따라감 + 글로 가리키는 것)."""
import fnmatch
import posixpath
import re
import subprocess

IMPORTS = [r"""(?:require\(|from\s+|import\s+)['"](\.[^'"]+)['"]""",
           r"(?m)^\s*(?:from|import)\s+(\.*[A-Za-z_][\w.]*|\.+)"]
SUFFIXES = ["", ".js", ".ts", ".mjs", ".cjs", ".py", "/index.js", "/index.ts", "/__init__.py"]


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", *args], capture_output=True, text=True,
                       errors="replace")
    if check and r.returncode:
        raise ValueError(f"git {' '.join(args)}: {r.stderr.strip()[:300]}")
    return r.stdout


def worktrees(repo):
    """worktree 경로들 — 첫 줄이 본 트리."""
    return [x[9:] for x in git(repo, "worktree", "list", "--porcelain").splitlines() if x.startswith("worktree ")]


def read_blobs(repo, sha, names):
    """{이름: 글} — git 한 번으로."""
    got = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"], capture_output=True,
                         input="".join(f"{sha}:{n}\n" for n in names).encode(), check=True).stdout
    out, at = {}, 0
    for name in names:
        end = got.index(b"\n", at)
        head, at = got[at:end].split(), end + 1
        if head[-1] == b"missing":
            continue
        size = int(head[-1])
        out[name], at = got[at:at + size].decode("utf-8", "replace"), at + size + 1
    return out


def files_at(repo, sha):
    return git(repo, "ls-tree", "-r", "--name-only", sha).splitlines()


def is_test(path, config):
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(posixpath.basename(path), p) for p in config["tests"])


def listed(path, patterns):
    return any(path.startswith(p) if p.endswith("/") else path == p for p in patterns)


def all_tests(repo, sha, config):
    return [f for f in files_at(repo, sha) if is_test(f, config)]


def _resolve(ref, origin, known):
    folder = posixpath.dirname(origin)
    if "/" in ref:
        bases = [posixpath.normpath(posixpath.join(folder, ref))]
    elif origin.endswith(".py"):
        dots = len(ref) - len(ref.lstrip("."))
        tail = ref.lstrip(".").replace(".", "/")
        if dots:
            up = folder.split("/")[:len(folder.split("/")) - dots + 1] if folder else []
            bases = [posixpath.join(*up, tail) if tail else posixpath.join(*up, "__init__")] if up or tail else []
        else:
            bases = [posixpath.join(folder, tail), tail]
    else:
        bases = []
    return next((b + s for b in bases for s in SUFFIXES if b + s in known), None)


def touched_tests(repo, base, sha, config):
    """base..sha 에서 바뀐 파일을 (여러 걸음) 읽는 시험."""
    changed = set(git(repo, "diff", "--name-only", base, sha).splitlines())
    known = set(files_at(repo, sha))
    patterns = [re.compile(p) for p in config["imports"] or IMPORTS]
    users = {}
    texts = read_blobs(repo, sha, sorted(f for f in known if f.endswith((".py", ".js", ".ts", ".mjs", ".cjs", ".sh"))))
    for f, body in texts.items():
        for pattern in patterns:
            for ref in pattern.findall(body):
                if target := _resolve(ref, f, known):
                    users.setdefault(target, set()).add(f)
    seen, queue = set(changed), list(changed)
    while queue:
        for user in users.get(queue.pop(), ()):
            if user not in seen:
                seen.add(user)
                queue.append(user)
    mentions = {f for f, body in texts.items() if is_test(f, config) and any(c in body for c in changed)}
    return sorted(f for f in (seen | mentions) & known if is_test(f, config))
