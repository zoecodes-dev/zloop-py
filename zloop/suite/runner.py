"""`zloop suite` — 사본·줄·예산·기준 대조·흔들림."""
import argparse
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from ..core import worklog
from ..pc import heavy
from . import config as settings_file
from . import ledger, scope

BIG = 400
BAD = ("fail", "timeout")
NEWISH = ("새 실패", "새 파일 실패", "기준 못 봄", "이름 못 맞댐")
load = settings_file.load


def make_copy(repo, sha, folder, config):
    """sha 의 사본. 무시 파일 중 설정한 것만 따라감."""
    scope.git(folder.parent, "clone", "-q", "--shared", "--no-checkout", str(Path(repo).resolve()), str(folder))
    scope.git(folder, "-c", "advice.detachedHead=false", "checkout", "-q", "--detach", sha)
    scope.git(folder, "remote", "set-url", "origin", "/nonexistent/zloop-suite-copy")
    for name in [*config["link"], *config["copy"]]:
        source, target = Path(repo, name), folder / name
        if not source.exists() or target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if name in config["link"]:
            target.symlink_to(source.resolve(), target_is_directory=source.is_dir())
        elif source.is_dir():
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target)


def run_file(copy, name, config, env, timeout):
    """파일 하나. 띄운 프로세스 묶음째 끝냄."""
    # shortcut: 새 세션으로 빠져나간 손자는 못 죽임 — 필요하면 환경 표식 청소를 더함
    command = [part.replace("{file}", name) for part in config["run"]]
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="zs-") as tmp, tempfile.TemporaryFile() as out:
        try:
            child = subprocess.Popen(command, cwd=copy, env={**env, "TMPDIR": tmp}, stdout=out, stderr=subprocess.STDOUT,
                                     start_new_session=True)
        except OSError as e:
            return {"status": "fail", "exit": 127, "ms": 0, "fails": [], "tail": f"실행 실패: {e}"}
        try:
            code = child.wait(timeout)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL) if os.name == "posix" else child.kill()
            except ProcessLookupError:
                pass
            child.wait()
        out.seek(0)
        text = out.read()[-(4 << 20):].decode("utf-8", "replace")
    status = "timeout" if code is None else "pass" if code == 0 else "fail"
    fails = list(dict.fromkeys(re.findall(config["fail_pattern"], text))) if status != "pass" else []
    return {"status": status, "exit": code, "ms": int((time.monotonic() - started) * 1000), "fails": fails,
            "tail": "" if status == "pass" else worklog.mask_lines(text[-2000:])}


def run_suite(repo, sha, config, files, jobs=None, budget=None, timeout=None, rerun_fail=False, fresh=False):
    started = time.monotonic()
    budget = config["budget"] if budget is None else budget
    timeout = timeout or config["timeout"]
    sha = scope.git(repo, "rev-parse", f"{sha}^{{commit}}").strip()
    tree = scope.git(repo, "rev-parse", f"{sha}^{{tree}}").strip()
    env = settings_file.base_env(config)
    fp = ledger.fingerprint(config, env)
    results, todo = {}, []
    for name in dict.fromkeys(files):
        if scope.listed(name, config["never"]):
            results[name] = {"file": name, "status": "never", "from": "list"}
            continue
        old = None if fresh or scope.listed(name, config["nocache"]) else ledger.get(tree, fp, name)
        if old and not old.get("flaky") and not (rerun_fail and old["status"] != "pass"):
            results[name] = {**old, "from": "ledger"}
        else:
            todo.append(name)
    left = []
    if todo:
        solo = [f for f in todo if scope.listed(f, config["solo"])]
        parallel = [f for f in todo if f not in solo]
        held = heavy.acquire(max(1, min(jobs or config["jobs"], len(parallel) or 1)), f"suite {sha[:8]}", at_least=1)
        try:
            with tempfile.TemporaryDirectory(prefix="zs-copy-") as base:
                left = _lanes(repo, sha, tree, fp, config, env, parallel, solo, max(1, len(held)), Path(base), results,
                              started + budget, timeout)
        finally:
            heavy.release(held)
    order = [results.get(f) or {"file": f, "status": "left", "from": "none"} for f in dict.fromkeys(files)]
    return {"sha": sha, "tree": tree, "fp": fp, "results": order, "left": left, "seconds": int(time.monotonic() - started)}


