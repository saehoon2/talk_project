"""사용자 정보와 저장소.

로그인 로직은 UserRepository라는 '약속'에만 기대고, 실제로 메모리에 두는지
PostgreSQL에 두는지는 모른다. 그래서 저장소를 바꿔도 로그인 코드는 그대로다.
"""

from dataclasses import dataclass
from typing import Protocol

from shared.claims import Role


@dataclass(frozen=True)
class User:
    username: str
    display_name: str
    role: Role
    dept: str
    password_hash: str
    is_active: bool = True


class DuplicateUserError(Exception):
    """이미 있는 아이디로 다시 만들려고 함."""


class UserRepository(Protocol):
    def get(self, username: str) -> User | None: ...

    def add(self, user: User) -> None: ...

    def list_active(self) -> list[User]: ...


class MemoryUserRepository:
    """테스트·연습용 저장소. 프로그램을 끄면 내용이 사라진다."""

    def __init__(self) -> None:
        self._users: dict[str, User] = {}

    def get(self, username: str) -> User | None:
        return self._users.get(username)

    def add(self, user: User) -> None:
        if user.username in self._users:
            raise DuplicateUserError(user.username)
        self._users[user.username] = user

    def list_active(self) -> list[User]:
        return sorted((u for u in self._users.values() if u.is_active), key=lambda u: u.username)
