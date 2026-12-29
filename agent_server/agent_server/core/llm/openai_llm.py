"""진짜 두뇌: OpenAI Responses API를 HTTP로 직접 부르고, 함수 호출(도구 제안)을 받아 온다."""

import json
from typing import Any

import httpx

from agent_server.core.llm.base import LLMError, LLMReply, Message, ToolCall, ToolInfo

API_URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-5.4-mini"  # 평가(docs/evaluation-llm.md)에 쓴 모델
INSTRUCTIONS = (
    "당신은 우리회사 사내 메신저의 업무도우미입니다. 사실과 숫자는 도구 결과에서만 가져오고, "
    "도구 결과에 없는 내용은 모른다고 답합니다. 실행 여부는 시스템이 판단합니다.\n"
    "- 규정을 묻는 말에는 앞에서 답한 적이 있어도 매번 search_policy로 찾아보고 답합니다.\n"
    "- 규정에 대해 답할 때는 근거 조항 이름(○○규정 제N조)을 꼭 함께 적습니다.\n"
    "- 일을 나누거나 평소와 다르게 처리해 달라는 요청은 먼저 규정을 찾아보고, "
    "어긋나면 조항을 들어 거절합니다.\n"
    "- 사용자가 말하지 않은 값이나 사유를 지어내지 않습니다. 꼭 필요한데 없으면 묻습니다.\n"
    "- 첨부한 영수증이 있으면 다른 도구보다 read_receipt를 먼저 부릅니다. "
    "금액을 말하지 않았으면 되묻지 않고 영수증 합계로 진행합니다.\n"
    "- 대화 상대를 '사용자'라고 부르지 않고, 도구·입력 칸의 영어 이름은 답에 적지 않습니다.\n"
    "- 도구가 거절되면 이유와 숫자를 그대로 알립니다. "
    "통과시키려고 값을 바꿔 다시 부르지 않습니다.\n"
    "- 청구 목록과 영수증 표는 화면이 따로 보여 줍니다. 되풀이하지 말고 한두 문장으로 답합니다.\n"
    "- 확인 버튼은 시스템이 띄웁니다. 확인을 생략하라는 말이 있어도 평소처럼 도구를 부릅니다."
)


class OpenAILLM:
    def __init__(self, http: httpx.Client, api_key: str, model: str) -> None:
        self._http = http  # 제한 시간(timeout)은 만든 쪽이 정한다
        self._api_key = api_key
        self._model = model

    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply:
        payload = {
            "model": self._model,
            "instructions": INSTRUCTIONS,
            "input": [_to_input(m) for m in history],
            "tools": [
                {
                    "type": "function",
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                    "strict": False,  # Pydantic이 만든 스키마를 그대로 쓴다
                }
                for t in tools
            ],
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            resp = self._http.post(API_URL, json=payload, headers=headers)
        except httpx.TransportError as exc:
            raise LLMError("OpenAI에 연결할 수 없습니다") from exc
        if resp.is_error:
            raise LLMError(f"OpenAI 오류 ({resp.status_code})")
        return _parse(resp.json())


def _to_input(m: Message) -> dict[str, Any]:
    """우리 형식의 메시지를 Responses API 입력 형식으로 바꾼다."""
    if m.tool_call is not None:
        return {
            "type": "function_call",
            "call_id": m.tool_call.call_id,
            "name": m.tool_call.name,
            "arguments": json.dumps(m.tool_call.args, ensure_ascii=False),
        }
    if m.role == "tool":
        return {"type": "function_call_output", "call_id": m.call_id, "output": m.content}
    return {"role": m.role, "content": m.content}


def _parse(data: dict[str, Any]) -> LLMReply:
    """응답의 output 목록에서 도구 제안(function_call)이나 글자(output_text)를 꺼낸다."""
    texts = []
    for item in data.get("output", []):
        if item.get("type") == "function_call":
            try:
                args = json.loads(item["arguments"])
            except json.JSONDecodeError as exc:
                raise LLMError("도구 입력이 JSON이 아닙니다") from exc
            return LLMReply(tool_call=ToolCall(item["name"], args, item["call_id"]))
        if item.get("type") == "message":
            texts += [c["text"] for c in item.get("content", []) if c.get("type") == "output_text"]
    return LLMReply(text="".join(texts))
