"""4권 PostgreSQL 시험 (HTK_TEST_AGENT_DSN이 없으면 건너뛴다): pgvector 색인."""

import os

import psycopg
import pytest
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.pg_index import PostgresPolicyIndex
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex

DSN = os.environ.get("HTK_TEST_AGENT_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="HTK_TEST_AGENT_DSN이 없어 DB 테스트를 건너뜀")


@pytest.fixture(autouse=True)
def clean() -> None:
    assert DSN is not None
    with psycopg.connect(DSN) as conn:
        conn.execute("TRUNCATE policy_chunks RESTART IDENTITY")


def test_pgvector_검색은_메모리_색인과_같은_답() -> None:
    assert DSN is not None
    index = PostgresPolicyIndex(DSN, HashEmbedder())
    assert index.rebuild(CLAUSES) == len(CLAUSES)
    question = "출장 숙박비 한도가 얼마야?"
    pg = [(h.clause.cite, round(h.score, 2)) for h in index.search(question)]
    memory = MemoryPolicyIndex(CLAUSES, HashEmbedder()).search(question)
    assert pg == [(h.clause.cite, round(h.score, 2)) for h in memory]
