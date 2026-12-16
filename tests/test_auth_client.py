import httpx
import pytest
from auth_service.demo_users import DEMO_PASSWORD
from fastapi.testclient import TestClient
from messenger_client.auth_client import AuthClient, LoginError


def test_앱_창구로_로그인하고_내_정보를_받는다(auth_http: TestClient) -> None:
    client = AuthClient(auth_http)  # 진짜 서버 코드에 네트워크 없이 연결
    token = client.login("choi", DEMO_PASSWORD)
    me = client.me(token.access_token)
    assert (me.display_name, me.role, me.dept) == ("최유나", "admin", "경영지원팀")


def test_틀린_비밀번호는_서버가_준_문장으로_알린다(auth_http: TestClient) -> None:
    with pytest.raises(LoginError, match="아이디 또는 비밀번호가 올바르지 않습니다"):
        AuthClient(auth_http).login("choi", "wrong-password")


def test_형식이_틀리면_서버에_보내기_전에_막는다() -> None:
    def must_not_be_called(request: httpx.Request) -> httpx.Response:
        raise AssertionError("서버에 요청이 가면 안 된다")

    http = httpx.Client(transport=httpx.MockTransport(must_not_be_called), base_url="http://x")
    with pytest.raises(LoginError, match="형식"):
        AuthClient(http).login("CHOI", "1")


def test_서버가_꺼져_있으면_연결_실패로_알린다() -> None:
    http = httpx.Client(base_url="http://127.0.0.1:9", timeout=1.0)  # 아무도 듣지 않는 포트
    with pytest.raises(LoginError, match="서버에 연결할 수 없습니다"):
        AuthClient(http).login("choi", DEMO_PASSWORD)


def test_서버_오류는_상태_코드와_함께_알린다() -> None:
    http = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(500)), base_url="http://x"
    )
    with pytest.raises(LoginError, match="500"):
        AuthClient(http).login("choi", DEMO_PASSWORD)
