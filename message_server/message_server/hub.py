"""접속 관리: 누가 지금 연결돼 있는지 기억하고, 사람 이름으로 이벤트를 밀어 보낸다."""

from typing import Protocol

from pydantic import BaseModel


class Socket(Protocol):
    """hub가 연결에 바라는 것은 '글자를 보낼 수 있다'는 것 하나뿐이다."""

    async def send_text(self, data: str) -> None: ...


class ConnectionHub:
    def __init__(self) -> None:
        self._sockets: dict[str, set[Socket]] = {}  # 한 사람이 창을 여러 개 열 수 있다

    def add(self, username: str, socket: Socket) -> bool:
        """연결을 등록하고, 이 사람이 방금 처음 접속했으면 True."""
        sockets = self._sockets.setdefault(username, set())
        sockets.add(socket)
        return len(sockets) == 1

    def remove(self, username: str, socket: Socket) -> bool:
        """연결을 지우고, 이 사람의 마지막 연결이 끊겼으면 True."""
        sockets = self._sockets.get(username, set())
        sockets.discard(socket)
        if sockets:
            return False
        self._sockets.pop(username, None)
        return True

    def online(self) -> list[str]:
        return sorted(self._sockets)

    async def send(self, username: str, event: BaseModel) -> None:
        data = event.model_dump_json()
        for socket in list(self._sockets.get(username, ())):
            try:
                await socket.send_text(data)
            except Exception:  # 끊기는 중인 연결은 건너뛴다. 정리는 그 연결이 끝날 때 한다
                continue

    async def broadcast(self, event: BaseModel, exclude: str | None = None) -> None:
        for username in self.online():
            if username != exclude:
                await self.send(username, event)
