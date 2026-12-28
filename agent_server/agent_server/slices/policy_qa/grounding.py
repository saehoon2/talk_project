"""규정 답의 근거 확인: 답에 적은 조항과 숫자가 이번에 찾은 자료에 실제로 있는지 코드로 대조한다.

LLM은 앞선 대화가 있으면 규정을 찾지 않고 기억으로 답하거나, 없는 조항을 근거로 댈 때가 있다.
그럴듯해서 사람이 알아채기 어렵다. 틀리면 이유를 알려 다시 답하게 하고, 또 틀리면 원문을 보여 준다.
"""

import json
import re
from typing import Any

from agent_server.core.agent.loop import ToolUse

SEARCH = "search_policy"
CITE = re.compile(r"([가-힣]+규정)\s*(제\d+조)")
AMOUNT = re.compile(r"(\d[\d,]*)\s*(만|천)?\s*(원|일|개월|년|시간|%)")
PROMISE = re.compile(r"(찾아|확인|조회).{0,6}(겠|게요|까요|필요|해야)|잠시만")  # 할 일을 미루는 말
SCALE = {"": 1, "만": 10_000, "천": 1_000}
Amount = tuple[int, str]  # (값, 단위)


def cites(text: str) -> set[str]:
    return {f"{doc} {article}" for doc, article in CITE.findall(text)}


def amounts(text: str) -> set[Amount]:
    found = AMOUNT.findall(text.replace("*", ""))
    return {(int(n.replace(",", "")) * SCALE[scale], unit) for n, scale, unit in found}


class PolicyGrounding:
    """에이전트 루프가 답을 내보내기 전에 부르는 검사 (core의 ReplyCheck 약속을 지킨다)."""

    def problem(self, reply: str, said: str, uses: list[ToolUse]) -> str:
        """문제가 있으면 LLM에게 돌려줄 말, 없으면 빈 글."""
        seen = json.dumps([[u.result.output, u.result.reason] for u in uses], ensure_ascii=False)
        cited = cites(reply)
        if unknown := cited - cites(seen) - cites(said):
            return (
                f"{', '.join(sorted(unknown))}은(는) 이번에 찾은 자료에 없습니다. "
                "앞선 대화나 기억으로 답하지 말고 search_policy로 찾은 조항만 근거로 답하세요."
            )
        if not uses and PROMISE.search(reply):
            return "나중에 찾겠다고 하지 말고 지금 search_policy로 찾아서 답하세요."
        if {u.tool for u in uses} != {SEARCH}:  # 다른 도구를 함께 썼으면 계산한 값이 섞여 있다
            return ""
        clauses = _clauses(uses)
        if cited:
            clauses = [c for c in clauses if cites(c["cite"]) <= cited]
        allowed = amounts(" ".join(c["text"] for c in clauses))
        asked = amounts(said)
        # "7만 원이면 2만 원 초과"처럼 물어본 값과 규정의 차이는 말해도 된다
        gaps = {(abs(a - b), unit) for a, unit in asked for b, other in allowed if unit == other}
        if wrong := amounts(reply) - allowed - asked - gaps:
            shown = ", ".join(f"{value:,}{unit}" for value, unit in sorted(wrong))
            return (
                f"{shown}은(는) 근거로 든 조항에 없는 숫자입니다. 조항의 글을 다시 읽고 답하세요."
            )
        return ""

    def fallback(self, reply: str, uses: list[ToolUse]) -> str:
        """다시 해도 틀리면 LLM의 말 대신 찾은 조항의 원문을 보여 준다."""
        clauses = _clauses(uses)
        if not clauses:
            return "규정에서 근거를 확인하지 못했어요. 규정 문서를 열어 보거나 다시 물어봐 주세요."
        named = [c for c in clauses if cites(c["cite"]) <= cites(reply)]
        lines = [f"- {c['cite']}: {c['text']}" for c in (named or clauses[:2])]
        return "\n".join(["관련 규정의 원문이에요.", *lines])


def _clauses(uses: list[ToolUse]) -> list[dict[str, Any]]:
    return [c for u in uses if u.tool == SEARCH for c in u.result.output.get("citations", [])]
