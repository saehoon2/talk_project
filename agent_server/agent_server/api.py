"""업무도우미 서버의 HTTP 창구. 토큰으로 사람과 역할을 알아낸 뒤 에이전트에게 넘긴다."""

import uuid
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from shared.agent_api import ActionResult, ChatReply, ChatRequest, PendingOut
from shared.claims import TokenClaims

from agent_server.core.agent.loop import Agent
from agent_server.core.guard import RateLimiter
from agent_server.core.harness.context import CallContext
from agent_server.core.tracing import current_request_id
from agent_server.security import InvalidTokenError, verify_access_token

bearer = HTTPBearer(auto_error=False)


def create_app(public_key_pem: bytes, agent: Agent, limiter: RateLimiter | None = None) -> FastAPI:
    app = FastAPI(title="하네스톡 업무도우미 서버")

    def current_claims(
        cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> TokenClaims:
        if cred is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "토큰이 필요합니다")
        try:
            return verify_access_token(cred.credentials, public_key_pem)
        except InvalidTokenError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "토큰이 올바르지 않습니다") from exc

    def context(claims: TokenClaims) -> CallContext:
        """요청마다 새 번호를 붙이고, 누가 어떤 역할인지는 토큰에서만 가져온다."""
        request_id = uuid.uuid4().hex
        current_request_id.set(request_id)  # 추적 기록이 이 번호로 묶인다
        return CallContext(request_id, claims.sub, claims.role, dept=claims.dept)

    Claims = Annotated[TokenClaims, Depends(current_claims)]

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
        result = agent.run(ctx, body.text)
        pending = None
        if result.pending is not None:
            p = result.pending
            pending = PendingOut(
                action_id=p.action_id, tool=p.tool, args=p.args, decision=p.decision
            )
        return ChatReply(reply=result.reply, pending=pending, request_id=ctx.request_id)

    @app.post("/agent/actions/{action_id}/confirm")
    def confirm(action_id: str, claims: Claims) -> ActionResult:
        result = agent.confirm(context(claims), action_id)
        if result is None:  # 없는 번호, 남의 행동, 이미 처리한 행동
            raise HTTPException(status.HTTP_404_NOT_FOUND, "확인할 작업이 없습니다")
        return ActionResult(decision=result.decision, reason=result.reason, output=result.output)

    @app.post("/agent/actions/{action_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
    def reject(action_id: str, claims: Claims) -> None:
        if not agent.reject(context(claims), action_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "확인할 작업이 없습니다")

    return app
