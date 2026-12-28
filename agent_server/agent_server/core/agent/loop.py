"""에이전트 루프: LLM 제안 → 하네스 판정 → 결과를 LLM에 돌려줌 → 반복.

확인이 필요한 행동(L2·L3)은 실행하지 않고 대기 행동으로 맡겨 둔 뒤 루프를 멈춘다.
"""

import json
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from agent_server.core.agent.memory import MemoryConversations
from agent_server.core.agent.pending import PendingAction, PendingStore, new_action_id
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.masking import mask_text
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Decision, Harness, HarnessResult
from agent_server.core.llm.base import LLM, LLMError, Message, ToolInfo

MAX_STEPS = 5  # 요청 한 번에 도구를 부를 수 있는 최대 횟수 (무한 반복·비용 폭주 방지)
GAVE_UP = "요청을 끝내지 못했어요. 조금 더 구체적으로 말씀해 주세요."
UNAVAILABLE = "지금은 업무도우미가 답할 수 없어요. 잠시 뒤 다시 시도해 주세요."
WAITING = (Decision.NEED_CONFIRM, Decision.NEED_HUMAN)


@dataclass(frozen=True)
class ToolUse:
    """이번 요청에서 부른 도구 하나와 하네스의 판정. 화면의 카드는 이것으로 만든다."""

    tool: str
    args: dict[str, Any]
    result: HarnessResult


@dataclass(frozen=True)
class TurnResult:
    reply: str
    pending: PendingAction | None = None
    steps: int = 0
    uses: list[ToolUse] = field(default_factory=list)


class ReplyCheck(Protocol):
    """답을 내보내기 전의 검사. 무엇을 검사하는지는 업무 슬라이스가 정한다."""

    def problem(self, reply: str, said: str, uses: list[ToolUse]) -> str: ...

    def fallback(self, reply: str, uses: list[ToolUse]) -> str: ...


class Agent:
    def __init__(
        self,
        llm: LLM,
        harness: Harness,
        tools: list[ToolInfo],
        pending: PendingStore,
        max_steps: int = MAX_STEPS,
        memory: MemoryConversations | None = None,
        check: ReplyCheck | None = None,
    ) -> None:
        self._check = check
        self._memory = memory
        self._llm = llm
        self._harness = harness
        self._tools = tools
        self._pending = pending
        self._max_steps = max_steps

    def run(self, ctx: CallContext, user_text: str) -> TurnResult:
        said = mask_text(user_text)  # LLM에는 가린 글자만 보낸다
        result = self._run(ctx, said)
        if self._memory is not None and result.reply != UNAVAILABLE:
            answered = result.reply
            if result.pending is not None:
                p = result.pending
                args = json.dumps(p.args, ensure_ascii=False)
                answered = f"{p.tool} {args} 준비함. 아직 실행 전이며 사용자의 버튼을 기다림"
            self._memory.remember(ctx.user_id, said, mask_text(answered))
        return result

    def _run(self, ctx: CallContext, said: str) -> TurnResult:
        history = self._memory.recall(ctx.user_id) if self._memory else []
        history.append(Message("user", said))
        uses: list[ToolUse] = []
        warned = False
        ctx = replace(ctx, said="\n".join(m.content for m in history if m.role == "user"))
        for step in range(1, self._max_steps + 1):
            try:
                reply = self._llm.propose(history, self._tools)
            except LLMError:
                return TurnResult(UNAVAILABLE, None, step, uses)
            call = reply.tool_call
            if call is None:
                found = self._check.problem(reply.text, ctx.said, uses) if self._check else ""
                if not found:
                    return TurnResult(reply.text, None, step, uses)
                if warned:
                    break
                warned = True  # 이유를 알려 주고 한 번만 다시 답하게 한다
                history += [Message("assistant", reply.text), Message("system", found)]
                continue

            result = self._harness.call(ctx, call.name, call.args)
            uses.append(ToolUse(call.name, call.args, result))
            if result.decision in WAITING:
                action = PendingAction(
                    new_action_id(), ctx.user_id, call.name, call.args, result.decision.value
                )
                self._pending.add(action)
                return TurnResult(result.reason, action, step, uses)

            history.append(Message("assistant", tool_call=call))
            history.append(Message("tool", mask_text(_as_json(result)), call_id=call.call_id))
        if warned and self._check is not None:
            return TurnResult(self._check.fallback(reply.text, uses), None, step, uses)
        return TurnResult(GAVE_UP, None, self._max_steps, uses)

    def confirm(self, ctx: CallContext, action_id: str) -> HarnessResult | None:
        """사람이 확인 버튼을 눌렀을 때: 맡겨 둔 행동을 '사람의 요청'으로 다시 하네스에 보낸다."""
        action = self._pending.take(action_id, ctx.user_id)
        if action is None:
            return None
        human = replace(ctx, actor="human", confirmed=True)  # 나머지 칸(부서 등)은 그대로 복사
        result = self._harness.call(human, action.tool, action.args)
        if self._memory is not None:
            done = json.dumps(result.output, ensure_ascii=False)
            self._memory.remember(ctx.user_id, f"(버튼) {action.tool} 확인함", mask_text(done))
        return result

    def reject(self, ctx: CallContext, action_id: str) -> bool:
        """거절 버튼: 맡겨 둔 행동을 실행하지 않고 버린다."""
        return self._pending.take(action_id, ctx.user_id) is not None


def describe(registry: ToolRegistry) -> list[ToolInfo]:
    """등록부의 도구를 LLM에게 보여 줄 설명으로 바꾼다. 입력 형식은 Pydantic이 만든다."""
    return [
        ToolInfo(spec.name, spec.description, spec.input_model.model_json_schema())
        for spec in registry.all()
        if spec.for_llm
    ]


def _as_json(result: HarnessResult) -> str:
    data = {"decision": result.decision.value, "reason": result.reason, "output": result.output}
    return json.dumps(data, ensure_ascii=False)
