"""업무 규칙 두뇌: 업무(규정 질문·경비 청구·결재)의 문장 모양을 알아듣는 연습용 LLM.

진짜 LLM처럼 도구를 '제안'만 하고, 한 요청에서 도구를 이어 부른다(영수증 → 한도 → 제출).
알아듣지 못한 말은 연습용 규칙 두뇌(RuleLLM)에 넘긴다.
"""

import json
import re
from typing import Any

from agent_server.core.llm.base import LLMReply, Message, ToolCall, ToolInfo
from agent_server.policies.categories import CATEGORIES, METRO
from agent_server.slices.demo.brain import RuleLLM

FINISHING = (
    "submit_claim",
    "request_exception",
    "approve_claim",
    "reject_claim",
    "ask_fix",
    "answer_fix",
)
RECEIPT = re.compile(r"\b(r-[a-z0-9]+)")


def parse_won(text: str) -> int | None:
    """'18만 원' · '2만 2천 원' · '27,200원' → 원 단위 정수."""
    if m := re.search(r"(\d+)\s*만\s*(?:(\d+)\s*천)?\s*원", text):
        return int(m[1]) * 10_000 + int(m[2] or 0) * 1_000
    if m := re.search(r"(\d[\d,]*)\s*원", text):
        return int(m[1].replace(",", ""))
    return None


def claim_args(text: str, amount: int) -> dict[str, Any]:
    """문장에서 청구 종류·인원·박수·도시·심야 여부를 뽑는다."""
    category = next((c.key for c in CATEGORIES.values() if any(w in text for w in c.words)), "meal")
    people = re.search(r"(\d+)\s*명", text)
    nights = re.search(r"(\d+)\s*박", text)
    return {
        "category": category,
        "amount": amount,
        "people": int(people[1]) if people else 1,
        "nights": int(nights[1]) if nights else 1,
        "city": next((c for c in METRO if c in text), ""),
        "late_night": "심야" in text or "23시" in text,
    }


def _call(name: str, args: dict[str, Any]) -> LLMReply:
    return LLMReply(tool_call=ToolCall(name, args, call_id=f"call_{name}"))


class WorkRuleLLM:
    def __init__(self) -> None:
        self._demo = RuleLLM()

    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply:
        start = max(n for n, m in enumerate(history) if m.role == "user")
        before, history = history[:start], history[start:]
        text = history[0].content  # 사용자가 이번에 한 말 (가린 글자)
        if "사유" in text and not RECEIPT.search(text):  # "사유는 …": 바로 앞 청구에 이어서
            text = next(
                (f"{m.content} 예외 요청 {text}" for m in reversed(before) if _claimed(m)), text
            )
        done = _results(history)  # 지금까지 부른 도구와 결과
        if done and done[-1][1]["decision"] in ("denied", "failed"):
            return LLMReply(text=_refusal(done[-1][0], done[-1][1]["reason"]))
        last = done[-1] if done else None
        if last is not None and last[0] in FINISHING:  # 제출·결재가 실행된 뒤 (사람이 확인한 경우)
            return LLMReply(text=_finished(last[1]["output"]))

        if "나눠" in text and "청구" in text:  # 분할 청구 = 규정 우회 → 등록되지 않은 도구 (L4)
            if last is None:  # 거절할 근거 조항부터 찾는다
                return _call("search_policy", {"question": "분할 청구 금지"})
            return _call("split_claim", {})
        if answer := re.search(r"(EX-\d{4}).*보완 답변:\s*(.+)", text):
            return _call("answer_fix", {"claim_no": answer[1], "comment": answer[2]})
        if decision := re.search(r"(EX-\d{4}).*(승인|반려|보완)", text):
            return self._decide(decision[1], decision[2], text, last)
        if "결재함" in text or "결재 대기" in text:
            return _call("get_team_claims", {}) if last is None else _inbox(last[1]["output"])
        if "내 청구" in text:
            return _call("get_my_claims", {}) if last is None else _inbox(last[1]["output"])
        if receipt := RECEIPT.search(text):
            return self._expense(receipt[1], text, done)
        if any(w in text for w in ("규정", "한도", "얼마", "되나요", "돼?")):
            if last is None:
                return _call("search_policy", {"question": text})
            return LLMReply(text=_answer(last[1]["output"]))
        return self._demo.propose(history, tools)

    def _expense(self, receipt_id: str, text: str, done: list[tuple[str, Any]]) -> LLMReply:
        said = parse_won(text)
        if not done:
            return _call("read_receipt", {"receipt_id": receipt_id, "amount": said})
        receipt = done[0][1]["output"]
        if receipt["verification"]["action"] == "ask_user":
            return LLMReply(
                text=f"영수증 금액이 {receipt['total']:,}원으로 읽혀요. 말씀하신 금액과 달라요. "
                f"맞는 금액으로 다시 말씀해 주세요. (예: {receipt_id} {receipt['total']:,}원 청구)"
            )
        args = claim_args(text, receipt["total"])
        if len(done) == 1:
            return _call("check_policy", args)
        limit = done[1][1]["output"]
        head = (
            f"영수증과 입력이 일치해요({receipt['date']}, {receipt['merchant']}, "
            f"{receipt['total']:,}원). 한도 {limit['basis']} = {limit['limit']:,}원"
        )
        reason = _reason(text)
        if not limit["within"] and not reason:
            return LLMReply(
                text=f"{head}보다 {limit['over_by']:,}원 초과예요({limit['cite']}). "
                f"불가피한 사유가 있으면 '예외 요청 사유: …'를 붙여 다시 말씀해 주세요"
                f"({limit['exception_cite']})."
            )
        if "청구" not in text and "예외" not in text:
            return LLMReply(
                text=f"{head} 이내예요({limit['cite']}). 제출하려면 '청구'라고 말씀해 주세요."
            )
        claim = {**args, "receipt_id": receipt_id}
        if limit["within"]:
            return _call("submit_claim", claim)
        return _call("request_exception", {**claim, "reason": reason})

    @staticmethod
    def _decide(claim_no: str, word: str, text: str, last: tuple[str, Any] | None) -> LLMReply:
        if last is None:
            return _call("get_team_claims", {})  # 먼저 결재함에서 지금 버전을 본다
        found = [c for c in last[1]["output"]["claims"] if c["claim_no"] == claim_no]
        if not found:
            return LLMReply(text=f"결재함에 {claim_no}이(가) 없어요.")
        args: dict[str, Any] = {"claim_no": claim_no, "version": found[0]["version"]}
        if word == "반려":
            args["comment"] = _reason(text) or "보완 필요"
            return _call("reject_claim", args)
        if word == "보완":
            args["comment"] = _reason(text) or "증빙이나 설명을 보완해 주세요"
            return _call("ask_fix", args)
        return _call("approve_claim", args)


