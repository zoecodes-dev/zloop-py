r"""옛 작업 회차 재료를 한 폴더에 모은다.

이 스크립트는 **상태와 조건**만 뽑는다 — 실행 여부, 스위치 등록, 안 생긴 산출물,
동결 SHA. **발견과 근거는 뽑지 못한다.** 그건 점검 세션이 쓴 `<날짜>-점검기록.md`
에서 온다. 기록이 없으면 멈춘다(상태만으로 쓴 덱은 진척 보고가 된다).

사용:
    python gather_check.py --out "<스크래치패드>\check-2026-09-01" --date 2026-09-01

산출(폴더 안):
    00-README.md   한눈에. 에이전트는 이것부터 읽는다
    items.md       항목 16개 상태 — 실행·스위치 등록·대상 파일
    missing.md     생겨야 하는데 없는 산출물 (검사기 침묵 후보)
    env.txt        동결 SHA·브랜치·도구
    ledger.md      점검대장 사본
    record.md      그 회차 점검기록 사본  ← 발견·근거의 원천

━━ 프로젝트에 맞춰 고치는 곳은 아래 설정부 하나뿐이다 ━━
"""
import argparse, json, re, shutil, subprocess, sys
from pathlib import Path

# ═══════════ 설정 ═══════════

REPO = "~/work/my-project"
AUDIT_DIR = Path.home() / "docs" / "옛 작업"
DEFAULTS_JSON = "config/defaults.json"

# 점검 항목. (번호, 이름, 대상 경로들, 산출 폴더) — 자기 프로젝트의 단계로 바꿔 씀
ITEMS = [
 ("1", "01 입력 읽기", ["src/load"],      "test/01_load"),
 ("2", "02 변환",      ["src/transform"], "test/02_transform"),
 ("3", "03 내보내기",  ["src/export"],    "test/03_export"),
]

# 생겨야 하는 산출물. **자라는 목록** — 항목을 볼 때마다 그 단계 것을 여기 추가한다.
# 없는 파일 = 그 검사기가 안 돌았을 후보. 있는 것을 세면 침묵한 검사기는 영원히 안 보인다.
EXPECTED = {
 "test/02_transform": ["schema_check.json"],
}

STAMPS = [".step_complete", ".step_running", ".step_failed"]

# ═══════════════════════════

