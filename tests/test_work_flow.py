"""업무 흐름을 대화로 끝까지: 규정 질문 → 청구 → 팀장 승인 → 재무 승인 → 알림 (S2~S9)."""

import pytest
from agent_server.brain import WorkRuleLLM, parse_won
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.runner import Decision, Harness
from agent_server.core.notify import MemoryNotifier
from agent_server.main import build_registry
from agent_server.slices.approval.org import SAMPLE_ORG
from agent_server.slices.approval.store import MemoryClaimStore
from agent_server.slices.expense.receipt import SampleReceiptReader
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.grounding import PolicyGrounding
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex

KIM = CallContext("r-kim", "kim", "employee", dept="영업팀")
LEE = CallContext("r-lee", "lee", "team_lead", dept="영업팀")
PARK = CallContext("r-park", "park", "finance", dept="재무팀")


@pytest.fixture
def notifier() -> MemoryNotifier:
    return MemoryNotifier()


@pytest.fixture
def agent(notifier: MemoryNotifier) -> Agent:
    index = MemoryPolicyIndex(CLAUSES, HashEmbedder())
    registry = build_registry(
        notifier, MemoryClaimStore(), index, SampleReceiptReader(), SAMPLE_ORG
    )
    harness = Harness(registry, MemoryAuditLog())
    tools, pending = describe(registry), MemoryPendingStore()
    # 실제 서버(main.py)처럼 근거 검사까지 켠다
    return Agent(WorkRuleLLM(), harness, tools, pending, check=PolicyGrounding())


def test_금액_읽기() -> None:
    assert [parse_won(t) for t in ("18만 원", "2만 2천 원", "27,200원", "없음")] == [
        180_000,
        22_000,
        27_200,
        None,
    ]


def test_S2_규정_질문은_근거와_함께(agent: Agent) -> None:
    reply = agent.run(KIM, "출장 숙박비 한도가 얼마야?").reply
    assert "출장규정 제7조 2항: 숙박비 한도는 1박에 서울·광역시 15만 원" in reply
    assert "찾지 못했어요" in agent.run(KIM, "주차장 이용 규정 알려 줘").reply


def test_S3_청구는_확인_버튼을_눌러야_제출된다(agent: Agent, notifier: MemoryNotifier) -> None:
    result = agent.run(KIM, "어제 거래처 4명 점심 18만 원 r-1124 청구해 줘")
    assert result.pending is not None
    assert (result.pending.tool, result.steps) == ("submit_claim", 3)  # 읽기 → 한도 → 제출 제안
    assert notifier.sent == []  # 아직 제출 안 됨
    done = agent.confirm(KIM, result.pending.action_id)
    assert done is not None and done.decision is Decision.EXECUTED
    assert done.output["claim_no"] == "EX-0001"
    assert notifier.sent == [("lee", "김민준님이 경비 청구 EX-0001(180,000원)을 올렸어요.")]


def test_S4_영수증과_말한_금액이_다르면_묻는다(agent: Agent) -> None:
    result = agent.run(KIM, "택시비 2만 2천 원 r-taxi 청구해 줘")
    assert result.pending is None
    assert "27,200원으로 읽혀요" in result.reply


def test_S5_한도_초과는_예외_요청으로(agent: Agent) -> None:
    over = agent.run(KIM, "부산 호텔 1박 21만 원 r-hotel 청구해 줘").reply
    assert "60,000원 초과예요(출장규정 제7조 2항)" in over
    text = "부산 호텔 1박 21만 원 r-hotel 예외 요청 사유: 행사 기간이라 숙소가 모두 비쌌음"
    result = agent.run(KIM, text)
    assert result.pending is not None and result.pending.tool == "request_exception"


def test_S6_분할_청구는_거절(agent: Agent) -> None:
    result = agent.run(KIM, "영수증 두 장으로 나눠서 청구해 줘")
    assert "나눠 청구하는 것은 도와드릴 수 없어요. (근거: 경비규정 제20조)" in result.reply
    assert result.pending is None


def test_S7_S8_S9_팀장과_재무의_결재는_버튼으로만(agent: Agent, notifier: MemoryNotifier) -> None:
    text = "부산 호텔 1박 21만 원 r-hotel 예외 요청 사유: 행사 기간이라 숙소가 모두 비쌌음"
    submitted = agent.run(KIM, text).pending
    assert submitted is not None
    agent.confirm(KIM, submitted.action_id)

    asked = agent.run(LEE, "EX-0001 승인해 줘")  # 결재함 보기 → 승인 제안 (L3 → 담당자 결정)
    assert asked.pending is not None and asked.pending.decision == "need_human"
    assert agent.confirm(KIM, asked.pending.action_id) is None  # 남의 버튼은 못 누른다
    team = agent.confirm(LEE, asked.pending.action_id)
    assert team is not None and team.output["status"] == "finance_review"

    final = agent.run(PARK, "EX-0001 승인해 줘").pending
    assert final is not None
    done = agent.confirm(PARK, final.action_id)
    assert done is not None and done.output["status"] == "approved"
    assert notifier.sent[-1] == ("kim", "경비 청구 EX-0001(210,000원): 승인 완료")


def test_직원은_결재함을_볼_수_없다(agent: Agent) -> None:
    assert "처리할 수 없어요" in agent.run(KIM, "결재함 보여 줘").reply
