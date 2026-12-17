import asyncio

from message_server.hub import ConnectionHub
from shared.chat import PresenceEvent


class FakeSocket:
    """send_text만 흉내 내는 가짜 연결. 받은 글자를 sent에 모은다."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_text(self, data: str) -> None:
        self.sent.append(data)


def test_첫_연결과_마지막_연결을_알려_준다() -> None:
    hub = ConnectionHub()
    window1, window2 = FakeSocket(), FakeSocket()
    assert hub.add("kim", window1) is True  # 처음 접속
    assert hub.add("kim", window2) is False  # 창을 하나 더 열었을 뿐
    assert hub.online() == ["kim"]
    assert hub.remove("kim", window1) is False  # 아직 창 하나가 남음
    assert hub.remove("kim", window2) is True  # 이제 완전히 나감
    assert hub.online() == []


def test_사람_이름으로_보내면_그_사람의_모든_창에_간다() -> None:
    hub = ConnectionHub()
    window1, window2, other = FakeSocket(), FakeSocket(), FakeSocket()
    hub.add("kim", window1)
    hub.add("kim", window2)
    hub.add("lee", other)
    asyncio.run(hub.send("kim", PresenceEvent(username="lee", online=True)))
    assert window1.sent == window2.sent == ['{"type":"presence","username":"lee","online":true}']
    assert other.sent == []


def test_broadcast는_제외한_사람만_빼고_보낸다() -> None:
    hub = ConnectionHub()
    kim, lee = FakeSocket(), FakeSocket()
    hub.add("kim", kim)
    hub.add("lee", lee)
    asyncio.run(hub.broadcast(PresenceEvent(username="kim", online=True), exclude="kim"))
    assert (len(kim.sent), len(lee.sent)) == (0, 1)
