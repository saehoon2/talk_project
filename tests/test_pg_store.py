"""실제 PostgreSQL이 있을 때만 실행한다: HTK_TEST_MESSAGING_DSN이 없으면 건너뛴다."""

import os
from collections.abc import Iterator

import psycopg
import pytest
from message_server.pg_store import PostgresChatStore

DSN = os.environ.get("HTK_TEST_MESSAGING_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="HTK_TEST_MESSAGING_DSN이 없어 DB 테스트를 건너뜀")


@pytest.fixture
def store() -> Iterator[PostgresChatStore]:
    assert DSN is not None
    with psycopg.connect(DSN) as conn:  # 테스트마다 빈 표에서 시작 (지우는 순서: 참조하는 표부터)
        conn.execute("TRUNCATE read_marks, messages, conversations RESTART IDENTITY")
    store = PostgresChatStore(DSN)
    yield store
    store.close()


def test_DB도_두_사람의_대화는_하나(store: PostgresChatStore) -> None:
    first = store.direct_conversation("lee", "kim")
    assert store.direct_conversation("kim", "lee") == first
    assert store.members(first) == ("kim", "lee")
    assert store.members(999) is None


def test_DB도_같은_client_id는_한_번만(store: PostgresChatStore) -> None:
    conversation = store.direct_conversation("kim", "lee")
    first, created = store.add_message(conversation, "kim", "안녕하세요", "c-1")
    again, created_again = store.add_message(conversation, "kim", "안녕하세요", "c-1")
    assert (created, created_again) == (True, False)
    assert again == first


def test_DB_이전_대화와_안_읽은_수(store: PostgresChatStore) -> None:
    conversation = store.direct_conversation("kim", "lee")
    for n in range(1, 6):
        store.add_message(conversation, "kim", f"메시지 {n}", f"c-{n}")
    latest = store.messages(conversation, None, 2)
    assert [m.body for m in latest] == ["메시지 4", "메시지 5"]
    older = store.messages(conversation, latest[0].id, 2)
    assert [m.body for m in older] == ["메시지 2", "메시지 3"]
    [summary] = store.conversations("lee")
    assert (summary.peer, summary.unread) == ("kim", 5)
    assert summary.last_message is not None
    assert summary.last_message.body == "메시지 5"
    store.mark_read(conversation, "lee", latest[-1].id)
    store.mark_read(conversation, "lee", 1)  # 뒤로 가지 않는다
    assert store.conversations("lee")[0].unread == 0


def test_메시지가_없는_대화도_목록에_나온다(store: PostgresChatStore) -> None:
    store.direct_conversation("kim", "park")
    [summary] = store.conversations("park")
    assert summary.last_message is None
    assert summary.unread == 0


def test_끊긴_연결은_버리고_다시_붙는다(store: PostgresChatStore) -> None:
    store.direct_conversation("kim", "lee")
    assert DSN is not None
    with psycopg.connect(DSN) as conn:  # DB가 다시 켜진 상황: 풀에 있던 연결을 모두 끊는다
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
            " WHERE usename = current_user AND pid <> pg_backend_pid()"
        )
    assert store.members(1) == ("kim", "lee")
