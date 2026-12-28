"""대화 기억: 앞에서 한 말을 이어 가도록, 사람마다 최근 대화 몇 번을 들고 있는다.

가린 글자만 담고 도구 결과 원문은 담지 않는다. 서버를 끄거나 30분이 지나면 잊는다.
"""

import time
from collections import defaultdict, deque
from collections.abc import Callable

from agent_server.core.llm.base import Message

MAX_TURNS = 6
TTL_SECONDS = 30 * 60


class MemoryConversations:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._turns: dict[str, deque[tuple[float, str, str]]] = defaultdict(
            lambda: deque(maxlen=MAX_TURNS)
        )

    def recall(self, user_id: str) -> list[Message]:
        oldest = self._clock() - TTL_SECONDS
        found: list[Message] = []
        for at, said, answered in self._turns[user_id]:
            if at >= oldest:
                found += [Message("user", said), Message("assistant", answered)]
        return found

    def remember(self, user_id: str, said: str, answered: str) -> None:
        self._turns[user_id].append((self._clock(), said, answered))
