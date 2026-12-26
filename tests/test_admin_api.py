"""관리 창구 시험: 감사 로그(관리자), 결재 문서(본인·팀장·재무·관리자), 문서함·일괄 출력."""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from agent_server.admin_api import create_admin_router
from agent_server.core.audit import AuditRecord, MemoryAuditLog
from agent_server.core.jobs import InlineJobQueue
from agent_server.slices.documents.service import DocumentService
from agent_server.slices.documents.store import DecidedClaim, HistoryLine, MemoryDocumentStore
from fastapi import FastAPI
from fastapi.testclient import TestClient

AT = datetime(2026, 12, 7, 5, 30, tzinfo=UTC)


def decided(claim_no: str, user: str, status: str = "approved") -> DecidedClaim:
    history = (
        HistoryLine(AT, "submit", user, "", "submitted", ""),
        HistoryLine(
            AT, "approve" if status == "approved" else "reject", "lee", "submitted", status, ""
        ),
    )
    return DecidedClaim(claim_no, user, "영업팀", "meal", 180_000, "", False, status, AT, history)


@pytest.fixture
def parts() -> tuple[MemoryAuditLog, MemoryDocumentStore, DocumentService]:
    audit, store = MemoryAuditLog(), MemoryDocumentStore()
    service = DocumentService(store, audit, InlineJobQueue())
    service.claim_decided(decided("EX-0001", "kim"))
    service.claim_decided(decided("EX-0002", "kim", "rejected"))
    audit.write(
        AuditRecord(
            "r1", "kim", "employee", "delete_audit_log", None, "denied", "등록되지 않은 도구", {}
        )
    )
    return audit, store, service


@pytest.fixture
def http(
    public_key: bytes, parts: tuple[MemoryAuditLog, MemoryDocumentStore, DocumentService]
) -> TestClient:
    audit, _, service = parts
    app = FastAPI()
    app.include_router(create_admin_router(public_key, audit, service))
    return TestClient(app)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_감사_로그는_관리자만_최근_것부터(
    http: TestClient, token_for: Callable[[str], str]
) -> None:
    assert http.get("/admin/audit", headers=bearer(token_for("park"))).status_code == 403
    rows = http.get("/admin/audit", headers=bearer(token_for("choi"))).json()
    assert [r["tool"] for r in rows] == ["delete_audit_log", "make_document", "make_document"]
    only = http.get(
        "/admin/audit", params={"decision": "denied"}, headers=bearer(token_for("choi"))
    )
    assert len(only.json()) == 1


def test_문서_한_장은_본인_팀장_재무만(http: TestClient, token_for: Callable[[str], str]) -> None:
    for user, code in [("kim", 200), ("lee", 200), ("park", 200), ("choi", 200)]:
        assert (
            http.get("/documents/DOC-0001.pdf", headers=bearer(token_for(user))).status_code == code
        )
    assert http.get("/documents/DOC-0099.pdf", headers=bearer(token_for("park"))).status_code == 404


def test_남의_문서는_403(
    http: TestClient,
    token_for: Callable[[str], str],
    parts: tuple[MemoryAuditLog, MemoryDocumentStore, DocumentService],
) -> None:
    parts[2].claim_decided(decided("EX-0003", "lee"))  # 팀장 lee의 청구 → 직원 kim은 못 봄
    assert http.get("/documents/DOC-0003.pdf", headers=bearer(token_for("kim"))).status_code == 403


def test_문서함과_일괄_출력은_재무_관리자만(
    http: TestClient,
    token_for: Callable[[str], str],
    parts: tuple[MemoryAuditLog, MemoryDocumentStore, DocumentService],
) -> None:
    assert http.get("/admin/documents", headers=bearer(token_for("kim"))).status_code == 403
    park = bearer(token_for("park"))
    rows = http.get("/admin/documents", params={"status": "rejected"}, headers=park).json()
    assert [r["doc_no"] for r in rows] == ["DOC-0002"]
    pdf = http.get("/admin/documents/export", params={"format": "pdf"}, headers=park)
    assert pdf.headers["content-disposition"] == 'attachment; filename="documents.pdf"'
    assert pdf.content.count(b"/Type /Page\n") == 3  # 목차 1쪽 + 문서 2쪽
    csv = http.get(
        "/admin/documents/export", params={"format": "csv", "dept": "영업팀"}, headers=park
    )
    assert csv.text.splitlines()[0].startswith("\ufeff문서 번호")
    assert parts[1].exports[-1].doc_nos == ["DOC-0001", "DOC-0002"]  # 누가 무엇을 내려받았나 기록
    assert parts[0].records[-1].tool == "export_documents"
