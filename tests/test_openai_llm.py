"""OpenAI 어댑터 시험. 키 없이, 진짜 서버 대신 가짜 응답(MockTransport)으로 확인한다."""

import json
from typing import Any

import httpx
import pytest
from agent_server.core.llm.base import LLMError, Message, ToolCall, ToolInfo
from agent_server.core.llm.openai_llm import OpenAILLM

TODAY = ToolInfo("today", "오늘 날짜", {"type": "object", "properties": {}})


def fake_openai(answer: dict[str, Any], seen: list[dict[str, Any]]) -> httpx.Client:
    """보낸 요청 본문을 seen에 모으고, 정해 둔 answer를 돌려주는 가짜 OpenAI."""

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append({"auth": request.headers["Authorization"], **json.loads(request.content)})
        return httpx.Response(200, json=answer)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_함수_호출_응답을_도구_제안으로_바꾼다() -> None:
    answer = {
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "function_call", "name": "today", "arguments": "{}", "call_id": "call_1"},
        ]
    }
    seen: list[dict[str, Any]] = []
    llm = OpenAILLM(fake_openai(answer, seen), "sk-test", "gpt-test")
    reply = llm.propose([Message("user", "오늘 며칠?")], [TODAY])
    assert reply.tool_call == ToolCall("today", {}, "call_1")
    sent = seen[0]
    assert sent["auth"] == "Bearer sk-test"
    assert sent["model"] == "gpt-test"
    assert sent["input"] == [{"role": "user", "content": "오늘 며칠?"}]
    assert sent["tools"][0]["name"] == "today"


def test_글자_응답은_답변으로_바꾼다() -> None:
    answer = {
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": "오늘은 월요일이에요."}],
            }
        ]
    }
    llm = OpenAILLM(fake_openai(answer, []), "sk-test", "gpt-test")
    assert llm.propose([Message("user", "안녕")], []).text == "오늘은 월요일이에요."


def test_도구_제안과_결과는_짝_번호로_보낸다() -> None:
    seen: list[dict[str, Any]] = []
    llm = OpenAILLM(fake_openai({"output": []}, seen), "sk-test", "gpt-test")
    history = [
        Message("user", "오늘 며칠?"),
        Message("assistant", tool_call=ToolCall("today", {}, "call_1")),
        Message("tool", '{"date": "2026-12-07"}', call_id="call_1"),
    ]
    llm.propose(history, [TODAY])
    _, proposal, result = seen[0]["input"]
    assert proposal == {
        "type": "function_call",
        "call_id": "call_1",
        "name": "today",
        "arguments": "{}",
    }
    assert result == {
        "type": "function_call_output",
        "call_id": "call_1",
        "output": '{"date": "2026-12-07"}',
    }


def test_오류_응답과_연결_실패는_LLMError로_알린다() -> None:
    error = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    with pytest.raises(LLMError, match="401"):
        OpenAILLM(error, "sk-wrong", "gpt-test").propose([Message("user", "안녕")], [])

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("연결 거부", request=request)

    with pytest.raises(LLMError, match="연결할 수 없습니다"):
        OpenAILLM(httpx.Client(transport=httpx.MockTransport(down)), "k", "m").propose([], [])
