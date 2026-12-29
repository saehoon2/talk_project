"""채팅 규칙. WebSocket을 모른다 — 받은 이벤트를 저장하고, 누구에게 알릴지만 정한다.

저장은 DB의 답을 기다리는 일이라 작업 스레드에서 한다. 한 사람의 저장이 늦어도 다른 사람의 대화는
멈추지 않는다. 대신 순서가 뒤바뀌지 않게, 한 대화 안에서는 저장과 전달을 하나씩 차례로 한다.
"""

import asyncio
from weakref import WeakValueDictionary

from shared.chat import (
    ErrorEvent,
    MessageEvent,
    MessageOut,
    ReadEvent,
    ReadReceiptEvent,
    SendEvent,
)
from shared.notify import ASSISTANT

from message_server.hub import ConnectionHub
from message_server.store import ChatStore


class ChatService:
    def __init__(self, store: ChatStore, hub: ConnectionHub) -> None:
        self._store = store
        self._hub = hub
        self._locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()

    def _turn(self, conversation_id: int) -> asyncio.Lock:
        """대화마다 하나인 차례표. 쓰는 사람이 없으면 저절로 사라진다."""
        return self._locks.setdefault(conversation_id, asyncio.Lock())

    async def send(self, sender: str, event: SendEvent) -> None:
        if event.to == sender:
            await self._hub.send(sender, ErrorEvent(detail="자기 자신에게는 보낼 수 없습니다"))
            return
        conversation_id = await asyncio.to_thread(self._store.direct_conversation, sender, event.to)
        async with self._turn(conversation_id):
            message, created = await asyncio.to_thread(
                self._store.add_message, conversation_id, sender, event.body, event.client_id
            )
            # 보낸 사람의 모든 창에 '저장됐다'는 확인을 보낸다 (client_id로 자기 메시지를 알아봄)
            await self._hub.send(sender, MessageEvent(message=message, client_id=event.client_id))
            if created:  # 같은 메시지를 다시 보낸 경우에는 상대에게 또 보내지 않는다
                await self._hub.send(event.to, MessageEvent(message=message))

    async def read(self, reader: str, event: ReadEvent) -> None:
        members = await asyncio.to_thread(self._store.members, event.conversation_id)
        if members is None or reader not in members:
            await self._hub.send(reader, ErrorEvent(detail="참여하지 않은 대화입니다"))
            return
        peer = members[1] if members[0] == reader else members[0]
        receipt = ReadReceiptEvent(
            conversation_id=event.conversation_id, reader=reader, up_to=event.up_to
        )
        async with self._turn(event.conversation_id):
            await asyncio.to_thread(
                self._store.mark_read, event.conversation_id, reader, event.up_to
            )
            await self._hub.send(peer, receipt)

    async def notify(self, to: str, body: str, notice_id: str) -> MessageOut:
        """업무도우미의 알림을 업무도우미와 그 사람의 대화에 저장하고 실시간으로 밀어 준다."""
        conversation_id = await asyncio.to_thread(self._store.direct_conversation, ASSISTANT, to)
        async with self._turn(conversation_id):
            message, created = await asyncio.to_thread(
                self._store.add_message, conversation_id, ASSISTANT, body, notice_id
            )
            if created:  # 같은 notice_id로 다시 와도 한 번만 전달한다
                await self._hub.send(to, MessageEvent(message=message))
        return message
