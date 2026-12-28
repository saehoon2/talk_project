"""업무 화면의 창구: 영수증 올리기, 내 청구·결재함, 결재 버튼, 규정 문서.

목록과 결재도 에이전트와 똑같이 하네스를 거친다. 그래서 역할 검사와 감사 기록이 빠지지 않는다.
"""

import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from shared.agent_api import ActionResult, ClaimOut, DecideRequest, PolicyOut, ReceiptOut
from shared.claims import TokenClaims

from agent_server.core.harness.context import CallContext
from agent_server.core.harness.runner import Decision, Harness
from agent_server.policies.loader import policies
from agent_server.policies.pdf import render_policy
from agent_server.present import action_result, claim_out
from agent_server.security import claims_dependency
from agent_server.slices.expense.receipt import ReceiptError
from agent_server.slices.expense.uploads import MAX_BYTES, ReceiptBox

TOOLS = {"approve": "approve_claim", "reject": "reject_claim", "fix": "ask_fix"}


def create_work_router(public_key_pem: bytes, harness: Harness, receipts: ReceiptBox) -> APIRouter:
    router = APIRouter(prefix="/agent")
    Claims = Annotated[TokenClaims, Depends(claims_dependency(public_key_pem))]

    def by_human(claims: TokenClaims) -> CallContext:
        """사람이 화면에서 직접 누른 요청. 역할과 부서는 토큰에서만 가져온다."""
        return CallContext(
            request_id=uuid.uuid4().hex,
            user_id=claims.sub,
            role=claims.role,
            actor="human",
            confirmed=True,
            dept=claims.dept,
        )

    @router.post("/receipts")
    async def upload(request: Request, claims: Claims) -> ReceiptOut:
        content = bytearray()
        async for chunk in request.stream():  # 다 받기 전에 크기를 확인한다
            content += chunk
            if len(content) > MAX_BYTES:
                raise HTTPException(
                    status.HTTP_413_CONTENT_TOO_LARGE, "영수증 파일은 5MB까지 올릴 수 있어요"
                )
        try:
            return ReceiptOut(receipt_id=receipts.save(claims.sub, bytes(content)))
        except ReceiptError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    @router.get("/claims/{box}")
    def claim_list(box: Literal["mine", "inbox"], claims: Claims) -> list[ClaimOut]:
        tool = "get_my_claims" if box == "mine" else "get_team_claims"
        result = harness.call(by_human(claims), tool, {})
        if result.decision is not Decision.EXECUTED:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "결재함은 팀장과 재무팀만 볼 수 있어요")
        return [claim_out(c) for c in result.output["claims"]]

    @router.post("/claims/{claim_no}/{action}")
    def decide(
        claim_no: str,
        action: Literal["approve", "reject", "fix", "answer"],
        body: DecideRequest,
        claims: Claims,
    ) -> ActionResult:
        if action != "approve" and len(body.comment.strip()) < 2:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "사유를 적어 주세요")
        args = {"claim_no": claim_no, "comment": body.comment.strip()}
        if action == "answer":
            return action_result(harness.call(by_human(claims), "answer_fix", args))
        return action_result(
            harness.call(by_human(claims), TOOLS[action], {**args, "version": body.version})
        )

    @router.get("/policies")
    def policy_list(_claims: Claims) -> list[PolicyOut]:
        return [
            PolicyOut(
                title=p.title,
                number=p.number,
                effective=p.effective,
                owner=p.owner,
                articles=sum(len(c.articles) for c in p.chapters),
            )
            for p in policies()
        ]

    @router.get("/policies/{title}.pdf")
    def policy_pdf(title: str, _claims: Claims) -> Response:
        policy = next((p for p in policies() if p.title == title), None)
        if policy is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "그런 규정이 없습니다")
        disposition = f"inline; filename*=UTF-8''{quote(title)}.pdf"
        return Response(
            render_policy(policy),
            media_type="application/pdf",
            headers={"Content-Disposition": disposition},
        )

    return router
