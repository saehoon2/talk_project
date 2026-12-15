"""메시지 서버의 HTTP 창구. 1권에서는 '토큰으로 나를 알아보는지'만 확인한다."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from shared.claims import TokenClaims

from message_server.security import InvalidTokenError, verify_access_token

bearer = HTTPBearer(auto_error=False)


def create_app(public_key_pem: bytes) -> FastAPI:
    app = FastAPI(title="하네스톡 메시지 서버")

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

    return app
