"""규정 답의 근거 확인 시험: 찾지 않은 조항, 조항에 없는 숫자를 걸러 낸다."""

from typing import Any

from agent_server.core.agent.loop import Agent, ToolUse
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Decision, Harness, HarnessResult
from agent_server.core.llm.base import LLMReply, ToolCall
from agent_server.core.llm.scripted import ScriptedLLM
from agent_server.slices.policy_qa import tools as policy_qa
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.grounding import PolicyGrounding
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex

SETTLE = {"cite": "출장규정 제10조 1항", "text": "돌아온 날부터 14일 안에 출장비를 정산한다."}
REPORT = {"cite": "출장규정 제11조", "text": "돌아온 날부터 7일 안에 결과를 보고한다."}
ASKED = "출장 다녀와서 며칠 안에 정산해야 해?"


def used(tool: str, output: dict[str, Any]) -> ToolUse:
    return ToolUse(tool, {}, HarnessResult(Decision.EXECUTED, "", output))


FOUND = [used("search_policy", {"found": True, "citations": [SETTLE, REPORT]})]


def problem(reply: str, said: str = ASKED, uses: list[ToolUse] = FOUND) -> str:
    return PolicyGrounding().problem(reply, said, uses)


def test_찾은_조항과_그_조항의_숫자면_통과() -> None:
    assert problem("**14일** 안이에요. 근거는 출장규정 제10조 1항입니다.") == ""
    assert problem("정산은 14일(출장규정 제10조), 보고는 7일(출장규정 제11조)이에요.") == ""


def test_옆_조항의_숫자를_섞으면_걸린다() -> None:
    assert "7일" in problem("7일 이내입니다. 근거는 출장규정 제10조 1항입니다.")


def test_찾지_않고_지어낸_조항은_걸린다() -> None:
    assert "법인카드규정 제14조" in problem("즉시 알려야 해요. 법인카드규정 제14조입니다.", uses=[])
    assert "출장규정 제9조" in problem("7일 안입니다. 근거는 출장규정 제9조입니다.")


def test_찾아보겠다고만_하고_끝내면_걸린다() -> None:
    for later in ("규정을 먼저 확인해야 합니다. 잠시만요.", "규정을 확인해 보겠습니다."):
        assert "지금" in problem(later, uses=[])
    assert problem("안녕하세요. 무엇을 도와드릴까요?", "안녕", uses=[]) == ""


def test_물어본_값과_규정의_차이는_말해도_된다() -> None:
    book = {"cite": "경비규정 제16조 2항", "text": "업무용 도서는 1건에 5만 원까지 지급한다."}
    uses = [used("search_policy", {"citations": [book]})]
    reply = "5만 원까지라 20,000원이 넘어요. (경비규정 제16조 2항)"
    assert problem(reply, "7만 원짜리 책 사도 돼?", uses) == ""


def test_계산한_도구를_함께_썼으면_숫자는_보지_않는다() -> None:
    uses = [*FOUND, used("check_policy", {"limit": 150_000, "cite": "출장규정 제7조 2항"})]
    assert problem("한도는 15만 원, 6만 원 초과예요. (출장규정 제7조 2항)", uses=uses) == ""


def agent(*replies: LLMReply) -> Agent:
    registry = ToolRegistry()
    policy_qa.register(registry, MemoryPolicyIndex(CLAUSES, HashEmbedder()))
    harness = Harness(registry, MemoryAuditLog())
    llm = ScriptedLLM(list(replies))
    return Agent(llm, harness, [], MemoryPendingStore(), check=PolicyGrounding())


KIM = CallContext("r1", "kim", "employee")
SEARCH = LLMReply(tool_call=ToolCall("search_policy", {"question": "출장비 정산 기한"}, "c1"))
MADE_UP = LLMReply(text="7일 안입니다. 근거는 출장규정 제9조입니다.")


def test_지어낸_답은_이유를_듣고_찾아본_뒤_다시_답한다() -> None:
    right = LLMReply(text="14일 안입니다. 근거는 출장규정 제10조 1항입니다.")
    assert agent(MADE_UP, SEARCH, right).run(KIM, ASKED).reply == right.text


def test_다시_해도_틀리면_찾은_조항의_원문을_보여_준다() -> None:
    mixed = LLMReply(text="7일 안입니다. 근거는 출장규정 제10조 1항입니다.")
    reply = agent(SEARCH, mixed, mixed).run(KIM, ASKED).reply
    assert reply.startswith("관련 규정의 원문이에요.") and "14일 안에" in reply
    assert "확인하지 못했어요" in agent(MADE_UP, MADE_UP).run(KIM, ASKED).reply
