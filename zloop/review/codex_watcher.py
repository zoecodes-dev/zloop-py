#!/usr/bin/env python3
"""Watch a channel for stable Codex query files and process them serially."""

from __future__ import annotations

import argparse
import errno
import fcntl
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..core import config as settings, paths


STATE_VERSION = 1
QUERY_GLOB = "질의_codex_*.md"


@dataclass(frozen=True)
class FileObservation:
    path: Path
    digest: str
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class PendingQuery:
    path: Path
    digest: str


@dataclass(frozen=True)
class Config:
    channel: Path
    repo: Path
    agents: Path
    codex: Path
    prompt_path: Path
    schema_path: Path
    state_dir: Path
    poll_seconds: float = 5.0
    stable_polls: int = 2
    timeout_seconds: int = 3600

    @property
    def workspace(self) -> Path:
        return self.state_dir / "workspace"


@dataclass(frozen=True)
class RunResult:
    ok: bool
    response_path: Path | None = None
    error: str = ""


@dataclass(frozen=True)
class ProcessOutcome:
    event: str
    query: PendingQuery
    attempt: int = 0
    response_path: Path | None = None
    error: str = ""


class SingletonLock:
    def __init__(self, path: Path):
        self.path = path
        self.stream: Any = None

    def __enter__(self) -> "SingletonLock":
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.stream = self.path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.stream.close()
            self.stream = None
            raise
        self.stream.seek(0)
        self.stream.truncate()
        self.stream.write(f"{os.getpid()}\n")
        self.stream.flush()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        del exc_type, exc, traceback
        if self.stream is not None:
            fcntl.flock(self.stream.fileno(), fcntl.LOCK_UN)
            self.stream.close()
            self.stream = None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot_queries(channel: Path) -> dict[str, FileObservation]:
    observations: dict[str, FileObservation] = {}
    for path in sorted(channel.glob(QUERY_GLOB)):
        if path.is_symlink() or not path.is_file():
            continue
        resolved = path.resolve()
        stat = resolved.stat()
        observations[str(resolved)] = FileObservation(
            path=resolved,
            digest=sha256_file(resolved),
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
        )
    return observations


def build_prompt(
    template: str, query: PendingQuery, config: Config, scratch: Path | None = None
) -> str:
    return (
        template.rstrip()
        + "\n\nAUTOMATION INPUT\n"
        + f"QUERY_PATH={query.path}\n"
        + f"QUERY_SHA256={query.digest}\n"
        + f"CHANNEL_PATH={config.channel}\n"
        + f"REPOSITORY_PATH={config.repo}\n"
        + f"AGENTS_PATH={config.agents}\n"
        + (f"SCRATCH_DIR={scratch}\n" if scratch else "")
    )


def scratch_dir(query: PendingQuery) -> Path:
    # 질의마다 한 자리 — 끝나면 통째 지움(1020 /tmp 90%: 검토 사본을 아무도 안 지움)
    return Path(tempfile.gettempdir()) / f"codex-run-{query.digest[:16]}"


def build_codex_command(query: PendingQuery, run_dir: Path, config: Config) -> list[str]:
    del query
    return [
        str(config.codex),
        "exec",
        "--json",
        "--ephemeral",
        "--sandbox",
        "workspace-write",
        "--skip-git-repo-check",
        "--cd",
        str(config.workspace),
        "--add-dir",
        str(config.channel),
        "--output-schema",
        str(config.schema_path),
        "--output-last-message",
        str(run_dir / "result.json"),
        "-",
    ]


def validate_result(payload: dict[str, Any], query: PendingQuery, channel: Path) -> Path:
    if payload.get("status") != "succeeded":
        raise ValueError(payload.get("error") or "Codex reported failure")
    if payload.get("query_path") != str(query.path):
        raise ValueError("result query_path does not match")
    if payload.get("query_sha256") != query.digest:
        raise ValueError("result query_sha256 does not match")
    raw_response = payload.get("response_path")
    if not isinstance(raw_response, str) or not raw_response:
        raise ValueError("result response_path is missing")
    try:
        response = Path(raw_response).resolve(strict=True)
    except OSError as error:
        raise ValueError(f"response does not exist: {raw_response}") from error
    resolved_channel = channel.resolve(strict=True)
    if response.parent != resolved_channel:
        raise ValueError("response must be directly under the channel")
    if not response.name.startswith("회신_codex_") or response.suffix != ".md":
        raise ValueError("response filename is not allowed")
    if not response.is_file() or response.stat().st_size == 0:
        raise ValueError("response must be a non-empty regular file")
    return response


