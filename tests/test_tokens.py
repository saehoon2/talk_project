import time

import jwt
import pytest
from auth_service.keys import generate_key_pair
from auth_service.tokens import (
    ACCESS_TTL_SECONDS,
    InvalidTokenError,
    issue_access_token,
    verify_access_token,
)


def test_발급한_토큰을_공개키로_검증한다(private_key: bytes, public_key: bytes) -> None:
    token = issue_access_token("lee", "team_lead", "영업팀", private_key)
    claims = verify_access_token(token, public_key)
    assert (claims.sub, claims.role, claims.dept) == ("lee", "team_lead", "영업팀")
    assert claims.exp - claims.iat == ACCESS_TTL_SECONDS


def test_만료된_토큰은_거절한다(private_key: bytes, public_key: bytes) -> None:
    long_ago = int(time.time()) - ACCESS_TTL_SECONDS - 60
    token = issue_access_token("lee", "team_lead", "영업팀", private_key, now=long_ago)
    with pytest.raises(InvalidTokenError, match="expired"):
        verify_access_token(token, public_key)


def test_다른_키로_서명한_토큰은_거절한다(public_key: bytes) -> None:
    other_private, _ = generate_key_pair()
    token = issue_access_token("lee", "team_lead", "영업팀", other_private)
    with pytest.raises(InvalidTokenError):
        verify_access_token(token, public_key)


def test_내용을_고친_토큰은_거절한다(private_key: bytes, public_key: bytes) -> None:
    header, payload, signature = issue_access_token("kim", "employee", "영업팀", private_key).split(
        "."
    )
    forged_payload = jwt.utils.base64url_encode(
        b'{"sub":"kim","role":"admin","dept":"x","iat":1,"exp":9999999999,"iss":"harnesstalk-auth"}'
    ).decode()
    with pytest.raises(InvalidTokenError):
        verify_access_token(f"{header}.{forged_payload}.{signature}", public_key)


def test_HS256으로_위조한_토큰은_거절한다(public_key: bytes) -> None:
    now = int(time.time())
    payload = {"sub": "kim", "role": "admin", "dept": "영업팀", "iat": now, "exp": now + 60}
    forged = jwt.encode(payload, "guessed-secret-key-at-least-32-bytes!!", algorithm="HS256")
    with pytest.raises(InvalidTokenError):
        verify_access_token(forged, public_key)
