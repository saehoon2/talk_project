"""데모 보호 시험: 가짜 시계로 시간을 흘려보내며 요청 제한·일일 한도를 확인한다."""

from collections.abc import Callable

import fakeredis
from agent_server.api import create_app
from agent_server.core.agent.loop import UNAVAILABLE, Agent, describe
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.guard import BudgetLLM, MemoryCounter, RateLimiter, RedisCounter
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Harness
from agent_server.core.notify import MemoryNotifier
from agent_server.slices.approval.org import SAMPLE_ORG
from agent_server.slices.demo import tools as demo
from agent_server.slices.demo.brain import RuleLLM
from fastapi.testclient import TestClient


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0  # 2027년 1월의 어느 순간

    def __call__(self) -> float:
        return self.now


def test_메모리_계수기는_시간이_지나면_0부터() -> None:
    clock = FakeClock()
    counter = MemoryCounter(clock)
    assert [counter.incr("k", 60) for _ in range(3)] == [1, 2, 3]
    clock.now += 61
    assert counter.incr("k", 60) == 1


def test_Redis_계수기도_같은_약속을_지킨다() -> None:
    counter = RedisCounter(fakeredis.FakeRedis())  # 진짜 Redis 대신 메모리에서 흉내 내는 가짜
    assert [counter.incr("k", 60) for _ in range(3)] == [1, 2, 3]


def test_한_사람이_1분에_3번까지() -> None:
    clock = FakeClock()
    limiter = RateLimiter(MemoryCounter(clock), limit=3, window=60, clock=clock)
    assert [limiter.allow("kim") for _ in range(4)] == [True, True, True, False]
    assert limiter.allow("lee") is True  # 다른 사람은 따로 센다
    clock.now += 60
    assert limiter.allow("kim") is True  # 다음 1분


def build(limiter: RateLimiter | None, daily_calls: int, public_key: bytes) -> TestClient:
    registry = ToolRegistry()
    demo.register(registry, MemoryNotifier())
    llm = BudgetLLM(RuleLLM(), MemoryCounter(), daily_calls)
    agent = Agent(
        llm, Harness(registry, MemoryAuditLog()), describe(registry), MemoryPendingStore()
    )
    return TestClient(create_app(public_key, agent, SAMPLE_ORG, limiter))


def test_너무_잦으면_429(public_key: bytes, token_for: Callable[[str], str]) -> None:
    http = build(RateLimiter(MemoryCounter(), limit=2, window=60), 100, public_key)
    kim = {"Authorization": f"Bearer {token_for('kim')}"}
    codes = [
        http.post("/agent/chat", json={"text": "내 정보"}, headers=kim).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 429]


def test_하루_두뇌_호출_한도를_넘으면_답하지_않는다(
    public_key: bytes, token_for: Callable[[str], str]
) -> None:
    http = build(None, 2, public_key)  # 하루 2번까지 (말 한 번에 두뇌를 1~2번 부른다)
    kim = {"Authorization": f"Bearer {token_for('kim')}"}
    first = http.post("/agent/chat", json={"text": "내 정보"}, headers=kim).json()["reply"]
    second = http.post("/agent/chat", json={"text": "내 정보"}, headers=kim).json()["reply"]
    assert first == "kim님, 역할은 employee이에요."
    assert second == UNAVAILABLE
