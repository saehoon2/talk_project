"""액세스 토큰 발급(개인키로 서명)과 검증(공개키로 확인)."""

import time

import jwt
from shared.claims import ISSUER, Role, TokenClaims

ACCESS_TTL_SECONDS = 15 * 60  # 액세스 토큰 유효 시간: 15분


class InvalidTokenError(Exception):
    """서명이 틀렸거나, 만료됐거나, 형식이 맞지 않는 토큰."""


def issue_access_token(
    user_id: str,
    role: Role,
    dept: str,
    private_key_pem: bytes,
    now: int | None = None,
) -> str:
    issued_at = int(time.time()) if now is None else now
    claims = TokenClaims(
        sub=user_id,
        role=role,
        dept=dept,
        iat=issued_at,
        exp=issued_at + ACCESS_TTL_SECONDS,
        iss=ISSUER,
    )
    return jwt.encode(claims.model_dump(), private_key_pem, algorithm="RS256")


def verify_access_token(token: str, public_key_pem: bytes) -> TokenClaims:
    try:
        payload = jwt.decode(
            token,
            public_key_pem,
            algorithms=["RS256"],  # 허용 알고리즘을 고정한다 (none·HS256 위조 차단)
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
    return TokenClaims.model_validate(payload)
