"""메시지 서버의 창구. HTTP(대화 목록·이전 대화·알림)와 WebSocket(실시간 메시지)."""

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from shared.chat import ConversationOut, MessageOut
from shared.claims import TokenClaims
from shared.notify import NotifyRequest, NotifyResponse

from message_server.chat import ChatService
from message_server.hub import ConnectionHub
from message_server.security import InvalidTokenError, verify_access_token
from message_server.store import ChatStore
from message_server.ws import serve_connection

bearer = HTTPBearer(auto_error=False)


def create_app(public_key_pem: bytes, store: ChatStore, notify_key: str = "") -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        store.close()

    app = FastAPI(title="하네스톡 메시지 서버", lifespan=lifespan)
    hub = ConnectionHub()
    chat = ChatService(store, hub)

    def current_claims(
        cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> TokenClaims:
        if cred is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "토큰이 필요합니다")
        try:
            return verify_access_token(cred.credentials, public_key_pem)
        except InvalidTokenError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "토큰이 올바르지 않습니다") from exc

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "message"}

    @app.get("/whoami")
    def whoami(claims: Annotated[TokenClaims, Depends(current_claims)]) -> dict[str, str]:
        return {"username": claims.sub, "role": claims.role, "dept": claims.dept}

    @app.get("/conversations")
    def conversations(
        claims: Annotated[TokenClaims, Depends(current_claims)],
    ) -> list[ConversationOut]:
        return store.conversations(claims.sub)

    @app.get("/conversations/{conversation_id}/messages")
    def messages(
        conversation_id: int,
        claims: Annotated[TokenClaims, Depends(current_claims)],
        before: int | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 30,
    ) -> list[MessageOut]:
        members = store.members(conversation_id)
        if members is None or claims.sub not in members:
            # 남의 대화는 '있는지'조차 알려 주지 않는다: 없는 대화와 같은 404
            raise HTTPException(status.HTTP_404_NOT_FOUND, "대화를 찾을 수 없습니다")
        return store.messages(conversation_id, before, limit)

    @app.post("/notify", status_code=status.HTTP_202_ACCEPTED)
    async def notify(
        body: NotifyRequest, x_service_key: Annotated[str | None, Header()] = None
    ) -> NotifyResponse:
        # 사람의 토큰이 아니라 서버끼리 나눠 가진 열쇠로 확인한다. 열쇠가 없으면 창구를 닫아 둔다
        if not notify_key or x_service_key is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "서비스 열쇠가 필요합니다")
        if not hmac.compare_digest(x_service_key, notify_key):  # 비교 시간으로 열쇠가 새지 않게
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "서비스 열쇠가 올바르지 않습니다")
        message = await chat.notify(body.to, body.body, body.notice_id)
        return NotifyResponse(message_id=message.id)

    @app.websocket("/ws")
    async def ws(socket: WebSocket) -> None:
        await serve_connection(socket, public_key_pem, hub, chat)

    return app
