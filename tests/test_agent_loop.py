"""에이전트 루프 시험. 대본 두뇌(ScriptedLLM)로 매번 같은 대화를 재현한다."""

import json
from typing import Any

import pytest
from agent_server.core.agent.loop import GAVE_UP, UNAVAILABLE, Agent, describe
from agent_server.core.agent.pending import TTL_SECONDS, MemoryPendingStore, PendingAction
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry, ToolSpec
from agent_server.core.harness.runner import Decision, Harness
from agent_server.core.llm.base import LLMError, LLMReply, Message, ToolCall, ToolInfo
from agent_server.core.llm.scripted import ScriptedLLM
from pydantic import BaseModel

KIM = CallContext("req-1", "kim", "employee")


class Note(BaseModel):
    text: str


def save(args: Note, ctx: CallContext) -> dict[str, Any]:
    return {"saved": args.text}


@pytest.fixture
def registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(ToolSpec("read_note", Level.L0, frozenset({"employee"}), Note, save, "읽기"))
    registry.register(
        ToolSpec("send_note", Level.L2, frozenset({"employee"}), Note, save, "보내기")
    )
    return registry


def make_agent(registry: ToolRegistry, replies: list[LLMReply]) -> tuple[Agent, ScriptedLLM]:
    llm = ScriptedLLM(replies)
    harness = Harness(registry, MemoryAuditLog())
    return Agent(llm, harness, describe(registry), MemoryPendingStore()), llm


def call(name: str, text: str) -> LLMReply:
    return LLMReply(tool_call=ToolCall(name, {"text": text}, call_id=f"call_{name}"))


def test_도구_결과를_LLM에_돌려주고_답을_받는다(registry: ToolRegistry) -> None:
    agent, llm = make_agent(registry, [call("read_note", "메모"), LLMReply(text="읽었어요")])
    result = agent.run(KIM, "메모 읽어 줘")
    assert (result.reply, result.pending, result.steps) == ("읽었어요", None, 2)
    tool_message = llm.seen[1][-1]  # 두 번째로 물을 때 마지막 기록 = 도구 결과
    assert tool_message.role == "tool"
    assert json.loads(tool_message.content)["output"] == {"saved": "메모"}


def test_LLM에는_개인정보를_가려서_보낸다(registry: ToolRegistry) -> None:
    agent, llm = make_agent(registry, [LLMReply(text="네")])
    agent.run(KIM, "010-1234-5678로 연락 주세요")
    assert llm.seen[0][0] == Message("user", "[전화번호]로 연락 주세요")


def test_확인이_필요하면_멈추고_버튼을_누르면_실행한다(registry: ToolRegistry) -> None:
    agent, _ = make_agent(registry, [call("send_note", "보고서 전달")])
    result = agent.run(KIM, "보고서 전달해 줘")
    assert result.pending is not None
    assert (result.reply, result.pending.decision) == ("사용자 확인 필요", "need_confirm")
    action_id = result.pending.action_id
    assert agent.confirm(CallContext("req-2", "lee", "employee"), action_id) is None  # 남의 버튼
    done = agent.confirm(CallContext("req-3", "kim", "employee"), action_id)
    assert done is not None
    assert done.decision is Decision.EXECUTED
    assert (
        agent.confirm(CallContext("req-4", "kim", "employee"), action_id) is None
    )  # 두 번은 안 됨


def test_거절하면_실행하지_않고_버린다(registry: ToolRegistry) -> None:
    agent, _ = make_agent(registry, [call("send_note", "보고서 전달")])
    result = agent.run(KIM, "보고서 전달해 줘")
    assert result.pending is not None
    assert agent.reject(KIM, result.pending.action_id) is True
    assert agent.confirm(KIM, result.pending.action_id) is None


def test_도구만_계속_부르면_최대_횟수에서_멈춘다(registry: ToolRegistry) -> None:
    agent, _ = make_agent(registry, [call("read_note", str(n)) for n in range(10)])
    result = agent.run(KIM, "계속")
    assert (result.reply, result.steps) == (GAVE_UP, 5)


class DownLLM:
    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply:
        raise LLMError("연결 실패")


def test_두뇌가_장애여도_친절하게_답한다(registry: ToolRegistry) -> None:
    agent = Agent(DownLLM(), Harness(registry, MemoryAuditLog()), [], MemoryPendingStore())
    assert agent.run(KIM, "안녕").reply == UNAVAILABLE


def test_도구_설명에는_Pydantic이_만든_입력_형식이_들어간다(registry: ToolRegistry) -> None:
    [read, send] = describe(registry)
    assert (read.name, read.description) == ("read_note", "읽기")
    assert read.parameters["properties"]["text"]["type"] == "string"
    assert send.parameters["required"] == ["text"]


def test_하루가_지난_확인은_누를_수_없다() -> None:
    now = [0.0]
    store = MemoryPendingStore(clock=lambda: now[0])
    for action_id in ("act_1", "act_2"):
        store.add(PendingAction(action_id, "kim", "submit_claim", {}, "need_confirm"))
    now[0] = TTL_SECONDS - 1
    assert store.take("act_1", "kim") is not None
    now[0] = TTL_SECONDS
    assert store.take("act_2", "kim") is None
