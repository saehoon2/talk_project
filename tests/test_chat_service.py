"""채팅 규칙 시험: 저장이 느려도 다른 대화는 멈추지 않고, 한 대화의 순서는 지켜진다."""

import asyncio
import json
import time

from message_server.chat import ChatService
from message_server.hub import ConnectionHub
from message_server.store import MemoryChatStore
from shared.chat import MessageOut, SendEvent


class SlowStore(MemoryChatStore):
    """'느림'이라고 쓴 메시지는 저장한 뒤 답이 늦게 온다 (DB가 바쁜 상황)."""

    def add_message(
        self, conversation_id: int, sender: str, body: str, client_id: str
    ) -> tuple[MessageOut, bool]:
        saved = super().add_message(conversation_id, sender, body, client_id)
        if body == "느림":
            time.sleep(0.3)
        return saved


class Window:
    def __init__(self) -> None:
        self.bodies: list[str] = []

    async def send_text(self, data: str) -> None:
        self.bodies.append(json.loads(data)["message"]["body"])


def talk(second: tuple[str, str]) -> list[str]:
    """kim이 lee에게 '느림'을 보낸 직후 second(보낸 사람, 받는 사람)가 '빠름'을 보낸다."""

    async def run() -> list[str]:
        hub, window = ConnectionHub(), Window()
        hub.add("lee", window)
        chat = ChatService(SlowStore(), hub)
        slow = asyncio.create_task(
            chat.send("kim", SendEvent(to="lee", body="느림", client_id="1"))
        )
        await asyncio.sleep(0.1)
        sender, to = second
        await asyncio.gather(slow, chat.send(sender, SendEvent(to=to, body="빠름", client_id="2")))
        return window.bodies

    return asyncio.run(run())


def test_다른_대화는_느린_저장을_기다리지_않는다() -> None:
    assert talk(("park", "lee")) == ["빠름", "느림"]


def test_한_대화_안에서는_저장된_순서대로_전달한다() -> None:
    assert talk(("lee", "kim")) == ["느림", "빠름"]
