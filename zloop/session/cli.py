"""`zloop session <명령>`."""
import json
import sys
from datetime import datetime

from ..core import worklog
from . import handoff, launch, status


def _since(text, default=None):
    if text is None:
        return default
    return datetime.fromisoformat(text).timestamp()


def run_launch(args):
    names = launch.always_on() if args.all else args.names
    if not names:
        sys.exit("사용: zloop session launch <역할…> | --all [--resume] [--tab]")
    if len(names) > 1 and not args.tab:
        sys.exit("여럿은 --tab 과 같이")
    for name in names:
        line = launch.line_for(name, args.cwd, args.resume)
        if args.tab:
            launch.open_tab(name, line)
            print(f"새 탭으로 띄움: {name}")
        else:
            print(line)


def run_tasks(args):
    path, added = launch.install_tasks()
    print(f"{path} · 더한 작업 {len(added)}")


def run_who(args):
    now = datetime.now(worklog.KST)
    for row in status.who(status.records(now), status.shells(), now):
        print(status.line(row))


def run_waiting(args):
    rows = status.waiting(datetime.now(worklog.KST))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
        return
    for x in rows:
        tool = f" · {x['tool']}" if x.get("tool") else ""
        print(f"{x.get('role')} · {x.get('kind')}{tool} · {x['min']}분째")


def run_handoff_check(args):
    rows = handoff.written(args.names, _since(args.since, handoff.today_start()))
    for x in rows:
        print(f"{'씀  ' if x['done'] else '안 씀'} {x['role']} · {x['file'] or '파일 없음'}")
    left = [x["role"] for x in rows if not x["done"]]
    print(f"안 쓴 역할 {len(left)}: {' · '.join(left)}" if left else "전원 씀")
    sys.exit(1 if left else 0)


def run_resume_plan(args):
    for role, text in handoff.resume_plan(args.names):
        print(f"{role}\t{text}")


def run_resume_check(args):
    moved = handoff.moved(args.names, _since(args.since))
    for role, ok in moved.items():
        print(f"{'움직임' if ok else '아직  '} {role}")
    left = [role for role, ok in moved.items() if not ok]
    print(f"아직 {len(left)}: {' · '.join(left)}" if left else "전원 움직임")
    sys.exit(1 if left else 0)


def register(sub):
    actions = sub.add_parser("session", help="역할 세션").add_subparsers(dest="action", required=True)

    def add(name, help_text, func, names=False):
        p = actions.add_parser(name, help=help_text)
        if names:
            p.add_argument("names", nargs="*", metavar="역할")
        p.set_defaults(func=func)
        return p

    l = add("launch", "역할 세션 띄우는 줄(--tab 이면 새 탭)", run_launch, names=True)
    l.add_argument("--all", action="store_true", help="on_demand 가 아닌 역할 모두")
    l.add_argument("--resume", action="store_true", help="마지막 대화를 이어 엶")
    l.add_argument("--tab", action="store_true")
    l.add_argument("--cwd")
    add("tasks", "VS Code 작업(~/.vscode/tasks.json)", run_tasks)
    add("who", "역할마다 마지막 활동·resume 가능", run_who)
    add("waiting", "입력을 기다리는 세션", run_waiting).add_argument("--json", action="store_true")
    add("handoff-check", "누가 인계서를 안 썼나", run_handoff_check, names=True).add_argument(
        "--since", help="ISO 시각(기본 오늘 0시 KST)")
    add("resume-plan", "역할마다 보낼 재개 글", run_resume_plan, names=True)
    add("resume-check", "다시 움직였나", run_resume_check, names=True).add_argument("--since", required=True)
