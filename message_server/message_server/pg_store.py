"""PostgreSQL에 대화를 저장하는 저장소. MemoryChatStore와 같은 약속(ChatStore)을 지킨다."""

from contextlib import AbstractContextManager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from shared.chat import ConversationOut, MessageOut

WAIT_SECONDS = 5.0  # DB가 꺼졌을 때 이만큼만 기다린다


class PostgresChatStore:
    def __init__(self, dsn: str) -> None:
        # 연결을 미리 만들어 두고 돌려 쓴다. 메시지마다 새로 접속하면 그만큼 늦어진다
        self._pool: ConnectionPool[psycopg.Connection[dict[str, Any]]] = ConnectionPool(
            dsn,  # messaging_user 계정으로 접속한다
            kwargs={"row_factory": dict_row},
            min_size=1,
            max_size=10,
            timeout=WAIT_SECONDS,
            check=ConnectionPool.check_connection,  # DB가 다시 켜져 끊긴 연결은 버리고 새로 만든다
            open=True,
        )

    def close(self) -> None:
        self._pool.close()

    def _connect(self) -> AbstractContextManager[psycopg.Connection[dict[str, Any]]]:
        return self._pool.connection()

    def direct_conversation(self, a: str, b: str) -> int:
        low, high = sorted((a, b))
        with self._connect() as conn:
            row = conn.execute(
                "INSERT INTO conversations (user_a, user_b) VALUES (%s, %s)"
                " ON CONFLICT (user_a, user_b) DO UPDATE SET user_a = EXCLUDED.user_a"
                " RETURNING id",
                (low, high),
            ).fetchone()
        assert row is not None  # RETURNING이 있으므로 항상 한 줄이 온다
        return int(row["id"])

    def members(self, conversation_id: int) -> tuple[str, str] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_a, user_b FROM conversations WHERE id = %s", (conversation_id,)
            ).fetchone()
        return None if row is None else (row["user_a"], row["user_b"])

    def add_message(
        self, conversation_id: int, sender: str, body: str, client_id: str
    ) -> tuple[MessageOut, bool]:
        with self._connect() as conn:  # 아래 세 SQL은 한 트랜잭션: 모두 되거나 모두 안 된다
            row = conn.execute(
                "INSERT INTO messages (conversation_id, sender, body, client_id)"
                " VALUES (%s, %s, %s, %s) ON CONFLICT (sender, client_id) DO NOTHING"
                " RETURNING id, conversation_id, sender, body, sent_at",
                (conversation_id, sender, body, client_id),
            ).fetchone()
            created = row is not None
            if row is None:  # 같은 client_id로 이미 저장된 메시지 → 그것을 다시 읽는다
                row = conn.execute(
                    "SELECT id, conversation_id, sender, body, sent_at FROM messages"
                    " WHERE sender = %s AND client_id = %s",
                    (sender, client_id),
                ).fetchone()
                assert row is not None
            self._mark_read(conn, conversation_id, sender, row["id"])
        return MessageOut(**row), created

    def messages(self, conversation_id: int, before: int | None, limit: int) -> list[MessageOut]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, conversation_id, sender, body, sent_at FROM messages"
                " WHERE conversation_id = %s AND (%s::bigint IS NULL OR id < %s)"
                " ORDER BY id DESC LIMIT %s",
                (conversation_id, before, before, limit),
            ).fetchall()
        return [MessageOut(**row) for row in reversed(rows)]  # 최근 것부터 꺼내 오래된 순으로

    def mark_read(self, conversation_id: int, username: str, up_to: int) -> None:
        with self._connect() as conn:
            self._mark_read(conn, conversation_id, username, up_to)

    @staticmethod
    def _mark_read(
        conn: psycopg.Connection[dict[str, Any]], conversation_id: int, username: str, up_to: int
    ) -> None:
        conn.execute(
            "INSERT INTO read_marks (conversation_id, username, up_to) VALUES (%s, %s, %s)"
            " ON CONFLICT (conversation_id, username)"
            " DO UPDATE SET up_to = GREATEST(read_marks.up_to, EXCLUDED.up_to)",
            (conversation_id, username, up_to),
        )

    def conversations(self, username: str) -> list[ConversationOut]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT c.id,"
                "  CASE WHEN c.user_a = %(me)s THEN c.user_b ELSE c.user_a END AS peer,"
                "  m.id AS m_id, m.sender AS m_sender, m.body AS m_body, m.sent_at AS m_sent_at,"
                "  (SELECT count(*) FROM messages u"
                "    WHERE u.conversation_id = c.id AND u.sender <> %(me)s"
                "      AND u.id > COALESCE((SELECT r.up_to FROM read_marks r"
                "        WHERE r.conversation_id = c.id AND r.username = %(me)s), 0)) AS unread"
                " FROM conversations c"
                " LEFT JOIN LATERAL (SELECT * FROM messages x WHERE x.conversation_id = c.id"
                "   ORDER BY x.id DESC LIMIT 1) m ON true"
                " WHERE %(me)s IN (c.user_a, c.user_b)"
                " ORDER BY m.id DESC NULLS LAST",
                {"me": username},
            ).fetchall()
        result = []
        for row in rows:
            last = None
            if row["m_id"] is not None:
                last = MessageOut(
                    id=row["m_id"],
                    conversation_id=row["id"],
                    sender=row["m_sender"],
                    body=row["m_body"],
                    sent_at=row["m_sent_at"],
                )
            result.append(
                ConversationOut(
                    id=row["id"], peer=row["peer"], last_message=last, unread=row["unread"]
                )
            )
        return result
