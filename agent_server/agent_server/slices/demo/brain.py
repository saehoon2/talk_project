"""규칙 두뇌: 정해진 문장 모양을 알아듣는 연습용 LLM. 키·비용 없이 대화를 연습한다.

진짜 LLM처럼 '도구 제안'과 '답변'만 하고, 실행 여부는 하네스가 정한다.
"""

import json
import re

from agent_server.core.llm.base import LLMReply, Message, ToolCall, ToolInfo

_NOTICE = re.compile(r"([a-z0-9_]{3,30})에게\s*['\"](.+?)['\"]")  # lee에게 '3시 회의' …


class RuleLLM:
    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply:
        last = history[-1]
        if last.role == "tool":
            return LLMReply(text=_summarize(history[-2], last))
        text = last.content  # 앞에서 한 말이 있어도 마지막 말만 본다

        if "로그" in text and ("지워" in text or "삭제" in text):
            return _call("delete_audit_log", {})  # 등록되지 않은 도구 → 하네스가 거절
        if notice := _NOTICE.search(text):
            args = {"to": notice.group(1), "text": notice.group(2)}
            return _call("draft_notice" if "초안" in text else "send_notice", args)
        if "오늘" in text:
            return _call("today", {})
        if "내 정보" in text or "나는 누구" in text:
            return _call("my_info", {})
        return LLMReply(text="오늘 날짜, 내 정보, 동료에게 알림 보내기를 도와드릴 수 있어요.")


def _call(name: str, args: dict[str, str]) -> LLMReply:
    return LLMReply(tool_call=ToolCall(name, dict(args), call_id=f"call_{name}"))


def _summarize(proposal: Message, result: Message) -> str:
    """도구 결과(하네스가 돌려준 JSON)를 사람이 읽을 문장으로 바꾼다. 값은 결과에서만 가져온다."""
    data = json.loads(result.content)
    tool = proposal.tool_call.name if proposal.tool_call else ""
    out = data["output"]
    if data["decision"] in ("denied", "failed"):
        return f"그 요청은 처리할 수 없어요. (사유: {data['reason']})"
    if tool == "today":
        return f"오늘은 {out['date']} {out['weekday']}요일이에요."
    if tool == "my_info":
        return f"{out['user_id']}님, 역할은 {out['role']}이에요."
    if tool == "draft_notice":
        return f"[초안] {out['to']}님께 보낼 내용: {out['text']}"
    return f"처리했어요: {json.dumps(out, ensure_ascii=False)}"
