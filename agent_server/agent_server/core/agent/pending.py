"""대기 행동: 사람의 확인이 필요해 실행하지 않고 맡겨 둔 도구 호출. 버튼을 누르면 꺼내 실행한다."""

import secrets
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class PendingAction:
    action_id: str  # 앱 버튼이 보내는 값 (추측하기 어려운 무작위 번호)
    user_id: str  # 이 행동의 주인. 주인만 확인·거절할 수 있다
    tool: str
    args: dict[str, Any]
    decision: str  # need_confirm(L2) 또는 need_human(L3)


def new_action_id() -> str:
    return f"act_{secrets.token_hex(8)}"


class PendingStore(Protocol):
    def add(self, action: PendingAction) -> None: ...

    def take(self, action_id: str, user_id: str) -> PendingAction | None: ...  # 꺼내면서 지운다


class MemoryPendingStore:
    """테스트·연습용. 서버를 끄면 맡겨 둔 행동이 사라진다."""

    def __init__(self) -> None:
        self._items: dict[str, PendingAction] = {}

    def add(self, action: PendingAction) -> None:
        self._items[action.action_id] = action

    def take(self, action_id: str, user_id: str) -> PendingAction | None:
        action = self._items.get(action_id)
        if action is None or action.user_id != user_id:
            return None  # 없는 행동이거나, 남의 행동
        return self._items.pop(action_id)
