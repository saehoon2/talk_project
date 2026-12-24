"""알림 보내기 창구. 도구는 '누구에게 무엇을'만 말하고, 어떻게 전달되는지는 모른다."""

from typing import Protocol


class NotifyError(Exception):
    """알림을 전달하지 못함 (메시지 서버가 꺼졌거나 거절함)."""


class Notifier(Protocol):
    def notify(self, to: str, body: str) -> int: ...  # 전달된 메시지 번호를 돌려준다


class MemoryNotifier:
    """테스트·연습용: 보내지 않고 sent에 모아 둔다."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def notify(self, to: str, body: str) -> int:
        self.sent.append((to, body))
        return len(self.sent)
