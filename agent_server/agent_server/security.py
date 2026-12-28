"""업무도우미 서버도 토큰을 스스로 검증한다. 공개키만 있으면 되고, 인증 서버에 묻지 않는다."""

from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from shared.claims import ISSUER, TokenClaims


class InvalidTokenError(Exception):
    """서명이 틀렸거나, 만료됐거나, 형식이 맞지 않는 토큰."""


def verify_access_token(token: str, public_key_pem: bytes) -> TokenClaims:
    try:
        payload = jwt.decode(
            token,
            public_key_pem,
            algorithms=["RS256"],
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
    return TokenClaims.model_validate(payload)


def claims_dependency(public_key_pem: bytes) -> Callable[..., TokenClaims]:
    """FastAPI 창구가 함께 쓰는 '토큰의 주인' 확인. 토큰이 없거나 틀리면 401."""
    bearer = HTTPBearer(auto_error=False)

    def current_claims(
        cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> TokenClaims:
        if cred is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "토큰이 필요합니다")
        try:
            return verify_access_token(cred.credentials, public_key_pem)
        except InvalidTokenError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "토큰이 올바르지 않습니다") from exc

    return current_claims
