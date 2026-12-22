import pytest
from pydantic import ValidationError
from shared.auth_api import LoginRequest, TokenResponse


def test_올바른_로그인_요청() -> None:
    req = LoginRequest(username="kim", password="harness-demo-1234")
    assert req.model_dump() == {"username": "kim", "password": "harness-demo-1234"}


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("ki", "harness-demo-1234"),  # 아이디가 너무 짧음
        ("Kim", "harness-demo-1234"),  # 대문자는 허용하지 않음
        ("kim; DROP", "harness-demo-1234"),  # 허용하지 않는 글자
        ("kim", "short"),  # 비밀번호가 너무 짧음
    ],
)
def test_계약에_맞지_않는_요청은_거절(username: str, password: str) -> None:
    with pytest.raises(ValidationError):
        LoginRequest(username=username, password=password)


def test_토큰_응답의_기본값() -> None:
    token = TokenResponse(access_token="x", expires_in=900, refresh_token="r")
    assert token.token_type == "bearer"
