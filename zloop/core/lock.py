"""파일 잠금. 주인이 죽으면 커널이 풀어 주므로 낡은 잠금을 치울 일이 없음."""
import contextlib
import fcntl
import time


@contextlib.contextmanager
def locked(path, timeout=5.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        end = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise TimeoutError(f"잠금 못 잡음: {path}") from None
                time.sleep(0.01)
        yield
