from agent_server.core.llm.base import LLMReply, Message, ToolCall
from agent_server.core.llm.scripted import ScriptedLLM


def test_대본대로_순서대로_답하고_받은_기록을_남긴다() -> None:
    llm = ScriptedLLM([LLMReply(tool_call=ToolCall("today", {})), LLMReply(text="오늘은 월요일")])
    first = llm.propose([Message("user", "오늘 며칠?")], [])
    second = llm.propose([Message("user", "오늘 며칠?")], [])
    assert first.tool_call == ToolCall("today", {})
    assert second.text == "오늘은 월요일"
    assert len(llm.seen) == 2


def test_대본이_끝나면_끝났다고_말한다() -> None:
    assert ScriptedLLM([]).propose([], []).text == "(대본 끝)"
