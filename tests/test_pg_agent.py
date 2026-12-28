"""실제 PostgreSQL이 있을 때만 실행한다: HTK_TEST_AGENT_DSN이 없으면 건너뛴다."""

import os

import psycopg
import pytest
from agent_server.core.agent.pending import PendingAction
from agent_server.core.audit import AuditRecord
from agent_server.pg_store import PostgresAuditLog, PostgresPendingStore

DSN = os.environ.get("HTK_TEST_AGENT_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="HTK_TEST_AGENT_DSN이 없어 DB 테스트를 건너뜀")


@pytest.fixture(autouse=True)
def clean() -> None:
    assert DSN is not None
    with psycopg.connect(DSN) as conn:
        conn.execute("TRUNCATE audit_log, pending_actions")


def test_감사_로그는_JSON째로_남는다() -> None:
    assert DSN is not None
    record = AuditRecord("req-1", "kim", "employee", "today", 0, "executed", "", {"a": [1, "가"]})
    PostgresAuditLog(DSN).write(record)
    with psycopg.connect(DSN) as conn:
        row = conn.execute("SELECT tool, level, decision, args FROM audit_log").fetchone()
    assert row == ("today", 0, "executed", {"a": [1, "가"]})


def test_대기_행동은_주인만_한_번_꺼낸다() -> None:
    assert DSN is not None
    store = PostgresPendingStore(DSN)
    action = PendingAction(
        "act_1", "kim", "send_notice", {"to": "lee", "text": "안녕"}, "need_confirm"
    )
    store.add(action)
    assert store.take("act_1", "lee") is None  # 남의 행동
    assert store.take("act_1", "kim") == action
    assert store.take("act_1", "kim") is None  # 이미 꺼냄


def test_하루가_지난_대기_행동은_꺼낼_수_없고_다음에_지워진다() -> None:
    assert DSN is not None
    store = PostgresPendingStore(DSN)
    store.add(PendingAction("act_old", "kim", "submit_claim", {}, "need_confirm"))
    with psycopg.connect(DSN) as conn:
        conn.execute("UPDATE pending_actions SET created_at = now() - interval '25 hours'")
    assert store.take("act_old", "kim") is None
    store.add(PendingAction("act_new", "kim", "submit_claim", {}, "need_confirm"))
    with psycopg.connect(DSN) as conn:
        rows = conn.execute("SELECT action_id FROM pending_actions").fetchall()
    assert rows == [("act_new",)]
