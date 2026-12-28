"""PostgreSQL 시험 (HTK_TEST_AGENT_DSN이 없으면 건너뜀): 결재 문서·출력 기록·감사 로그."""

import os
from datetime import UTC, date, datetime

import psycopg
import pytest
from agent_server.core.audit import AuditRecord
from agent_server.core.jobs import InlineJobQueue
from agent_server.pg_store import PostgresAuditLog
from agent_server.slices.approval.pg_store import PostgresClaimStore
from agent_server.slices.approval.store import Claim
from agent_server.slices.documents.pg_store import PostgresDocumentStore
from agent_server.slices.documents.service import DocumentService
from agent_server.slices.documents.store import DecidedClaim, ExportRecord, Filters, HistoryLine

DSN = os.environ.get("HTK_TEST_AGENT_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="HTK_TEST_AGENT_DSN이 없어 DB 테스트를 건너뜀")
AT = datetime(2026, 12, 7, 5, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def clean() -> None:
    assert DSN is not None
    with psycopg.connect(DSN) as conn:
        conn.execute(
            "TRUNCATE document_exports, approval_documents, expense_claims RESTART IDENTITY CASCADE"
        )
        conn.execute("TRUNCATE audit_log RESTART IDENTITY")


def decided(claim_no: str) -> DecidedClaim:
    lines = (HistoryLine(AT, "submit", "kim", "", "submitted", ""),)
    return DecidedClaim(
        claim_no, "kim", "영업팀", "meal", 180_000, "", False, "approved", AT, lines
    )


def test_DB_문서는_저장한_그대로_돌아오고_고칠_수_없다() -> None:
    assert DSN is not None
    PostgresClaimStore(DSN).add(Claim("", "kim", "영업팀", "meal", 180_000, "r-1124", False, ""))
    store = PostgresDocumentStore(DSN)
    service = DocumentService(store, PostgresAuditLog(DSN), InlineJobQueue())
    made = service.make(decided("EX-0001"))
    assert store.get("DOC-0001") == made  # 확정값·이력·PDF·지문이 그대로
    assert service.make(decided("EX-0001")) == made  # 두 번째는 새로 만들지 않음
    assert len(store.search(Filters(date_from=date(2026, 12, 7), dept="영업팀"))) == 1
    assert store.search(Filters(date_to=date(2026, 12, 6))) == []
    with (
        psycopg.connect(DSN) as conn,
        pytest.raises(psycopg.errors.RaiseException, match="고치거나"),
    ):
        conn.execute("UPDATE approval_documents SET sha256 = 'x'")


def test_DB_일괄_출력_기록과_감사_로그_읽기() -> None:
    assert DSN is not None
    store = PostgresDocumentStore(DSN)
    store.add_export(
        ExportRecord("park", "finance", {"dept": "영업팀"}, ["DOC-0001"], "csv", "ab" * 32, AT)
    )
    with psycopg.connect(DSN) as conn:
        row = conn.execute("SELECT actor, doc_nos, fmt FROM document_exports").fetchone()
    assert row == ("park", ["DOC-0001"], "csv")
    log = PostgresAuditLog(DSN)
    for n, decision in enumerate(["executed", "denied", "executed"]):
        log.write(AuditRecord(f"r{n}", "kim", "employee", "t", 0, decision, "", {}))
    assert [r.request_id for r in log.recent(limit=2)] == ["r2", "r1"]
    assert [r.request_id for r in log.recent(decision="denied")] == ["r1"]


def test_감사_로그는_DB에서도_고치거나_지울_수_없다() -> None:
    assert DSN is not None
    PostgresAuditLog(DSN).write(AuditRecord("r1", "kim", "employee", "t", 0, "denied", "", {}))
    for sql in ("UPDATE audit_log SET decision = 'executed'", "DELETE FROM audit_log"):
        with (
            psycopg.connect(DSN) as conn,
            pytest.raises(psycopg.errors.RaiseException, match="고치거나"),
        ):
            conn.execute(sql)
    assert [r.decision for r in PostgresAuditLog(DSN).recent()] == ["denied"]