def _lanes(repo, sha, tree, fp, config, env, parallel, solo, count, base, results, deadline, timeout):
    """줄마다 사본 하나. 남은 파일을 돌려줌."""
    copies = [base / f"c{i}" for i in range(min(count, max(1, len(parallel))))]
    for copy in copies:
        make_copy(repo, sha, copy, config)
    waiting, left, errors = queue.Queue(), [], []
    for name in parallel:
        waiting.put(name)

    def one(copy, name):
        record = {"file": name, "sha": sha, **run_file(copy, name, config, env, timeout)}
        old = ledger.get(tree, fp, name)
        record["flaky"] = bool(old and old["status"] != record["status"])
        if not scope.listed(name, config["nocache"]):
            ledger.put(tree, fp, record)
        results[name] = {**record, "from": "run"}
        print(f"{'✓' if record['status'] == 'pass' else '✗'} {name} {record['ms'] / 1000:.1f}s", file=sys.stderr)

    def lane(copy):
        try:
            while time.monotonic() < deadline:
                try:
                    one(copy, waiting.get_nowait())
                except queue.Empty:
                    return
        except Exception as e:  # 줄이 조용히 죽으면 남은 것이 통과로 보임
            errors.append(e)

    threads = [threading.Thread(target=lane, args=(copy,)) for copy in copies]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]
    while not waiting.empty():
        left.append(waiting.get())
    for name in solo:
        if time.monotonic() < deadline:
            one(copies[0], name)
        else:
            left.append(name)
    return left


def compare(repo, base, result, config, **kw):
    """실패를 기준 커밋과 맞대 새 것·있던 것으로 가름. 기준은 장부의 낡은 관측을 안 믿고 새로 돌림."""
    bad = [r for r in result["results"] if r["status"] in BAD]
    there = set(scope.files_at(repo, base))
    rerun = run_suite(repo, base, config, [r["file"] for r in bad if r["file"] in there], fresh=True, **kw)
    before = {r["file"]: r for r in rerun["results"]}
    for r in bad:
        old = before.get(r["file"])
        if r["file"] not in there:
            r["vs"] = "새 파일 실패"
        elif old["status"] == "pass":
            r["vs"] = "새 실패"
        elif old["status"] not in BAD:
            r["vs"] = "기준 못 봄"
        elif new := [n for n in r["fails"] if n not in old["fails"]]:
            r["vs"], r["new_tests"] = "새 실패", new
        elif not r["fails"] and old["fails"]:
            r["vs"] = "이름 못 맞댐"
        else:
            r["vs"] = "기존 실패"
    result["baseline"] = base
    result["left"] += [f"{f} (기준)" for f in rerun["left"]]


def exit_code(result):
    """3 = 남음(같은 명령 다시), 1 = (새) 실패."""
    if result["left"]:
        return 3
    bad = [r for r in result["results"] if r["status"] in BAD]
    return 1 if any(not result.get("baseline") or r.get("vs") in NEWISH for r in bad) else 0


def render(result, command):
    rows = result["results"]
    count = lambda s: sum(r["status"] == s for r in rows)
    out = [f"# 스위트 {result['sha'][:9]} (tree {result['tree'][:8]} · env {result['fp'][:8]})", "",
           f"- 파일 {len(rows)} · pass {count('pass')} · fail {count('fail')} · 시간 넘김 {count('timeout')} · 안 돌림 {count('never')}"
           f" · 남음 {len(result['left'])} · {result['seconds']}초"]
    if result.get("baseline"):
        new = sum(r.get("vs") in NEWISH for r in rows)
        out.append(f"- 기준 {result['baseline'][:9]} 대조: 새 실패 {new} · 기존 실패 {sum(r.get('vs') == '기존 실패' for r in rows)}")
    out += [f"- 재현: `{command}`", "", "## fail·시간 넘김"]
    for r in (r for r in rows if r["status"] in BAD):
        out.append(f"- {f'[{r[chr(118) + chr(115)]}] ' if r.get('vs') else ''}{r['file']} — {r['status']} exit {r.get('exit')}")
        out += [f"  - {n}" for n in (r.get("new_tests") or r.get("fails") or [])[:20]]
    if result["left"]:
        out += ["", "## 남음(예산 넘김 — 같은 명령 다시)", *(f"- {f}" for f in result["left"])]
    return "\n".join(out) + "\n"


