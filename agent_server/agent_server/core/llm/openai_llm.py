"""진짜 두뇌: OpenAI Responses API를 HTTP로 직접 부르고, 함수 호출(도구 제안)을 받아 온다."""

import json
from typing import Any

import httpx

from agent_server.core.llm.base import LLMError, LLMReply, Message, ToolCall, ToolInfo

API_URL = "https://api.openai.com/v1/responses"
INSTRUCTIONS = (
    "당신은 가상회사 사내 메신저의 업무도우미입니다. 사실과 숫자는 도구 결과에서만 가져오고, "
    "도구 결과에 없는 내용은 모른다고 답합니다. 실행 여부는 시스템이 판단합니다."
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
