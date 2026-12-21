"""PostgreSQL에 사용자를 저장하는 저장소. MemoryUserRepository와 같은 약속(get·add)을 지킨다."""

import psycopg
from psycopg.rows import dict_row

from auth_service.users import DuplicateUserError, User


class PostgresUserRepository:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn  # 접속 정보: auth_user 계정으로 접속한다

    def get(self, username: str) -> User | None:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            row = conn.execute(
                "SELECT username, display_name, role, dept, password_hash, is_active"
                " FROM users WHERE username = %s",
                (username,),
            ).fetchone()
        return None if row is None else User(**row)

    def add(self, user: User) -> None:
        try:
            with psycopg.connect(self._dsn) as conn:
                conn.execute(
                    "INSERT INTO users"
                    " (username, display_name, role, dept, password_hash, is_active)"
                    " VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        user.username,
                        user.display_name,
                        user.role,
                        user.dept,
                        user.password_hash,
                        user.is_active,
                    ),
                )
        except psycopg.errors.UniqueViolation as exc:
            raise DuplicateUserError(user.username) from exc

    def list_active(self) -> list[User]:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            rows = conn.execute(
                "SELECT username, display_name, role, dept, password_hash, is_active"
                " FROM users WHERE is_active ORDER BY username"
            ).fetchall()
        return [User(**row) for row in rows]
