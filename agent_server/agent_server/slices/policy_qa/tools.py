"""규정 질문 슬라이스의 도구: search_policy(L0). 답은 찾은 조항(근거)으로만 만든다."""

from typing import Any

from pydantic import BaseModel, Field
from shared.claims import Role

from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry, ToolSpec
from agent_server.slices.policy_qa.search import PolicyIndex

EVERYONE: frozenset[Role] = frozenset({"employee", "team_lead", "finance", "admin"})


class PolicyQuestion(BaseModel):
    question: str = Field(min_length=2, max_length=300, description="규정에 대한 질문")


def register(registry: ToolRegistry, index: PolicyIndex) -> None:
    def search_policy(args: PolicyQuestion, _ctx: CallContext) -> dict[str, Any]:
        hits = index.search(args.question)
        citations = [
            {
                "cite": h.clause.cite,
                "title": h.clause.title,
                "text": h.clause.text,
                "score": h.score,
            }
            for h in hits
        ]
        return {"found": bool(citations), "citations": citations}

    description = (
        "사내 규정(경비·출장·결재·법인카드·보안)에서 근거 조항을 찾는다. "
        "기준이나 절차, 누가 결재하는지 묻는 말에는 답하기 전에 먼저 부른다"
    )
    registry.register(
        ToolSpec("search_policy", Level.L0, EVERYONE, PolicyQuestion, search_policy, description)
    )
