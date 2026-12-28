"""PostgreSQL에 감사 로그와 대기 행동을 저장한다. 메모리 구현과 같은 약속을 지킨다."""

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from agent_server.core.agent.pending import TTL_SECONDS, PendingAction
from agent_server.core.audit import AuditRecord


class PostgresAuditLog:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn  # agent_user 계정으로 접속한다

    def write(self, record: AuditRecord) -> None:
        with psycopg.connect(self._dsn) as conn:  # 추가만 한다 (UPDATE·DELETE 하는 코드가 없다)
            conn.execute(
                "INSERT INTO audit_log"
                " (request_id, user_id, role, tool, level, decision, reason, args, at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    record.request_id,
                    record.user_id,
                    record.role,
                    record.tool,
                    record.level,
                    record.decision,
                    record.reason,
                    Jsonb(record.args),  # 딕셔너리를 JSON 열에 넣는다
                    record.at,
                ),
            )

    def recent(self, limit: int = 100, user_id: str = "", decision: str = "") -> list[AuditRecord]:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            rows = conn.execute(
                "SELECT request_id, user_id, role, tool, level, decision, reason, args, at"
                " FROM audit_log WHERE (%s = '' OR user_id = %s) AND (%s = '' OR decision = %s)"
                " ORDER BY id DESC LIMIT %s",
                (user_id, user_id, decision, decision, limit),
            ).fetchall()
        return [AuditRecord(**row) for row in rows]


class PostgresPendingStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def add(self, action: PendingAction) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                "DELETE FROM pending_actions WHERE created_at < now() - make_interval(secs => %s)",
                (TTL_SECONDS,),
            )
            conn.execute(
                "INSERT INTO pending_actions (action_id, user_id, tool, args, decision)"
                " VALUES (%s, %s, %s, %s, %s)",
                (
                    action.action_id,
                    action.user_id,
                    action.tool,
                    Jsonb(action.args),
                    action.decision,
                ),
            )

    def take(self, action_id: str, user_id: str) -> PendingAction | None:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            row = conn.execute(  # 주인이 맞을 때만 지우면서 돌려받는다: 두 번 누르면 한 번만 성공
                "DELETE FROM pending_actions WHERE action_id = %s AND user_id = %s"
                " AND created_at >= now() - make_interval(secs => %s)"
                " RETURNING action_id, user_id, tool, args, decision",
                (action_id, user_id, TTL_SECONDS),
            ).fetchone()
        return None if row is None else PendingAction(**row)
