"""관리 창구 시험: 감사 로그는 관리자만, 최근 것부터, 조건으로 거르기."""

from collections.abc import Callable

import pytest
from agent_server.admin_api import create_admin_router
from agent_server.core.audit import AuditRecord, MemoryAuditLog
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def http(public_key: bytes) -> TestClient:
    audit = MemoryAuditLog()
    audit.write(AuditRecord("r1", "kim", "employee", "get_today", 0, "executed", "", {}))
    audit.write(
        AuditRecord(
            "r2", "kim", "employee", "delete_audit_log", None, "denied", "등록되지 않은 도구", {}
        )
    )
    app = FastAPI()
    app.include_router(create_admin_router(public_key, audit))
    return TestClient(app)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_감사_로그는_관리자만_최근_것부터(
    http: TestClient, token_for: Callable[[str], str]
) -> None:
    assert http.get("/admin/audit", headers=bearer(token_for("park"))).status_code == 403
    rows = http.get("/admin/audit", headers=bearer(token_for("choi"))).json()
    assert [r["tool"] for r in rows] == ["delete_audit_log", "get_today"]
    only = http.get(
        "/admin/audit", params={"decision": "denied"}, headers=bearer(token_for("choi"))
    )
    assert len(only.json()) == 1