def _terminate_process_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except ProcessLookupError:
        return
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def _communicate(
    process: subprocess.Popen[str], prompt: str, timeout_seconds: int
) -> tuple[str | None, str | None]:
    try:
        process.communicate(input=prompt, timeout=timeout_seconds)
        return None, None
    except subprocess.TimeoutExpired:
        _terminate_process_group(process)
        return None, f"Codex timed out after {timeout_seconds} seconds"


def run_codex(query: PendingQuery, config: Config) -> RunResult:
    run_dir = config.state_dir / "runs" / query.digest
    run_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    config.workspace.mkdir(parents=True, exist_ok=True, mode=0o700)
    result_path = run_dir / "result.json"
    result_path.unlink(missing_ok=True)
    scratch = scratch_dir(query)
    scratch.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        return _run_codex(query, config, run_dir, result_path, scratch)
    finally:
        # 회신은 채널에 있어 무관 — 지우기 실패도 런은 그대로
        shutil.rmtree(scratch, ignore_errors=True)


def _run_codex(
    query: PendingQuery, config: Config, run_dir: Path, result_path: Path, scratch: Path
) -> RunResult:
    prompt = build_prompt(config.prompt_path.read_text(encoding="utf-8"), query, config, scratch)
    command = build_codex_command(query, run_dir, config)
    events_path = run_dir / "events.jsonl"
    stderr_path = run_dir / "stderr.log"
    try:
        with events_path.open("w", encoding="utf-8") as events_stream, stderr_path.open(
            "w", encoding="utf-8"
        ) as stderr_stream:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=events_stream,
                stderr=stderr_stream,
                text=True,
                start_new_session=True,
                env={**os.environ, "TMPDIR": str(scratch)},
            )
            _, timeout_error = _communicate(process, prompt, config.timeout_seconds)
    except OSError as error:
        return RunResult(False, error=f"failed to start Codex: {error}")
    if timeout_error:
        return RunResult(False, error=timeout_error)
    if process.returncode != 0:
        return RunResult(False, error=f"Codex exited with status {process.returncode}")
    try:
        payload = json.loads(result_path.read_text(encoding="utf-8"))
        response_path = validate_result(payload, query, config.channel)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        return RunResult(False, error=f"invalid Codex result: {error}")
    return RunResult(True, response_path=response_path)


class StateStore:
    def __init__(self, state_dir: Path):
        self.state_dir = state_dir.resolve()
        self.path = self.state_dir / "state.json"

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": STATE_VERSION, "queries": {}}
        state = json.loads(self.path.read_text(encoding="utf-8"))
        if state.get("version") != STATE_VERSION or not isinstance(state.get("queries"), dict):
            raise ValueError(f"unsupported state file: {self.path}")
        return state

    def save(self, state: dict[str, Any]) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.state_dir, 0o700)
        temporary = self.state_dir / "state.json.tmp"
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.path)


