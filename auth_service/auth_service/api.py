"""인증 서버의 HTTP 창구. 요청을 받아 서비스에 넘기고, 결과를 HTTP 응답으로 바꾼다."""

import hmac
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from shared.auth_api import LoginRequest, MeResponse, RefreshRequest, TokenResponse, UserSummary
from shared.claims import TokenClaims

from auth_service.service import (
    AuthService,
    LoginFailedError,
    RefreshFailedError,
    TooManyAttemptsError,
    UnknownUserError,
)
from auth_service.tokens import InvalidTokenError, verify_access_token

bearer = HTTPBearer(auto_error=False)


def create_app(service: AuthService, public_key_pem: bytes, service_key: str = "") -> FastAPI:
    app = FastAPI(title="하네스톡 인증 서버")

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
        return {"status": "ok", "service": "auth"}

    @app.post("/auth/login")
    def login(body: LoginRequest) -> TokenResponse:
        try:
            return service.login(body.username, body.password)
        except LoginFailedError as exc:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, "아이디 또는 비밀번호가 올바르지 않습니다"
            ) from exc
        except TooManyAttemptsError as exc:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "로그인에 여러 번 실패했어요. 5분쯤 뒤에 다시 시도해 주세요",
            ) from exc

    @app.post("/auth/refresh")
    def refresh(body: RefreshRequest) -> TokenResponse:
        try:
            return service.refresh(body.refresh_token)
        except RefreshFailedError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "다시 로그인해 주세요") from exc

    @app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(body: RefreshRequest) -> None:
        service.logout(body.refresh_token)

    @app.get("/auth/me")
    def me(claims: Annotated[TokenClaims, Depends(current_claims)]) -> MeResponse:
        try:
            return service.profile(claims.sub)
        except UnknownUserError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "없는 사용자입니다") from exc

    @app.get("/auth/users")
    def users(_claims: Annotated[TokenClaims, Depends(current_claims)]) -> list[UserSummary]:
        return service.directory()  # 로그인한 사람만 사내 사람 목록을 볼 수 있다

    @app.get("/staff")
    def staff(x_service_key: Annotated[str | None, Header()] = None) -> list[UserSummary]:
        """업무도우미 서버가 결재할 사람을 정할 때 쓴다. 서버끼리의 열쇠로만 열린다."""
        if not service_key or not hmac.compare_digest(
            (x_service_key or "").encode(), service_key.encode()
        ):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "서비스 열쇠가 올바르지 않습니다")
        return service.directory()

    return app