def write_result(result, command):
    folder = ledger.root() / "results"
    folder.mkdir(parents=True, exist_ok=True)
    stem = folder / f"{result['tree'][:8]}_{result['fp'][:8]}_{time.strftime('%Y%m%d%H%M%S')}"
    worklog.write_atomic(stem.with_suffix(".md"), render(result, command))
    worklog.write_atomic(stem.with_suffix(".json"), json.dumps(result, ensure_ascii=False, indent=1))
    return stem.with_suffix(".md")


def parser():
    ap = argparse.ArgumentParser(prog="zloop suite", description="시험 묶음. 예산을 넘기면 exit 3 — 같은 명령을 다시")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--sha", default="HEAD")
    ap.add_argument("--config", help="설정 toml(기본 <저장소>/.zloop-suite.toml)")
    what = ap.add_argument_group("무엇을")
    what.add_argument("--all", action="store_true")
    what.add_argument("--files", nargs="+", default=[])
    what.add_argument("--list", help="시험 목록 파일")
    what.add_argument("--touched", metavar="기점", help="바뀐 파일의 소비자 시험도")
    what.add_argument("--single", metavar="시험", help="흔들림 가르기 — 장부 안 읽고 N 번")
    ap.add_argument("--times", type=int, default=5)
    ap.add_argument("--baseline", metavar="기준", help="새 실패만 종료 코드에")
    ap.add_argument("-j", dest="jobs", type=int)
    ap.add_argument("--budget", type=int, help="초")
    ap.add_argument("--timeout", type=int, help="파일 하나 초")
    ap.add_argument("--rerun-fail", action="store_true")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--big", action="store_true", help=f"{BIG} 파일 넘는 판을 일부러")
    return ap


def main(argv):
    a = parser().parse_args(argv)
    repo = scope.git(a.repo, "rev-parse", "--show-toplevel").strip()
    sha = scope.git(repo, "rev-parse", f"{a.sha}^{{commit}}").strip()
    config = load(repo, a.config)
    command = "zloop suite " + " ".join(argv)
    kw = {"jobs": a.jobs, "timeout": a.timeout}
    if a.single:
        runs = [run_suite(repo, sha, config, [a.single], fresh=True, budget=a.budget, **kw) for _ in range(max(2, a.times))]
        rows = [x["results"][0] for x in runs]
        count = lambda s: sum(r["status"] == s for r in rows)
        print(f"SINGLE {a.single} {len(rows)}회 pass {count('pass')} · fail {count('fail')} · 시간 넘김 {count('timeout')}"
              f" · 남음 {count('left')}")
        return 1 if count("fail") + count("timeout") else 3 if count("left") else 0
    files = list(a.files)
    if a.list:
        lines = Path(a.list).read_text(encoding="utf-8").split("\n")
        files += [x.strip() for x in lines if x.strip() and not x.startswith("#")]
    if a.all:
        files += scope.all_tests(repo, sha, config)
    if a.touched:
        files += scope.touched_tests(repo, a.touched, sha, config)
    there = set(scope.files_at(repo, sha))
    missing = [f for f in files if f not in there]
    files = [f for f in dict.fromkeys(files) if f in there]
    if not files:
        raise ValueError(f"돌릴 시험 0{f' — 판에 없음: {chr(32).join(missing[:5])}' if missing else ''}")
    if len(files) > BIG and not a.big:
        raise ValueError(f"시험 {len(files)} 파일 — {BIG} 넘어 시작 안 함. 좁히거나 --big")
    started = time.monotonic()
    budget = config["budget"] if a.budget is None else a.budget
    result = run_suite(repo, sha, config, files, budget=budget, rerun_fail=a.rerun_fail, fresh=a.fresh, **kw)
    if a.baseline:
        base = scope.git(repo, "rev-parse", f"{a.baseline}^{{commit}}").strip()
        compare(repo, base, result, config, budget=max(1, budget - int(time.monotonic() - started)), **kw)
    result["missing"] = missing
    path = write_result(result, command)
    code = exit_code(result)
    n = lambda s: sum(r["status"] == s for r in result["results"])
    print(f"SUITE sha={sha[:9]} 파일={len(files)} pass={n('pass')} fail={n('fail')} 시간넘김={n('timeout')} 남음={len(result['left'])} → {path}")
    if a.baseline:
        new = sum(r.get("vs") in NEWISH for r in result["results"])
        print(f"  새 실패 {new} · 기존 실패 {sum(r.get('vs') == '기존 실패' for r in result['results'])}")
    if code == 3:
        print(f"  exit 3 — 예산 넘겨 남은 {len(result['left'])} — 같은 명령 다시")
    return code
