"""업무도우미 서버의 HTTP 창구. 토큰으로 사람과 역할을 알아낸 뒤 에이전트에게 넘긴다."""

import uuid
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from shared.agent_api import ActionResult, ChatReply, ChatRequest
from shared.claims import TokenClaims

from agent_server.core.agent.loop import Agent
from agent_server.core.guard import RateLimiter
from agent_server.core.harness.context import CallContext
from agent_server.core.tracing import current_request_id
from agent_server.present import action_result, cards_of, cites_of, pending_of
from agent_server.security import claims_dependency
from agent_server.slices.approval.org import Org, PeopleError

EXPIRED = "이미 처리했거나 하루가 지난 확인이에요. 다시 말씀해 주세요"


def create_app(
    public_key_pem: bytes, agent: Agent, org: Org, limiter: RateLimiter | None = None
) -> FastAPI:
    app = FastAPI(title="하네스톡 업무도우미 서버")

    @app.exception_handler(PeopleError)
    def people_unknown(_request: Request, exc: PeopleError) -> JSONResponse:
        """인증 서버가 꺼져 직원 정보를 못 얻음. 500 대신 이유를 알린다."""
        return JSONResponse({"detail": str(exc)}, status.HTTP_503_SERVICE_UNAVAILABLE)

    def context(claims: TokenClaims) -> CallContext:
        """요청마다 새 번호를 붙이고, 누가 어떤 역할인지는 토큰에서만 가져온다."""
        request_id = uuid.uuid4().hex
        current_request_id.set(request_id)  # 추적 기록이 이 번호로 묶인다
        return CallContext(request_id, claims.sub, claims.role, dept=claims.dept)

    Claims = Annotated[TokenClaims, Depends(claims_dependency(public_key_pem))]

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "agent"}

    @app.post("/agent/chat")
    def chat(body: ChatRequest, claims: Claims) -> ChatReply:
        if limiter is not None and not limiter.allow(claims.sub):  # 데모 보호: 한 사람이 너무 자주
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, "요청이 너무 잦아요. 잠시 뒤 다시 시도해 주세요"
            )
        ctx = context(claims)
        text = body.text
        if body.receipt_id:  # 첨부 파일은 번호로만 알려 준다. 내용은 도구가 읽는다
            text += f"\n(첨부한 영수증 번호: {body.receipt_id})"
        turn = agent.run(ctx, text)
        reply, pending = pending_of(turn, ctx, org)
        return ChatReply(
            reply=reply,
            pending=pending,
            request_id=ctx.request_id,
            cards=cards_of(turn, org),
            cites=cites_of(turn),
        )

    @app.post("/agent/actions/{action_id}/confirm")
    def confirm(action_id: str, claims: Claims) -> ActionResult:
        result = agent.confirm(context(claims), action_id)
        if result is None:  # 없는 번호, 남의 행동, 이미 처리했거나 지난 행동
            raise HTTPException(status.HTTP_404_NOT_FOUND, EXPIRED)
        return action_result(result)

    @app.post("/agent/actions/{action_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
    def reject(action_id: str, claims: Claims) -> None:
        if not agent.reject(context(claims), action_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, EXPIRED)

    return app