def sh(cmd, timeout=300, quiet=False):
    """저장소에서 명령 하나. 실패해도 죽지 않는다."""
    try:
        r = subprocess.run(["wsl.exe", "-e", "bash", "-lc", f"cd {REPO} && {cmd}"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        sys.stderr.write(f"[warn] 시간 초과: {cmd}\n"); return ""
    # wsl.exe 자체가 못 붙은 것(-1)은 명령 실패가 아니다 — 빈 출력을 「없음」으로 읽지 않게 멈춘다.
    if r.returncode in (-1, 0xFFFFFFFF):
        sys.exit(f"WSL 연결 실패(rc={r.returncode}) — 재료를 만들지 않음.\n"
                 f"  명령: {cmd[:120]}\n  응답: {r.stdout.replace(chr(0), '')[:200]}")
    if r.returncode and not quiet:
        sys.stderr.write(f"[warn] {cmd}\n{r.stderr[:300]}\n")
    return r.stdout


def registered_flags():
    """domain_defaults.json 에 등록된 스위치 이름 집합."""
    raw = sh(f"cat {DEFAULTS_JSON}", quiet=True)
    try:
        d = json.loads(raw)
    except Exception:
        return set()
    keys = set((d.get("defaults") or {}).get("env") or {})
    for v in (d.get("domains") or {}).values():
        keys |= set(v.get("env") or {})
    return keys


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--date", required=True, help="회차 날짜 YYYY-MM-DD")
    a = ap.parse_args(argv)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

    # ── 조건: 동결 SHA·브랜치 ──────────────────────────────────
    sha    = sh("git rev-parse HEAD", quiet=True).strip()[:8]
    branch = sh("git rev-parse --abbrev-ref HEAD", quiet=True).strip()
    dirty  = sh("git status --porcelain | wc -l", quiet=True).strip()
    (out / "env.txt").write_text(
        f"동결 SHA : {sha}\n브랜치   : {branch}\n미커밋   : {dirty}건\n"
        f"기준     : origin/main_pipeline_v2\n", encoding="utf-8")

    # ── 항목별 상태 ────────────────────────────────────────────
    reg = registered_flags()
    rows = ["| # | 항목 | 실행 도장 | 스위치(등록/전체) | 미등록 스위치 |", "|---|---|---|---|---|"]
    for num, name, targets, outdir in ITEMS:
        stamp = "—"
        for s in STAMPS:
            if sh(f"test -e {outdir}/output/{s} && echo y", quiet=True).strip() == "y":
                stamp = s.lstrip("."); break
        paths = " ".join(targets)
        found = set(re.findall(r"APP_[A-Z0-9_]+",
                    sh(f"grep -rhoE 'APP_[A-Z0-9_]+' {paths} 2>/dev/null", quiet=True)))
        un = sorted(found - reg)
        rows.append(f"| {num} | {name} | {stamp} | {len(found & reg)}/{len(found)} | "
                    f"{', '.join(un[:4]) + (' …' if len(un) > 4 else '') if un else '—'} |")
    (out / "items.md").write_text("\n".join(rows) + "\n", encoding="utf-8")

    # ── 안 생긴 산출물 ─────────────────────────────────────────
    miss = ["# 생겨야 하는데 없는 산출물", "",
            "없는 파일 = 그 검사기가 안 돌았을 **후보**다. 발견이 아니다 — 열어서 확인해야 한다.", ""]
    for d, names in EXPECTED.items():
        for n in names:
            hit = sh(f"find {d} -name {n} 2>/dev/null | head -1", quiet=True).strip()
            miss.append(f"- {'있음  ' if hit else '★없음 '} `{d}/…/{n}`")
    (out / "missing.md").write_text("\n".join(miss) + "\n", encoding="utf-8")

    # ── 대장·기록 복사 ─────────────────────────────────────────
    ledger = AUDIT_DIR / "점검대장.md"
    record = AUDIT_DIR / f"{a.date}-점검기록.md"
    if ledger.exists():
        shutil.copy(ledger, out / "ledger.md")
    if record.exists():
        shutil.copy(record, out / "record.md")

    # ── 00-README ──────────────────────────────────────────────
    r = [f"# 점검 회차 재료 — {a.date}", "",
         f"- 동결 SHA `{sha}` · 브랜치 `{branch}` · 미커밋 {dirty}건",
         f"- 대장: {'ledger.md' if ledger.exists() else '**없음**'}",
         f"- 점검기록: {'record.md' if record.exists() else '**없음 — 멈춘다**'}", "",
         "## 읽는 법", "",
         "- **발견과 근거는 `record.md` 에만 있다.** 이 스크립트는 상태만 뽑는다",
         "- `items.md` 의 숫자는 **후보**다. 열어서 확인한 것만 발견으로 쓴다",
         "- `missing.md` 의 ★없음도 후보다 — 안 돈 것인지 원래 안 만드는 것인지 확인이 필요하다",
         "- 누적은 `ledger.md` 가 갖는다. 지난 회차 덱을 읽지 않는다", ""]
    (out / "00-README.md").write_text("\n".join(r) + "\n", encoding="utf-8")

    print(f"재료 폴더: {out}")
    print(f"  동결 SHA {sha} · 브랜치 {branch}")
    if not record.exists():
        print(f"[중단] 점검기록이 없다: {record}")
        print("       상태만으로 쓴 덱은 진척 보고가 된다. 기록을 먼저 쓴다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
