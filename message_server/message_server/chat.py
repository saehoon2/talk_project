"""채팅 규칙. WebSocket을 모른다 — 받은 이벤트를 저장하고, 누구에게 알릴지만 정한다."""

from shared.chat import ErrorEvent, MessageEvent, SendEvent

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
