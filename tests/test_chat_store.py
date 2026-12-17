from message_server.store import MemoryChatStore


def test_두_사람의_대화는_순서와_관계없이_하나다() -> None:
    store = MemoryChatStore()
    first = store.direct_conversation("kim", "lee")
    assert store.direct_conversation("lee", "kim") == first
    assert store.direct_conversation("kim", "park") != first
    assert store.members(first) == ("kim", "lee")


def test_같은_client_id로_다시_보내면_한_번만_저장한다() -> None:
    store = MemoryChatStore()
    conversation = store.direct_conversation("kim", "lee")
    first, created = store.add_message(conversation, "kim", "안녕하세요", "c-1")
    again, created_again = store.add_message(conversation, "kim", "안녕하세요", "c-1")
    assert (created, created_again) == (True, False)
    assert again == first
    assert len(store.messages(conversation, None, 30)) == 1


def test_이전_대화는_before보다_앞선_것을_limit개씩() -> None:
    store = MemoryChatStore()
    conversation = store.direct_conversation("kim", "lee")
    for n in range(1, 8):
        store.add_message(conversation, "kim", f"메시지 {n}", f"c-{n}")
    latest = store.messages(conversation, None, 3)
    assert [m.body for m in latest] == ["메시지 5", "메시지 6", "메시지 7"]
    older = store.messages(conversation, latest[0].id, 3)
    assert [m.body for m in older] == ["메시지 2", "메시지 3", "메시지 4"]


def test_안_읽은_수는_상대가_보낸_것만_센다() -> None:
    store = MemoryChatStore()
    conversation = store.direct_conversation("kim", "lee")
    store.add_message(conversation, "kim", "하나", "c-1")
    store.add_message(conversation, "kim", "둘", "c-2")
    last, _ = store.add_message(conversation, "lee", "네", "c-3")
    assert store.conversations("lee")[0].unread == 0  # 답장했으면 그 앞은 읽은 것
    assert store.conversations("kim")[0].unread == 1
    store.mark_read(conversation, "kim", last.id)
    assert store.conversations("kim")[0].unread == 0
    store.mark_read(conversation, "kim", 1)  # 읽은 위치는 뒤로 가지 않는다
    assert store.conversations("kim")[0].unread == 0


def test_대화_목록은_최근_메시지_순서() -> None:
    store = MemoryChatStore()
    with_lee = store.direct_conversation("kim", "lee")
    with_park = store.direct_conversation("kim", "park")
    store.add_message(with_lee, "lee", "먼저", "c-1")
    store.add_message(with_park, "park", "나중", "c-2")
    assert [c.peer for c in store.conversations("kim")] == ["park", "lee"]
    assert store.conversations("choi") == []
