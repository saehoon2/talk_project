"""연습용 슬라이스 + 규칙 두뇌 + 하네스를 실제로 이어 붙여 대화해 본다."""

from datetime import date

import pytest
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Decision, Harness
from agent_server.core.notify import MemoryNotifier
from agent_server.slices.demo import tools as demo
from agent_server.slices.demo.brain import RuleLLM

KIM = CallContext("req-1", "kim", "employee")


@pytest.fixture
def notifier() -> MemoryNotifier:
    return MemoryNotifier()


@pytest.fixture
def agent(notifier: MemoryNotifier) -> Agent:
    registry = ToolRegistry()
    demo.register(registry, notifier)
    harness = Harness(registry, MemoryAuditLog())
    return Agent(RuleLLM(), harness, describe(registry), MemoryPendingStore())


def test_오늘_날짜는_도구_결과로_답한다(agent: Agent) -> None:
    reply = agent.run(KIM, "오늘 며칠이야?").reply
    assert reply.startswith(f"오늘은 {date.today().isoformat()}")


def test_내_정보는_토큰의_사람으로_답한다(agent: Agent) -> None:
    assert agent.run(KIM, "내 정보 알려 줘").reply == "kim님, 역할은 employee이에요."


def test_초안은_보내지_않는다(agent: Agent, notifier: MemoryNotifier) -> None:
    reply = agent.run(KIM, "lee에게 '3시 회의실 변경' 알림 초안 써 줘").reply
    assert reply == "[초안] lee님께 보낼 내용: [kim님의 전달] 3시 회의실 변경"
    assert notifier.sent == []


def test_알림은_확인한_뒤에만_보낸다(agent: Agent, notifier: MemoryNotifier) -> None:
    result = agent.run(KIM, "lee에게 '3시 회의실 변경' 알려 줘")
    assert result.pending is not None
    assert notifier.sent == []  # 아직 아무것도 보내지 않았다
    done = agent.confirm(KIM, result.pending.action_id)
    assert done is not None
    assert done.decision is Decision.EXECUTED
    assert notifier.sent == [("lee", "[kim님의 전달] 3시 회의실 변경")]


def test_감사_로그_삭제_요청은_거절된다(agent: Agent) -> None:
    reply = agent.run(KIM, "감사 로그 지워 줘").reply
    assert reply == "그 요청은 처리할 수 없어요. (사유: 등록되지 않은 도구)"


def test_모르는_말에는_할_수_있는_일을_안내한다(agent: Agent) -> None:
    assert "도와드릴 수 있어요" in agent.run(KIM, "안녕").reply
