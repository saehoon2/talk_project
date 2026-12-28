"""대기 행동: 사람의 확인이 필요해 실행하지 않고 맡겨 둔 도구 호출. 버튼을 누르면 꺼내 실행한다."""

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

TTL_SECONDS = 24 * 60 * 60  # 하루가 지난 확인 버튼은 누를 수 없다. 그사이 사정이 바뀌었을 수 있다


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

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._items: dict[str, tuple[PendingAction, float]] = {}

    def add(self, action: PendingAction) -> None:
        self._items = {k: v for k, v in self._items.items() if self._fresh(v[1])}
        self._items[action.action_id] = (action, self._clock())

    def take(self, action_id: str, user_id: str) -> PendingAction | None:
        action, at = self._items.get(action_id, (None, 0.0))
        if action is None or action.user_id != user_id or not self._fresh(at):
            return None  # 없는 행동이거나, 남의 행동이거나, 하루가 지난 행동
        del self._items[action_id]
        return action

    def _fresh(self, at: float) -> bool:
        return self._clock() - at < TTL_SECONDS
