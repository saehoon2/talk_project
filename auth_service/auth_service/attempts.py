"""로그인 실패 세기. 짧은 시간에 여러 번 틀리면 잠시 막아 비밀번호 알아맞히기를 늦춘다."""

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

MAX_FAILURES = 5
WINDOW_SECONDS = 300


class LoginAttempts:
    """메모리에 센다. 인증 서버를 여러 대로 늘리면 함께 세는 저장소(Redis 등)로 바꿔야 한다."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def blocked(self, username: str) -> bool:
        with self._lock:
            return len(self._recent(username)) >= MAX_FAILURES

    def failed(self, username: str) -> None:
        with self._lock:
            self._recent(username).append(self._clock())

    def succeeded(self, username: str) -> None:
        with self._lock:
            self._failures.pop(username, None)

    def _recent(self, username: str) -> deque[float]:
        found = self._failures[username]
        while found and found[0] <= self._clock() - WINDOW_SECONDS:
            found.popleft()
        return found
