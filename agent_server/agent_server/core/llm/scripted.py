"""대본 두뇌: 정해 둔 답을 순서대로 말한다. 테스트를 매번 같은 결과로 만들기 위해 쓴다."""

from agent_server.core.llm.base import LLMReply, Message, ToolInfo


class ScriptedLLM:
    def __init__(self, replies: list[LLMReply]) -> None:
        self._replies = list(replies)
        self.seen: list[list[Message]] = []  # 매번 받은 대화 기록 (테스트에서 확인용)

    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply:
        self.seen.append(list(history))
        if not self._replies:
            return LLMReply(text="(대본 끝)")
        return self._replies.pop(0)
