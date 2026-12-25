"""4권 업무 흐름을 대화로 끝까지: 규정 질문 → 청구 → 팀장 승인 → 재무 승인 → 알림 (S2~S9)."""

import pytest
from agent_server.brain import WorkRuleLLM
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Harness
from agent_server.core.notify import MemoryNotifier
from agent_server.slices.demo import tools as demo
from agent_server.slices.policy_qa import tools as policy_qa
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex

KIM = CallContext("r-kim", "kim", "employee")


@pytest.fixture
def agent() -> Agent:
    registry = ToolRegistry()
    demo.register(registry, MemoryNotifier())
    policy_qa.register(registry, MemoryPolicyIndex(CLAUSES, HashEmbedder()))
    return Agent(
        WorkRuleLLM(), Harness(registry, MemoryAuditLog()), describe(registry), MemoryPendingStore()
    )


def test_S2_규정_질문은_근거와_함께(agent: Agent) -> None:
    reply = agent.run(KIM, "출장 숙박비 한도가 얼마야?").reply
    assert "출장규정 제7조 2항: 숙박비 한도는 1박에 서울·광역시 15만 원" in reply
    assert "찾지 못했어요" in agent.run(KIM, "주차장 이용 규정 알려 줘").reply


def test_규정이_아닌_말은_3권_두뇌가_답한다(agent: Agent) -> None:
    assert agent.run(KIM, "내 정보 알려 줘").reply == "kim님, 역할은 employee이에요."
