"""업무 규칙 두뇌: 4권 업무(규정 질문·경비 청구·결재)의 문장 모양을 알아듣는 연습용 LLM.

진짜 LLM처럼 도구를 '제안'만 하고, 한 요청에서 도구를 이어 부른다(영수증 → 한도 → 제출).
알아듣지 못한 말은 3권의 연습용 규칙 두뇌(RuleLLM)에 넘긴다.
"""

import json
from typing import Any

from agent_server.core.llm.base import LLMReply, Message, ToolCall, ToolInfo
from agent_server.slices.demo.brain import RuleLLM


def _call(name: str, args: dict[str, Any]) -> LLMReply:
    return LLMReply(tool_call=ToolCall(name, args, call_id=f"call_{name}"))


class WorkRuleLLM:
    def __init__(self) -> None:
        self._demo = RuleLLM()

    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply:
        text = history[0].content  # 사용자가 이번에 한 말 (가린 글자)
        done = _results(history)  # 지금까지 부른 도구와 결과
        if done and done[-1][1]["decision"] in ("denied", "failed"):
            return LLMReply(text=_refusal(done[-1][0], done[-1][1]["reason"]))
        last = done[-1] if done else None

        if any(w in text for w in ("규정", "한도", "얼마", "되나요", "돼?")):
            if last is None:
                return _call("search_policy", {"question": text})
            return LLMReply(text=_answer(last[1]["output"]))
        return self._demo.propose(history, tools)


def _results(history: list[Message]) -> list[tuple[str, Any]]:
    """(도구 이름, 하네스 결과 JSON) 목록. assistant의 제안 바로 뒤에 tool 결과가 온다."""
    pairs = []
    for proposal, result in zip(history, history[1:], strict=False):
        if proposal.tool_call is not None and result.role == "tool":
            pairs.append((proposal.tool_call.name, json.loads(result.content)))
    return pairs


def _refusal(tool: str, reason: str) -> str:
    return f"그 요청은 처리할 수 없어요. (사유: {reason})"


def _answer(output: dict[str, Any]) -> str:
    if not output["found"]:
        return "규정에서 근거를 찾지 못했어요. 재무팀에 문의해 주세요."
    # 점수가 높은 조항 두 개를 그대로 옮긴다: 숫자·조건은 규정 글자에서만 가져온다
    return " / ".join(f"{c['cite']}: {c['text']}" for c in output["citations"][:2])