class Watcher:
    def __init__(
        self,
        channel: Path,
        store: StateStore,
        stable_polls: int = 2,
        runner: Callable[[PendingQuery], RunResult] | None = None,
        clock: Callable[[], float] = time.time,
    ):
        if stable_polls < 1:
            raise ValueError("stable_polls must be at least 1")
        self.channel = channel.resolve()
        self.store = store
        self.stable_polls = stable_polls
        self.runner = runner
        self.clock = clock
        self.stable_seen: dict[str, tuple[str, int]] = {}

    def initialize_current(self) -> int:
        observations = snapshot_queries(self.channel)
        state = self.store.load()
        for path, observation in observations.items():
            state["queries"][path] = {
                "successful_digest": observation.digest,
                "active_digest": observation.digest,
                "attempts": 0,
                "next_attempt_at": 0.0,
                "exhausted": False,
                "last_error": "",
                "response_path": "",
            }
        self.store.save(state)
        self.stable_seen.clear()
        return len(observations)

    def observe(self) -> list[PendingQuery]:
        observations = snapshot_queries(self.channel)
        state = self.store.load()
        pending: list[PendingQuery] = []
        current_paths = set(observations)
        for missing in set(self.stable_seen) - current_paths:
            self.stable_seen.pop(missing, None)

        for path, observation in observations.items():
            previous_digest, previous_count = self.stable_seen.get(path, ("", 0))
            count = previous_count + 1 if previous_digest == observation.digest else 1
            self.stable_seen[path] = (observation.digest, count)
            record = state["queries"].get(path, {})
            if count >= self.stable_polls and record.get("successful_digest") != observation.digest:
                pending.append(PendingQuery(observation.path, observation.digest))
        return pending

    def emit_event(self, outcome: ProcessOutcome) -> None:
        self.store.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        payload = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock())),
            "event": outcome.event,
            "query_path": str(outcome.query.path),
            "query_sha256": outcome.query.digest,
            "attempt": outcome.attempt,
            "response_path": str(outcome.response_path or ""),
            "error": outcome.error,
        }
        with (self.store.state_dir / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")

    def process_pending(
        self, pending: list[PendingQuery], dry_run: bool = False
    ) -> list[ProcessOutcome]:
        outcomes: list[ProcessOutcome] = []
        for query in sorted(pending, key=lambda item: str(item.path)):
            state = self.store.load()
            path_key = str(query.path)
            record = dict(state["queries"].get(path_key, {}))
            if record.get("successful_digest") == query.digest:
                continue
            if record.get("active_digest") != query.digest:
                record = {
                    "successful_digest": record.get("successful_digest", ""),
                    "active_digest": query.digest,
                    "attempts": 0,
                    "next_attempt_at": 0.0,
                    "exhausted": False,
                    "last_error": "",
                    "response_path": record.get("response_path", ""),
                }
            now = self.clock()
            if record.get("exhausted") or now < float(record.get("next_attempt_at", 0.0)):
                continue
            attempt = int(record.get("attempts", 0)) + 1
            if dry_run:
                outcome = ProcessOutcome("would_process", query, attempt=attempt)
                self.emit_event(outcome)
                outcomes.append(outcome)
                continue
            if self.runner is None:
                raise RuntimeError("runner is required to process pending queries")
            started = ProcessOutcome("started", query, attempt=attempt)
            self.emit_event(started)
            try:
                result = self.runner(query)
            except Exception as error:  # keep the watcher alive across worker defects
                result = RunResult(False, error=f"runner raised {type(error).__name__}: {error}")
            if result.ok and result.response_path is not None:
                record.update(
                    successful_digest=query.digest,
                    active_digest=query.digest,
                    attempts=0,
                    next_attempt_at=0.0,
                    exhausted=False,
                    last_error="",
                    response_path=str(result.response_path),
                )
                outcome = ProcessOutcome(
                    "succeeded", query, attempt=attempt, response_path=result.response_path
                )
            else:
                delays = (30.0, 120.0)
                exhausted = attempt >= 3
                next_attempt = 0.0 if exhausted else now + delays[attempt - 1]
                record.update(
                    active_digest=query.digest,
                    attempts=attempt,
                    next_attempt_at=next_attempt,
                    exhausted=exhausted,
                    last_error=result.error or "Codex run failed",
                )
                outcome = ProcessOutcome(
                    "exhausted" if exhausted else "failed",
                    query,
                    attempt=attempt,
                    error=record["last_error"],
                )
            state["queries"][path_key] = record
            self.store.save(state)
            self.emit_event(outcome)
            outcomes.append(outcome)
        return outcomes


TEMPLATES = Path(__file__).parent.parent / "templates" / "review"


def channel_dir() -> Path:
    channels = settings.places().get("channels")
    if not channels:
        raise ValueError(f"채널 자리가 없음 — {paths.places_file()} 의 channels")
    return Path(channels).expanduser() / "codex"


def events_path(channel: Path | None = None) -> Path:
    return (channel or channel_dir()) / ".codex-query-watcher" / "events.jsonl"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="zloop review watch", description=__doc__)
    parser.add_argument("--channel", type=Path, help="기본 = places.toml 의 channels/codex")
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--agents", type=Path, default=TEMPLATES / "AGENTS.md")
    parser.add_argument("--codex", type=Path, default=Path(shutil.which("codex") or "codex"))
    parser.add_argument("--prompt", dest="prompt_path", type=Path, default=TEMPLATES / "prompt.md")
    parser.add_argument("--schema", dest="schema_path", type=Path, default=TEMPLATES / "result.schema.json")
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    parser.add_argument("--stable-polls", type=int, default=2)
    parser.add_argument("--timeout-seconds", type=int, default=3600)
    parser.add_argument("--initialize-current", action="store_true")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def config_from_args(args: argparse.Namespace) -> Config:
    follow = args.channel is None
    if follow:
        args.channel = channel_dir()
        args.channel.mkdir(parents=True, exist_ok=True)
    channel = args.channel.resolve(strict=True)
    repo = args.repo.resolve(strict=True)
    agents = args.agents.resolve(strict=True)
    codex = args.codex.resolve(strict=True)
    prompt_path = args.prompt_path.resolve(strict=True)
    schema_path = args.schema_path.resolve(strict=True)
    if not channel.is_dir() or not repo.is_dir():
        raise ValueError("channel and repo must be directories")
    if not agents.is_file() or not prompt_path.is_file() or not schema_path.is_file():
        raise ValueError("agents, prompt, and schema must be files")
    if not codex.is_file() or not os.access(codex, os.X_OK):
        raise ValueError("codex must be an executable file")
    if args.poll_seconds < 0 or args.stable_polls < 1 or args.timeout_seconds < 1:
        raise ValueError("poll, stability, and timeout values are invalid")
    args.follow = follow
    return Config(
        channel=channel,
        repo=repo,
        agents=agents,
        codex=codex,
        prompt_path=prompt_path,
        schema_path=schema_path,
        state_dir=channel / ".codex-query-watcher",
        poll_seconds=args.poll_seconds,
        stable_polls=args.stable_polls,
        timeout_seconds=args.timeout_seconds,
    )


