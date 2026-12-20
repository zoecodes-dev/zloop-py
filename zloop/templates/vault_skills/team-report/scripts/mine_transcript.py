"""WSL Claude Code 세션 트랜스크립트(.jsonl)에서 특정 날짜의 대화 다이제스트를 추출.

원본 jsonl은 수십 MB — 모델 컨텍스트에 직접 넣지 않고 이 스크립트의 다이제스트만 읽는다.
프로젝트 폴더명은 하드코딩하지 않는다: projects/*/*.jsonl 전수 스캔 후
cwd에 --repo-substr가 포함된 파일만 채택, 라인은 로컬(KST) 날짜로 선별.

사용:
  python mine_transcript.py --date 2026-08-24 [--out digest.md] [--include-commands]

출력: 시간순 다이제스트 (HH:MM 접두)
  OWNER:     사람이 친 말 (<=1500자)
  PEER:      다른 세션·서브에이전트가 보낸 말
  (NOTICE 하네스 알림은 머리에 수만 — 09-26·27 USER 줄의 절반이 알림이었음)
  ERROR:     is_error=true인 tool_result (<=400자)
  ASSISTANT: 어시스턴트 텍스트 (<=300자)
  CMD:       Bash tool_use 명령 (--include-commands 시, <=200자)
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_ROOT = r"\\wsl$\Ubuntu\home\zloop\.claude\projects"
WIN_ROOT = r"C:\Users\zloop\.claude\projects"

# 파이프라인 세션이 도는 작업 폴더. 한 곳이 아니다 — 같은 레포의 클론을 넷까지 띄워놓고
# 폴더마다 세션을 돌린다(my_repo · -run · -A · -obs). 2026-09-04 부터 일과가
# my-project 밖으로 옮겨갔고, 한 곳만 보던 탓에 09-04~09-09 재료가 반쪽이었다.
# `work/my-project-2` 는 접두사라 -run·-A·-obs 를 함께 잡는다.
REPO_SUBSTRS = ["work/my-project", "work/my-project-2"]
LIMITS = {"USER": 1500, "ERROR": 400, "ASSISTANT": 300, "CMD": 200}


def wsl_root():
    # \\wsl$ 는 절대경로 심볼릭 링크를 못 따라감(I/O 오류) — 2026-11-25 부터
    # ~/.claude/projects → ~/.claude-cli/projects 링크라 11-26 전사가 통째로 빠졌음.
    # 안 열리면 WSL 안에서 실제 경로를 받아 공유 경로로 바꿈
    if Path(DEFAULT_ROOT).exists():
        return DEFAULT_ROOT
    import subprocess
    try:
        r = subprocess.run(["wsl.exe", "-e", "readlink", "-f", "${HOME}/.claude/projects"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return DEFAULT_ROOT
    real = r.stdout.strip()
    if r.returncode != 0 or not real.startswith("/"):
        return DEFAULT_ROOT
    return r"\\wsl$\Ubuntu" + real.replace("/", "\\")


def long_path(p):
    # Windows 260자 한도: 스크래치 cwd 로 만든 프로젝트 폴더는 \\wsl$ 경로가 이를 넘어
    # glob 엔 나오고 stat·open 은 실패함 → 확장 경로(\\?\)로 바꿈
    s = str(p)
    if os.name != "nt" or len(s) < 240 or s.startswith("\\\\?\\"):
        return p
    return Path("\\\\?\\UNC\\" + s[2:] if s.startswith("\\\\") else "\\\\?\\" + s)


def parse_ts(ts):
    """ISO 타임스탬프(UTC 'Z' 포함)를 로컬 시각으로 변환."""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    except (ValueError, AttributeError):
        return None


def text_of(content):
    """message.content(str 또는 블록 리스트)에서 순수 텍스트만 모음."""
    if isinstance(content, str):
        return content
    parts = []
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
    return "\n".join(parts)


def user_kind(obj, text):
    """OWNER = 사람이 친 말 · PEER = 다른 세션·서브에이전트가 보낸 말 · NOTICE = 하네스 알림."""
    head = text.lstrip()[:60]
    origin = (obj.get("origin") or {}).get("kind")
    if head.startswith("<cross-session-message") or head.startswith("<agent-message") or origin in ("peer", "agent"):
        return "PEER"
    if (head.startswith("[SYSTEM NOTIFICATION") or head.startswith("<task-notification")
            or head.startswith("[Cross-session") or (origin is not None and origin != "human")):
        return "NOTICE"
    return "OWNER"


def is_meta_prompt(text):
    """슬래시 커맨드 실행 흔적 등 실제 프롬프트가 아닌 라인."""
    head = text.lstrip()[:60]
    return (
        head.startswith("<command-")
        or head.startswith("<local-command")
        or head.startswith("Caveat:")
        or head.startswith("[Request interrupted")
        or head.startswith("<system-reminder>")
    )


def clip(text, limit):
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " …"


def qualify(path, repo_substrs):
    """파일 안에 repo_substrs 중 하나를 cwd로 갖는 라인이 하나라도 있는가."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if any(sub in line for sub in repo_substrs):  # 빠른 사전 필터
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    cwd = str(obj.get("cwd", ""))
                    if any(sub in cwd for sub in repo_substrs):
                        return True
    except OSError:
        return False
    return False


