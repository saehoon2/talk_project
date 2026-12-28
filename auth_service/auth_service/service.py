"""로그인 업무 규칙. HTTP를 모른다 — 그래서 API 없이도 시험할 수 있다."""

import time

from shared.auth_api import MeResponse, TokenResponse, UserSummary

from auth_service.attempts import LoginAttempts
from auth_service.passwords import hash_password, verify_password
from auth_service.refresh import (
    REFRESH_TTL_SECONDS,
    MemoryRefreshStore,
    RefreshRecord,
    RefreshStore,
    hash_refresh_token,
    new_refresh_token,
)
from auth_service.tokens import ACCESS_TTL_SECONDS, issue_access_token
from auth_service.users import User, UserRepository

# 없는 아이디로 로그인해도 해시 비교를 한 번 해서, 응답 시간으로 계정 존재를 알 수 없게 한다
_DUMMY_HASH = hash_password("dummy-password-for-timing")


class LoginFailedError(Exception):
    """아이디가 없거나, 비밀번호가 틀렸거나, 비활성 계정. 셋을 구분해 알려 주지 않는다."""


class TooManyAttemptsError(Exception):
    """짧은 시간에 여러 번 틀림. 맞는 비밀번호여도 잠시 받지 않는다."""


class UnknownUserError(Exception):
    """토큰은 맞지만 그 사용자가 저장소에 없음 (삭제된 계정 등)."""


class RefreshFailedError(Exception):
    """없는(이미 쓴) 리프레시 토큰, 만료된 토큰, 비활성 계정. 앱은 다시 로그인해야 한다."""


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        private_key_pem: bytes,
        refresh_store: RefreshStore | None = None,
        attempts: LoginAttempts | None = None,
    ) -> None:
        self._attempts = attempts or LoginAttempts()
        self._users = users
        self._private_key = private_key_pem
        self._refresh = refresh_store if refresh_store is not None else MemoryRefreshStore()

    def login(self, username: str, password: str) -> TokenResponse:
        if self._attempts.blocked(username):  # 없는 아이디도 똑같이 센다 (계정이 있는지 숨김)
            raise TooManyAttemptsError
        user = self._users.get(username)
        matched = verify_password(user.password_hash if user else _DUMMY_HASH, password)
        if user is None or not matched or not user.is_active:
            self._attempts.failed(username)
            raise LoginFailedError
        self._attempts.succeeded(username)
        return self._issue_tokens(user)

    def refresh(self, refresh_token: str, now: int | None = None) -> TokenResponse:
        current = int(time.time()) if now is None else now
        record = self._refresh.take(hash_refresh_token(refresh_token))  # 꺼내면 저장소에서 사라짐
        if record is None or record.expires_at <= current:
            raise RefreshFailedError
        user = self._users.get(record.username)
        if user is None or not user.is_active:  # 그사이 퇴사·정지된 계정
            raise RefreshFailedError
        return self._issue_tokens(user, now=current)

    def logout(self, refresh_token: str) -> None:
        self._refresh.take(hash_refresh_token(refresh_token))  # 없던 토큰이어도 조용히 끝낸다

    def _issue_tokens(self, user: User, now: int | None = None) -> TokenResponse:
        current = int(time.time()) if now is None else now
        access = issue_access_token(user.username, user.role, user.dept, self._private_key, current)
        refresh, refresh_hash = new_refresh_token()
        self._refresh.save(
            refresh_hash, RefreshRecord(user.username, current + REFRESH_TTL_SECONDS)
        )
        return TokenResponse(
            access_token=access, expires_in=ACCESS_TTL_SECONDS, refresh_token=refresh
        )

    def profile(self, username: str) -> MeResponse:
        user = self._users.get(username)
        if user is None:
            raise UnknownUserError(username)
        return MeResponse(
            username=user.username,
            display_name=user.display_name,
            role=user.role,
            dept=user.dept,
        )

    def directory(self) -> list[UserSummary]:
        return [
            UserSummary(username=u.username, display_name=u.display_name, role=u.role, dept=u.dept)
            for u in self._users.list_active()
        ]
