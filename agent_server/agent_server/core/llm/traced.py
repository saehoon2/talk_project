"""두뇌를 감싸서 호출마다 추적 기록을 남기는 포장지. 두뇌도 루프도 고치지 않는다."""

from dataclasses import asdict
from datetime import UTC, datetime

from agent_server.core.llm.base import LLM, LLMReply, Message, ToolInfo
from agent_server.core.tracing import Tracer


class TracedLLM:
    def __init__(self, llm: LLM, tracer: Tracer, model: str) -> None:
        self._llm = llm
        self._tracer = tracer
        self._model = model

    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply:
        started = datetime.now(UTC)
        reply = self._llm.propose(history, tools)  # 일은 안쪽 두뇌가 한다
        prompt = [asdict(m) for m in history]  # 루프가 이미 개인정보를 가린 기록
        self._tracer.generation(self._model, prompt, asdict(reply), started, datetime.now(UTC))
        return reply