def extract_entries(path, target_date, include_commands, tag=None):
    entries = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            ltype = obj.get("type")
            if ltype not in ("user", "assistant"):
                continue
            ts = parse_ts(obj.get("timestamp", ""))
            if ts is None or ts.date() != target_date:
                continue
            msg = obj.get("message") or {}
            content = msg.get("content")
            hhmm = ts.strftime("%H:%M") + (f" [{tag}]" if tag else "")

            if ltype == "user":
                blocks = content if isinstance(content, list) else []
                results = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_result"]
                if results:
                    for b in results:
                        if b.get("is_error"):
                            err = text_of(b.get("content"))
                            if err.strip():
                                entries.append((ts, f"{hhmm} ERROR: {clip(err, LIMITS['ERROR'])}"))
                else:
                    text = text_of(content)
                    if text.strip() and not is_meta_prompt(text):
                        # 사람 말(OWNER)·다른 세션/에이전트 말(PEER)·알림(NOTICE, 세기만) 가름
                        kind = user_kind(obj, text)
                        entries.append((ts, "NOTICE" if kind == "NOTICE" else f"{hhmm} {kind}: {clip(text, LIMITS['USER'])}"))
            else:  # assistant
                blocks = content if isinstance(content, list) else []
                for b in blocks:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and b.get("text", "").strip():
                        entries.append((ts, f"{hhmm} ASSISTANT: {clip(b['text'], LIMITS['ASSISTANT'])}"))
                    elif include_commands and b.get("type") == "tool_use" and b.get("name") == "Bash":
                        cmd = (b.get("input") or {}).get("command", "")
                        if cmd.strip():
                            entries.append((ts, f"{hhmm} CMD: {clip(cmd, LIMITS['CMD'])}"))
    return entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="YYYY-MM-DD (로컬 날짜)")
    ap.add_argument("--projects-root", action="append", default=None,
                    help="여러 번 줄 수 있다. 생략 시 WSL 홈만. 'win' 은 Windows 홈의 별칭")
    ap.add_argument("--repo-substr", action="append", default=None,
                    help="여러 번 줄 수 있다. 생략 시 REPO_SUBSTRS 전부. "
                         "cwd 에 이 문자열을 가진 줄이 하나라도 있는 세션 파일을 채택. "
                         "세션 안에서 cwd 는 레포 밖(예: ${HOME})일 때가 많아 "
                         "판정은 줄이 아니라 파일 단위로 한다")
    ap.add_argument("--invert", action="store_true",
                    help="--repo-substr 를 건드리는 세션을 채택 대신 배제한다 "
                         "(파이프라인 작업 뺀 나머지 대화를 뽑을 때)")
    ap.add_argument("--tag-source", action="store_true",
                    help="줄마다 어느 홈에서 온 것인지 표시")
    ap.add_argument("--out", default=None, help="다이제스트 저장 경로 (기본: 스크립트 폴더의 digest-<date>.md)")
    ap.add_argument("--include-commands", action="store_true")
    args = ap.parse_args()

    target_date = datetime.strptime(args.date, "%Y-%m-%d").date()
    include = args.repo_substr or REPO_SUBSTRS
    roots = []
    for spec in (args.projects_root or ["wsl"]):
        path = WIN_ROOT if spec == "win" else (wsl_root() if spec == "wsl" else spec)
        roots.append((Path(path), "볼트" if path == WIN_ROOT else "wsl"))
    alive = [(r, tag) for r, tag in roots if r.exists()]
    for r, _ in roots:
        if not r.exists():
            print(f"projects root 접근 불가(건너뜀): {r}", file=sys.stderr)
    if not alive:
        return 2

    # mtime이 대상 날짜 자정 이전인 파일은 그날 라인을 가질 수 없음
    cutoff = datetime.combine(target_date, datetime.min.time()).timestamp()
    candidates, qualified = [], []
    for root, tag in alive:
        for f in root.glob("*/*.jsonl"):
            f = long_path(f)
            if f.stat().st_mtime < cutoff:
                continue
            candidates.append(f)
            if include:
                touches = qualify(f, include)
                if touches == bool(args.invert):   # 채택 조건과 어긋나면 버린다
                    continue
            qualified.append((f, tag))

    entries = []
    for f, tag in qualified:
        entries.extend(extract_entries(f, target_date, args.include_commands,
                                       tag if args.tag_source else None))
    entries.sort(key=lambda e: e[0])
    notice_n = sum(1 for _, t in entries if t == "NOTICE")
    entries = [e for e in entries if e[1] != "NOTICE"]

    out_path = Path(args.out) if args.out else Path(__file__).resolve().parent / f"digest-{args.date}.md"
    header = (
        f"# 세션 다이제스트 {args.date}\n"
        f"# 원본: {', '.join(str(f) for f, _ in qualified) or '(해당 파일 없음)'}\n"
        f"# 줄 표식: OWNER = 사람 말 · PEER = 다른 세션·에이전트 말 · 알림(NOTICE) {notice_n}건은 뺌\n\n"
    )
    out_path.write_text(header + "\n\n".join(text for _, text in entries) + "\n", encoding="utf-8")
    print(f"digest: {out_path}")
    print(f"files scanned={len(candidates)} qualified={len(qualified)} entries={len(entries)}")
    return 0 if entries else 1


if __name__ == "__main__":
    sys.exit(main())
