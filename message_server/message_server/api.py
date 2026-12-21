"""메시지 서버의 창구. HTTP(토큰 확인)와 WebSocket(실시간 메시지)."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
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

    @app.websocket("/ws")
    async def ws(socket: WebSocket) -> None:
        await serve_connection(socket, public_key_pem, hub, chat)

    return app
