"""PostgreSQL에 리프레시 토큰(의 해시)을 저장한다. MemoryRefreshStore와 같은 약속을 지킨다."""

import psycopg
from psycopg.rows import dict_row

from auth_service.refresh import RefreshRecord


class PostgresRefreshStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def save(self, token_hash: str, record: RefreshRecord) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                "INSERT INTO refresh_tokens (token_hash, username, expires_at) VALUES (%s, %s, %s)",
                (token_hash, record.username, record.expires_at),
            )

    def take(self, token_hash: str) -> RefreshRecord | None:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            row = conn.execute(  # 지우면서 지운 줄을 돌려받는다: 두 요청이 동시에 와도 하나만 성공
                "DELETE FROM refresh_tokens WHERE token_hash = %s RETURNING username, expires_at",
                (token_hash,),
            ).fetchone()
        return None if row is None else RefreshRecord(**row)

    def revoke_user(self, username: str) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute("DELETE FROM refresh_tokens WHERE username = %s", (username,))