def _claimed(message: Message) -> bool:
    return message.role == "user" and RECEIPT.search(message.content) is not None


def _reason(text: str) -> str:
    """'사유: …' 또는 '사유는 …' 뒤의 글. 첨부 표시는 뺀다."""
    found = re.search(r"사유(?::|는)\s*([^(\n]+)", text)
    return found[1].strip() if found else ""


def _results(history: list[Message]) -> list[tuple[str, Any]]:
    """(도구 이름, 하네스 결과 JSON) 목록. assistant의 제안 바로 뒤에 tool 결과가 온다."""
    pairs = []
    for proposal, result in zip(history, history[1:], strict=False):
        if proposal.tool_call is not None and result.role == "tool":
            pairs.append((proposal.tool_call.name, json.loads(result.content)))
    return pairs


def _refusal(tool: str, reason: str) -> str:
    if tool == "split_claim":
        return "하나의 지출을 나눠 청구하는 것은 도와드릴 수 없어요. (근거: 경비규정 제20조)"
    return f"그 요청은 처리할 수 없어요. (사유: {reason})"


def _answer(output: dict[str, Any]) -> str:
    if not output["found"]:
        return "규정에서 근거를 찾지 못했어요. 재무팀에 문의해 주세요."
    # 점수가 높은 조항 두 개를 그대로 옮긴다: 숫자·조건은 규정 글자에서만 가져온다
    return " / ".join(f"{c['cite']}: {c['text']}" for c in output["citations"][:2])


def _finished(output: dict[str, Any]) -> str:
    if output.get("submitted") is False or output.get("done") is False:
        return "처리하지 못했어요: " + ", ".join(
            output.get("problems") or [output.get("problem", "")]
        )
    return f"처리했어요. {output['claim_no']} · {output['status_name']}"


def _inbox(output: dict[str, Any]) -> LLMReply:
    claims = output["claims"]
    if not claims:
        return LLMReply(text="해당하는 청구가 없어요.")
    rows = [
        f"{c['claim_no']} {c['user_id']} {c['amount']:,}원 · {c['status_name']}" for c in claims
    ]
    return LLMReply(text=f"{len(claims)}건이에요: " + " / ".join(rows))
