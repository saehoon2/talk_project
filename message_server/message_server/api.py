"""메시지 서버의 창구. HTTP(대화 목록·이전 대화)와 WebSocket(실시간 메시지)."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from shared.chat import ConversationOut, MessageOut
from shared.claims import TokenClaims

from message_server.chat import ChatService
from message_server.hub import ConnectionHub
from message_server.security import InvalidTokenError, verify_access_token
from message_server.store import ChatStore
from message_server.ws import serve_connection

bearer = HTTPBearer(auto_error=False)


def create_app(public_key_pem: bytes, store: ChatStore) -> FastAPI:
    app = FastAPI(title="하네스톡 메시지 서버")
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

    @app.websocket("/ws")
    async def ws(socket: WebSocket) -> None:
        await serve_connection(socket, public_key_pem, hub, chat)

    return app