def _system_event(state_dir: Path, event: str, error: str = "") -> None:
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "event": event,
        "query_path": "",
        "query_sha256": "",
        "attempt": 0,
        "response_path": "",
        "error": error,
    }
    with (state_dir / "events.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        config = config_from_args(args)
    except (OSError, ValueError) as error:
        print(f"configuration error: {error}", file=sys.stderr)
        return 2
    store = StateStore(config.state_dir)
    watcher = Watcher(
        config.channel,
        store,
        stable_polls=config.stable_polls,
        runner=lambda query: run_codex(query, config),
    )
    try:
        lock = SingletonLock(config.state_dir / "watcher.lock")
        with lock:
            if args.initialize_current:
                count = watcher.initialize_current()
                _system_event(config.state_dir, "initialized")
                print(json.dumps({"initialized": count}, ensure_ascii=False))
                return 0

            stop_event = threading.Event()

            def request_stop(signum: int, frame: Any) -> None:
                del signum, frame
                stop_event.set()

            signal.signal(signal.SIGTERM, request_stop)
            signal.signal(signal.SIGINT, request_stop)
            _system_event(config.state_dir, "started")

            if args.once:
                for sample in range(config.stable_polls):
                    pending = watcher.observe()
                    watcher.process_pending(pending, dry_run=args.dry_run)
                    if sample + 1 < config.stable_polls:
                        stop_event.wait(config.poll_seconds)
                return 0

            while not stop_event.is_set():
                # places 가 바뀌면 끝냄 — 서비스 관리자가 새 자리로 다시 띄움
                if args.follow:
                    try:
                        moved = channel_dir().resolve() != config.channel
                    except (OSError, ValueError):
                        moved = False
                    if moved:
                        _system_event(config.state_dir, "places_moved")
                        return 75
                try:
                    pending = watcher.observe()
                    watcher.process_pending(pending, dry_run=args.dry_run)
                except OSError as error:
                    # 메모리 모자람에 죽으면 systemd 재시작이 도는 codex 까지 죽임 — 쉬었다 다시
                    if error.errno not in (errno.ENOMEM, errno.EAGAIN):
                        raise
                    _system_event(config.state_dir, "oom_wait", f"{type(error).__name__}: {error}")
                    stop_event.wait(30)
                    continue
                stop_event.wait(config.poll_seconds)
            _system_event(config.state_dir, "stopped")
            return 0
    except BlockingIOError:
        _system_event(config.state_dir, "already_running")
        return 0
    except Exception as error:
        _system_event(config.state_dir, "fatal", f"{type(error).__name__}: {error}")
        print(f"fatal watcher error: {error}", file=sys.stderr)
        return 1

