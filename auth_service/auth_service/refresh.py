"""리프레시 토큰: 액세스 토큰(15분)이 끝나도 다시 로그인하지 않고 새 토큰을 받는 긴 수명의 표.

표 자체는 뜻 없는 무작위 글자이고, 저장소에는 해시만 둔다. 한 번 쓰면 버리고 새 표를 준다(회전).
"""

import hashlib
import secrets
from dataclasses import dataclass
from typing import Protocol

REFRESH_TTL_SECONDS = 14 * 24 * 60 * 60  # 리프레시 토큰 유효 기간: 14일


@dataclass(frozen=True)
class RefreshRecord:
    username: str
    expires_at: int  # 만료 시각 (유닉스 초)


class RefreshStore(Protocol):
    def save(self, token_hash: str, record: RefreshRecord) -> None: ...

    def take(self, token_hash: str) -> RefreshRecord | None: ...  # 꺼내면서 지운다

    def revoke_user(self, username: str) -> None: ...


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_refresh_token() -> tuple[str, str]:
    """(앱에 줄 표, 저장소에 둘 해시)를 만든다."""
    token = secrets.token_urlsafe(32)  # 32바이트 = 256비트 무작위
    return token, hash_refresh_token(token)


class MemoryRefreshStore:
    """테스트·연습용. 서버를 끄면 모든 리프레시 토큰이 사라진다(모두 다시 로그인)."""

    def __init__(self) -> None:
        self._records: dict[str, RefreshRecord] = {}

    def save(self, token_hash: str, record: RefreshRecord) -> None:
        self._records[token_hash] = record

    def take(self, token_hash: str) -> RefreshRecord | None:
        return self._records.pop(token_hash, None)

    def revoke_user(self, username: str) -> None:
        for token_hash, record in list(self._records.items()):
            if record.username == username:
                del self._records[token_hash]
