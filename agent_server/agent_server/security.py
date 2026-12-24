"""업무도우미 서버도 토큰을 스스로 검증한다. 공개키만 있으면 되고, 인증 서버에 묻지 않는다."""

import jwt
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
