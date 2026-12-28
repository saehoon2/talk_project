"""로그인 연장: 15분짜리 토큰이 끝나면 리프레시 토큰으로 새 토큰을 받아 온다.

리프레시 토큰은 한 번 쓰면 버려진다. 화면 하나가 요청 여러 개를 동시에 보내면 둘째부터 실패하므로,
방금 바꿔 온 결과를 잠깐 들고 있다가 같은 요청에 나눠 준다.
"""

import threading
import time
from collections.abc import Callable

from shared.auth_api import TokenResponse

from web_portal.backend import BackendError

KEEP_SECONDS = 30.0


class Renewer:
    def __init__(
        self,
        refresh: Callable[[str], TokenResponse],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._refresh = refresh
        self._clock = clock
        self._lock = threading.Lock()
        self._recent: dict[str, tuple[TokenResponse, float]] = {}

    def renew(self, refresh_token: str) -> TokenResponse | None:
        """새 토큰 묶음. 연장할 수 없으면(만료·정지된 계정·서버 꺼짐) None."""
        with self._lock:
            now = self._clock()
            self._recent = {k: v for k, v in self._recent.items() if now - v[1] < KEEP_SECONDS}
            if found := self._recent.get(refresh_token):
                return found[0]
            try:
                tokens = self._refresh(refresh_token)
            except BackendError:
                return None
            self._recent[refresh_token] = (tokens, now)
            return tokens
