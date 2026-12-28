"""PostgreSQL 시험 (HTK_TEST_AGENT_DSN이 없으면 건너뛴다): pgvector 색인, 청구·결재 이력."""

import os
from dataclasses import replace

import psycopg
import pytest
from agent_server.slices.approval.pg_store import PostgresClaimStore
from agent_server.slices.approval.store import (
    Claim,
    ConflictError,
    DuplicateReceiptError,
    HistoryEntry,
)
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.pg_index import PostgresPolicyIndex
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex

DSN = os.environ.get("HTK_TEST_AGENT_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="HTK_TEST_AGENT_DSN이 없어 DB 테스트를 건너뜀")


@pytest.fixture(autouse=True)
def clean() -> None:
    assert DSN is not None
    with psycopg.connect(DSN) as conn:
        conn.execute(
            "TRUNCATE approval_history, expense_claims, policy_chunks RESTART IDENTITY CASCADE"
        )


def test_pgvector_검색은_메모리_색인과_같은_답() -> None:
    assert DSN is not None
    index = PostgresPolicyIndex(DSN, HashEmbedder())
    assert index.rebuild(CLAUSES) == len(CLAUSES)
    question = "출장 숙박비 한도가 얼마야?"
    pg = [(h.clause.cite, round(h.score, 2)) for h in index.search(question)]
    memory = MemoryPolicyIndex(CLAUSES, HashEmbedder()).search(question)
    assert pg == [(h.clause.cite, round(h.score, 2)) for h in memory]


def test_규정이나_임베딩이_바뀐_때만_다시_넣는다() -> None:
    assert DSN is not None
    index = PostgresPolicyIndex(DSN, HashEmbedder())
    assert index.sync(CLAUSES) == len(CLAUSES)
    assert index.sync(CLAUSES) == 0
    changed = [replace(CLAUSES[0], text="바뀐 조항"), *CLAUSES[1:]]
    assert index.sync(changed) == len(CLAUSES)


def test_DB_청구_번호와_같은_영수증_막기() -> None:
    assert DSN is not None
    store = PostgresClaimStore(DSN)
    claim = store.add(Claim("", "kim", "영업팀", "meal", 180_000, "r-1124", False, ""))
    assert (claim.claim_no, claim.status, claim.version) == ("EX-0001", "submitted", 1)
    with pytest.raises(DuplicateReceiptError):
        store.add(Claim("", "kim", "영업팀", "meal", 180_000, "r-1124", False, ""))
    assert store.find_by_receipt("kim", "r-1124") == claim
    assert store.list_where(statuses=("submitted",)) == [claim]


def test_DB_반려된_영수증은_다시_청구할_수_있다() -> None:
    assert DSN is not None
    store = PostgresClaimStore(DSN)
    claim = Claim("", "kim", "영업팀", "meal", 180_000, "r-1124", False, "")
    first = store.add(claim)
    entry = HistoryEntry(first.claim_no, "reject", "lee", "submitted", "rejected", "금액 틀림")
    store.change_status(first.claim_no, 1, "rejected", entry)
    assert store.find_by_receipt("kim", "r-1124") is None
    assert store.add(claim).claim_no != first.claim_no
    with pytest.raises(DuplicateReceiptError):  # 다시 올린 것이 살아 있는 동안은 막는다
        store.add(claim)


def test_DB_낙관적_락() -> None:
    assert DSN is not None
    store = PostgresClaimStore(DSN)
    claim = store.add(Claim("", "kim", "영업팀", "meal", 180_000, "r-1124", False, ""))
    entry = HistoryEntry(claim.claim_no, "approve", "lee", "submitted", "approved")
    assert store.change_status(claim.claim_no, 1, "approved", entry).version == 2
    with pytest.raises(ConflictError):
        store.change_status(claim.claim_no, 1, "rejected", entry)
    # 진 쪽의 이력은 남지 않는다
    assert [h.action for h in store.history(claim.claim_no)] == ["submit", "approve"]


def test_DB_결재_이력은_고치거나_지울_수_없다() -> None:
    assert DSN is not None
    store = PostgresClaimStore(DSN)
    claim = store.add(Claim("", "kim", "영업팀", "meal", 180_000, "r-1124", False, ""))
    assert [h.action for h in store.history(claim.claim_no)] == ["submit"]
    with (
        psycopg.connect(DSN) as conn,
        pytest.raises(psycopg.errors.RaiseException, match="고치거나"),
    ):
        conn.execute("UPDATE approval_history SET actor = 'lee'")
