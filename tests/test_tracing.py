"""추적 시험. Langfuse 서버 대신 가짜 수집기(MockTransport)로 보낸 내용을 확인한다."""

import json
from typing import Any

import httpx
from agent_server.core.llm.base import LLMReply, Message
from agent_server.core.llm.scripted import ScriptedLLM
from agent_server.core.llm.traced import TracedLLM
from agent_server.core.tracing import LangfuseTracer, NoopTracer, current_request_id


def fake_langfuse(batches: list[list[dict[str, Any]]]) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/public/ingestion"
        batches.append(json.loads(request.content)["batch"])
        return httpx.Response(207, json={"successes": [], "errors": []})

    return httpx.Client(base_url="http://langfuse.test", transport=httpx.MockTransport(handle))


def test_두뇌의_답은_그대로_두고_기록만_보낸다() -> None:
    batches: list[list[dict[str, Any]]] = []
    inner = ScriptedLLM([LLMReply(text="네")])
    llm = TracedLLM(inner, LangfuseTracer(fake_langfuse(batches)), "rules")
    current_request_id.set("req-42")
    assert llm.propose([Message("user", "안녕")], []).text == "네"
    [batch] = batches
    trace, generation = batch
    assert (trace["type"], trace["body"]["id"]) == ("trace-create", "req-42")
    body = generation["body"]
    assert (body["traceId"], body["model"]) == ("req-42", "rules")
    assert body["input"][0]["content"] == "안녕"
    assert body["output"]["text"] == "네"


def test_추적_서버가_꺼져도_대화는_계속된다() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("연결 거부", request=request)

    http = httpx.Client(base_url="http://langfuse.test", transport=httpx.MockTransport(down))
    llm = TracedLLM(ScriptedLLM([LLMReply(text="네")]), LangfuseTracer(http), "rules")
    assert llm.propose([Message("user", "안녕")], []).text == "네"


def test_기본_추적기는_아무것도_하지_않는다() -> None:
    llm = TracedLLM(ScriptedLLM([LLMReply(text="네")]), NoopTracer(), "rules")
    assert llm.propose([], []).text == "네"
