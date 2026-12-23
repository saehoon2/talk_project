"""로그인한 동안의 토큰 보관함. 토큰은 메모리에만 두고, 만료되면 리프레시 토큰으로 바꿔 온다."""

import contextlib
import threading

from shared.auth_api import MeResponse, TokenResponse

from messenger_client.auth_client import AuthClient, LoginError


class Session:
    def __init__(self, auth: AuthClient, tokens: TokenResponse, me: MeResponse) -> None:
        self.me = me
        self._auth = auth
        self._tokens = tokens
        self._lock = threading.Lock()  # 화면 스레드와 연결 스레드가 동시에 갱신하지 않게

    @property
    def access_token(self) -> str:
        return self._tokens.access_token

    def renew(self, stale: str) -> str:
        """stale(만료돼 거절당한 토큰)을 새 토큰으로 바꾼다. 실패하면 LoginError."""
        with self._lock:
            if self._tokens.access_token == stale:  # 다른 스레드가 이미 바꿔 왔으면 그것을 쓴다
                self._tokens = self._auth.refresh(self._tokens.refresh_token)
            return self._tokens.access_token

    def logout(self) -> None:
        """앱을 닫을 때: 리프레시 토큰을 서버에서 지운다. 서버가 꺼져 있어도 앱은 닫힌다."""
        with contextlib.suppress(LoginError):  # 실패해도 조용히 넘어간다
            self._auth.logout(self._tokens.refresh_token)
