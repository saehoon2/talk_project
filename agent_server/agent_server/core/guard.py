"""데모 보호: 한 사람이 너무 자주 묻지 못하게(요청 제한), 두뇌를 하루에 정한 만큼만(일일 한도).

둘 다 '열쇠별로 숫자 하나를 올리고, 정한 시간이 지나면 사라지는' 계수기(Counter) 위에서 동작한다.
서버가 한 대면 메모리 계수기로 충분하고, 여러 대면 Redis 계수기로 바꿔 끼운다(같은 숫자를 봐야 함).
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from agent_server.core.llm.base import LLM, LLMError, LLMReply, Message, ToolInfo

Clock = Callable[[], float]  # 지금 시각(유닉스 초)을 돌려주는 함수. 시험에서는 가짜 시계를 넣는다


class Counter(Protocol):
    def incr(self, key: str, ttl_seconds: int) -> int: ...  # 1 올리고, 올린 뒤의 값을 돌려준다


class MemoryCounter:
    def __init__(self, clock: Clock = time.time) -> None:
        self._clock = clock
        self._values: dict[str, tuple[int, float]] = {}  # 열쇠 → (값, 사라질 시각)

    def incr(self, key: str, ttl_seconds: int) -> int:
        now = self._clock()
        value, expires = self._values.get(key, (0, now + ttl_seconds))
        if expires <= now:  # 시간이 지난 열쇠는 0부터 다시
            value, expires = 0, now + ttl_seconds
        self._values[key] = (value + 1, expires)
        return value + 1


class RedisCounter:
    """여러 서버가 함께 보는 계수기. INCR(1 올리기)과 EXPIRE(사라질 시간)를 한 번에 보낸다."""

    def __init__(self, redis: RedisLike) -> None:
        self._redis = redis

    def incr(self, key: str, ttl_seconds: int) -> int:
        pipe = self._redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, ttl_seconds, nx=True)  # 처음 만들 때만 시간을 건다
        value, _ = pipe.execute()
        return value


class RedisLike(Protocol):
    def pipeline(self) -> PipelineLike: ...


class PipelineLike(Protocol):
    def incr(self, name: str) -> object: ...

    def expire(self, name: str, time: int, nx: bool = False) -> object: ...

    def execute(self) -> list[int]: ...  # [INCR 결과, EXPIRE 결과]


class RateLimiter:
    """창(window) 하나마다 한 사람이 limit번까지. 예: 60초에 20번."""

    def __init__(self, counter: Counter, limit: int, window: int, clock: Clock = time.time) -> None:
        self._counter = counter
        self._limit = limit
        self._window = window
        self._clock = clock

    def allow(self, user_id: str) -> bool:
        slot = int(self._clock() // self._window)  # 지금이 몇 번째 창인지
        return self._counter.incr(f"rate:{user_id}:{slot}", self._window) <= self._limit


class BudgetLLM:
    """두뇌를 감싸 하루 호출 수를 센다. 한도를 넘으면 LLMError → 루프가 '지금은 답할 수 없어요'."""

    def __init__(
        self, llm: LLM, counter: Counter, daily_calls: int, clock: Clock = time.time
    ) -> None:
        self._llm = llm
        self._counter = counter
        self._daily_calls = daily_calls
        self._clock = clock

    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply:
        day = datetime.fromtimestamp(self._clock(), UTC).strftime("%Y-%m-%d")
        if self._counter.incr(f"llm:{day}", 2 * 24 * 60 * 60) > self._daily_calls:
            raise LLMError("오늘의 두뇌 호출 한도를 넘었습니다")
        return self._llm.propose(history, tools)
