"""대화 저장소. 채팅 규칙은 ChatStore라는 약속에만 기대고, 메모리인지 PostgreSQL인지 모른다."""

import threading
from datetime import UTC, datetime
from typing import Protocol

from shared.chat import ConversationOut, MessageOut


class ChatStore(Protocol):
    def direct_conversation(self, a: str, b: str) -> int: ...

    def members(self, conversation_id: int) -> tuple[str, str] | None: ...

    def add_message(
        self, conversation_id: int, sender: str, body: str, client_id: str
    ) -> tuple[MessageOut, bool]: ...

    def messages(
        self, conversation_id: int, before: int | None, limit: int
    ) -> list[MessageOut]: ...

    def mark_read(self, conversation_id: int, username: str, up_to: int) -> None: ...

    def conversations(self, username: str) -> list[ConversationOut]: ...

    def close(self) -> None: ...  # 서버가 꺼질 때 연결을 정리한다


class MemoryChatStore:
    """테스트·연습용 저장소. 서버를 끄면 대화가 사라진다."""

    def __init__(self) -> None:
        self._lock = threading.RLock()  # 여러 작업 스레드가 함께 쓴다. 번호가 겹치지 않게
        self._pairs: dict[tuple[str, str], int] = {}  # (사람1, 사람2) → 대화 번호
        self._members: dict[int, tuple[str, str]] = {}  # 대화 번호 → (사람1, 사람2)
        self._messages: list[MessageOut] = []
        self._by_client_id: dict[tuple[str, str], MessageOut] = {}  # (보낸 사람, client_id)
        self._read_up_to: dict[tuple[int, str], int] = {}  # (대화 번호, 사람) → 읽은 위치

    def direct_conversation(self, a: str, b: str) -> int:
        pair = (min(a, b), max(a, b))  # (lee, kim)과 (kim, lee)는 같은 대화
        with self._lock:
            if pair not in self._pairs:
                new_id = len(self._pairs) + 1
                self._members[new_id] = pair
                self._pairs[pair] = new_id
            return self._pairs[pair]

    def members(self, conversation_id: int) -> tuple[str, str] | None:
        return self._members.get(conversation_id)

    def add_message(
        self, conversation_id: int, sender: str, body: str, client_id: str
    ) -> tuple[MessageOut, bool]:
        """메시지를 저장하고 (메시지, 새로 저장했는지)를 돌려준다."""
        key = (sender, client_id)
        with self._lock:
            if key in self._by_client_id:  # 같은 메시지를 다시 보냄 → 전에 저장한 것을 그대로
                return self._by_client_id[key], False
            message = MessageOut(
                id=len(self._messages) + 1,
                conversation_id=conversation_id,
                sender=sender,
                body=body,
                sent_at=datetime.now(UTC),
            )
            self._messages.append(message)
            self._by_client_id[key] = message
            self.mark_read(conversation_id, sender, message.id)  # 내가 보낸 메시지는 읽은 것
            return message, True

    def messages(self, conversation_id: int, before: int | None, limit: int) -> list[MessageOut]:
        """before 번호보다 앞선 메시지 중 가장 최근 limit개를 오래된 순서로."""
        found = [
            m
            for m in self._messages
            if m.conversation_id == conversation_id and (before is None or m.id < before)
        ]
        return found[-limit:]

    def mark_read(self, conversation_id: int, username: str, up_to: int) -> None:
        key = (conversation_id, username)
        with self._lock:
            self._read_up_to[key] = max(self._read_up_to.get(key, 0), up_to)  # 뒤로 가지 않는다

    def close(self) -> None:
        pass

    def conversations(self, username: str) -> list[ConversationOut]:
        result = []
        for conversation_id, pair in list(self._members.items()):
            if username not in pair:
                continue
            peer = pair[1] if pair[0] == username else pair[0]
            found = [m for m in self._messages if m.conversation_id == conversation_id]
            read_up_to = self._read_up_to.get((conversation_id, username), 0)
            unread = sum(1 for m in found if m.id > read_up_to and m.sender != username)
            last = found[-1] if found else None
            result.append(
                ConversationOut(id=conversation_id, peer=peer, last_message=last, unread=unread)
            )
        result.sort(key=lambda c: c.last_message.id if c.last_message else 0, reverse=True)
        return result
