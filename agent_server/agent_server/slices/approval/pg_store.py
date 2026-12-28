"""PostgreSQL에 청구와 결재 이력을 저장한다. MemoryClaimStore와 같은 약속(ClaimStore)을 지킨다."""

from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from agent_server.slices.approval.store import (
    Claim,
    ConflictError,
    DuplicateReceiptError,
    HistoryEntry,
    Status,
    submitted,
)

COLUMNS = (
    "claim_no, user_id, dept, category, amount, receipt_id, exception, reason, status, version,"
    " details"
)


class PostgresClaimStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def add(self, claim: Claim) -> Claim:
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "INSERT INTO expense_claims (user_id, dept, category, amount, receipt_id,"
                    " exception, reason, status, details)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
                    f" RETURNING {COLUMNS}",
                    (
                        claim.user_id,
                        claim.dept,
                        claim.category,
                        claim.amount,
                        claim.receipt_id,
                        claim.exception,
                        claim.reason,
                        claim.status,
                        Jsonb(claim.details),
                    ),
                ).fetchone()
                assert row is not None
                saved = Claim(**row)
                _add_history(conn, submitted(saved))  # 같은 트랜잭션: 둘 다 남거나 둘 다 안 남는다
        except psycopg.errors.UniqueViolation as exc:  # 반려되지 않은 같은 영수증
            raise DuplicateReceiptError(claim.receipt_id) from exc
        return saved

    def get(self, claim_no: str) -> Claim | None:
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {COLUMNS} FROM expense_claims WHERE claim_no = %s", (claim_no,)
            ).fetchone()
        return None if row is None else Claim(**row)

    def find_by_receipt(self, user_id: str, receipt_id: str) -> Claim | None:
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {COLUMNS} FROM expense_claims WHERE user_id = %s AND receipt_id = %s"
                " AND status <> 'rejected'",
                (user_id, receipt_id),
            ).fetchone()
        return None if row is None else Claim(**row)

    def list_where(self, *, user_id: str = "", statuses: tuple[str, ...] = ()) -> list[Claim]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {COLUMNS} FROM expense_claims"
                " WHERE (%s = '' OR user_id = %s) AND (cardinality(%s::text[]) = 0"
                " OR status = ANY(%s::text[])) ORDER BY id",
                (user_id, user_id, list(statuses), list(statuses)),
            ).fetchall()
        return [Claim(**row) for row in rows]

    def change_status(
        self, claim_no: str, expected_version: int, status: Status, entry: HistoryEntry
    ) -> Claim:
        with self._connect() as conn:
            row = conn.execute(  # 버전이 맞을 때만 바뀐다: 동시에 두 명이 눌러도 한 명만 성공
                "UPDATE expense_claims SET status = %s, version = version + 1"
                f" WHERE claim_no = %s AND version = %s RETURNING {COLUMNS}",
                (status, claim_no, expected_version),
            ).fetchone()
            if row is None:
                raise ConflictError(claim_no)
            _add_history(conn, entry)
        return Claim(**row)

    def history(self, claim_no: str) -> list[HistoryEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT claim_no, action, actor, from_status, to_status, comment, at"
                " FROM approval_history WHERE claim_no = %s ORDER BY id",
                (claim_no,),
            ).fetchall()
        return [HistoryEntry(**row) for row in rows]


def _add_history(conn: psycopg.Connection[dict[str, Any]], entry: HistoryEntry) -> None:
    conn.execute(
        "INSERT INTO approval_history"
        " (claim_no, action, actor, from_status, to_status, comment, at)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (
            entry.claim_no,
            entry.action,
            entry.actor,
            entry.from_status,
            entry.to_status,
            entry.comment,
            entry.at,
        ),
    )
