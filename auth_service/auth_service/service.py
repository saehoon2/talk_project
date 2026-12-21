"""로그인 업무 규칙. HTTP를 모른다 — 그래서 API 없이도 시험할 수 있다."""

from shared.auth_api import MeResponse, TokenResponse, UserSummary

from auth_service.passwords import hash_password, verify_password
from auth_service.tokens import ACCESS_TTL_SECONDS, issue_access_token
from auth_service.users import UserRepository

# 없는 아이디로 로그인해도 해시 비교를 한 번 해서, 응답 시간으로 계정 존재를 알 수 없게 한다
_DUMMY_HASH = hash_password("dummy-password-for-timing")


class LoginFailedError(Exception):
    """아이디가 없거나, 비밀번호가 틀렸거나, 비활성 계정. 셋을 구분해 알려 주지 않는다."""


class UnknownUserError(Exception):
    """토큰은 맞지만 그 사용자가 저장소에 없음 (삭제된 계정 등)."""


class AuthService:
    def __init__(self, users: UserRepository, private_key_pem: bytes) -> None:
        self._users = users
        self._private_key = private_key_pem

    def login(self, username: str, password: str) -> TokenResponse:
        user = self._users.get(username)
        if user is None:
            verify_password(_DUMMY_HASH, password)
            raise LoginFailedError
        if not verify_password(user.password_hash, password) or not user.is_active:
            raise LoginFailedError
        token = issue_access_token(user.username, user.role, user.dept, self._private_key)
        return TokenResponse(access_token=token, expires_in=ACCESS_TTL_SECONDS)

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
