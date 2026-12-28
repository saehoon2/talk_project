"""결재 슬라이스의 도구. 결재함 보기(L0)와, 사람만 실행할 수 있는 승인·반려(L3).

AI는 L3 도구를 '제안'만 한다. 하네스가 담당자 결정으로 맡겨 두고, 팀장·재무가 버튼을 눌러야 실행.
"""

from typing import Any

from pydantic import BaseModel, Field
from shared.claims import APPROVER_ROLES, Role

from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry, ToolSpec
from agent_server.slices.approval.store import ConflictError
from agent_server.slices.approval.workflow import ApprovalError, ApprovalService, Decision

STAFF: frozenset[Role] = frozenset({"employee", "team_lead", "finance", "admin"})


class NoInput(BaseModel):
    pass


class DecisionInput(BaseModel):
    claim_no: str = Field(pattern=r"^EX-\d{4}$", description="청구 번호 (예: EX-0001)")
    version: int = Field(ge=1, description="결재함에서 본 버전 번호 (낙관적 락)")
    comment: str = Field(default="", max_length=300)


class ClaimNoInput(BaseModel):
    claim_no: str = Field(pattern=r"^EX-\d{4,}$")


class RejectInput(DecisionInput):
    comment: str = Field(min_length=2, max_length=300, description="반려 사유")


class AskFixInput(DecisionInput):
    comment: str = Field(min_length=2, max_length=300, description="무엇을 보완해야 하는지")


class AnswerFixInput(BaseModel):
    claim_no: str = Field(pattern=r"^EX-\d{4}$", description="보완 요청을 받은 청구 번호")
    comment: str = Field(min_length=2, max_length=300, description="신청자가 말한 보완 설명")


def register(registry: ToolRegistry, service: ApprovalService) -> None:
    def get_team_claims(_args: NoInput, ctx: CallContext) -> dict[str, Any]:
        return {"claims": service.inbox(ctx.role, ctx.dept)}

    def decide(args: DecisionInput, ctx: CallContext, decision: Decision) -> dict[str, Any]:
        try:
            claim = service.decide(
                args.claim_no,
                args.version,
                decision,
                actor=ctx.user_id,
                role=ctx.role,
                dept=ctx.dept,
                comment=args.comment,
            )
        except ConflictError:
            return {
                "done": False,
                "problem": "다른 사람이 먼저 처리했어요. 결재함을 다시 확인해 주세요",
            }
        except ApprovalError as exc:
            return {"done": False, "problem": str(exc)}
        return {"done": True, **claim}

    def approve_claim(args: DecisionInput, ctx: CallContext) -> dict[str, Any]:
        return decide(args, ctx, "approve")

    def reject_claim(args: RejectInput, ctx: CallContext) -> dict[str, Any]:
        return decide(args, ctx, "reject")

    def ask_fix(args: AskFixInput, ctx: CallContext) -> dict[str, Any]:
        return decide(args, ctx, "ask_fix")

    def answer_fix(args: AnswerFixInput, ctx: CallContext) -> dict[str, Any]:
        try:
            claim = service.answer_fix(args.claim_no, user_id=ctx.user_id, comment=args.comment)
        except ApprovalError as exc:
            return {"done": False, "problem": str(exc)}
        return {"done": True, **claim}

    def open_receipt(args: ClaimNoInput, ctx: CallContext) -> dict[str, Any]:
        return dict(
            service.receipt_of(args.claim_no, user_id=ctx.user_id, role=ctx.role, dept=ctx.dept)
        )

    tools = [
        ToolSpec(
            "open_receipt",
            Level.L0,
            STAFF,
            ClaimNoInput,
            open_receipt,
            "영수증 원본 보기 (화면 버튼 전용)",
            for_llm=False,
        ),
        ToolSpec(
            "get_team_claims",
            Level.L0,
            APPROVER_ROLES,
            NoInput,
            get_team_claims,
            "결재함과 검토 의견",
        ),
        ToolSpec(
            "approve_claim",
            Level.L3,
            APPROVER_ROLES,
            DecisionInput,
            approve_claim,
            "청구 승인 (팀장 결재·재무 최종 승인)",
        ),
        ToolSpec("reject_claim", Level.L3, APPROVER_ROLES, RejectInput, reject_claim, "청구 반려"),
        ToolSpec("ask_fix", Level.L3, APPROVER_ROLES, AskFixInput, ask_fix, "청구 보완 요청"),
        ToolSpec(
            "answer_fix",
            Level.L2,
            STAFF,
            AnswerFixInput,
            answer_fix,
            "보완 요청에 답하고 다시 제출",
        ),
    ]
    for spec in tools:
        registry.register(spec)
