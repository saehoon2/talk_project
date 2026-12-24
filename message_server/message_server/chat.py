"""채팅 규칙. WebSocket을 모른다 — 받은 이벤트를 저장하고, 누구에게 알릴지만 정한다."""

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

    async def send(self, sender: str, event: SendEvent) -> None:
        if event.to == sender:
            await self._hub.send(sender, ErrorEvent(detail="자기 자신에게는 보낼 수 없습니다"))
            return
        conversation_id = self._store.direct_conversation(sender, event.to)
        message, created = self._store.add_message(
            conversation_id, sender, event.body, event.client_id
        )
        # 보낸 사람의 모든 창에 '저장됐다'는 확인을 보낸다 (client_id로 자기 메시지를 알아봄)
        await self._hub.send(sender, MessageEvent(message=message, client_id=event.client_id))
        if created:  # 같은 메시지를 다시 보낸 경우에는 상대에게 또 보내지 않는다
            await self._hub.send(event.to, MessageEvent(message=message))

    async def read(self, reader: str, event: ReadEvent) -> None:
        members = self._store.members(event.conversation_id)
        if members is None or reader not in members:
            await self._hub.send(reader, ErrorEvent(detail="참여하지 않은 대화입니다"))
            return
        self._store.mark_read(event.conversation_id, reader, event.up_to)
        peer = members[1] if members[0] == reader else members[0]
        receipt = ReadReceiptEvent(
            conversation_id=event.conversation_id, reader=reader, up_to=event.up_to
        )
        await self._hub.send(peer, receipt)

    async def notify(self, to: str, body: str, notice_id: str) -> MessageOut:
        """업무도우미의 알림을 업무도우미와 그 사람의 대화에 저장하고 실시간으로 밀어 준다."""
        conversation_id = self._store.direct_conversation(ASSISTANT, to)
        message, created = self._store.add_message(conversation_id, ASSISTANT, body, notice_id)
        if created:  # 같은 notice_id로 다시 와도 한 번만 전달한다
            await self._hub.send(to, MessageEvent(message=message))
        return message
