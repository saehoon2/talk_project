"""앱의 토큰 보관함과 메시지 서버 HTTP 창구 시험 (화면 없음)."""

import pytest
from auth_service.demo_users import DEMO_PASSWORD
from auth_service.tokens import issue_access_token
from fastapi.testclient import TestClient
from messenger_client.auth_client import AuthClient, LoginError
from messenger_client.chat_http import ChatHttp
from messenger_client.session import Session
from shared.auth_api import TokenResponse


def expired_session(auth_http: TestClient, private_key: bytes) -> tuple[Session, str]:
    """로그인은 했지만 액세스 토큰이 이미 만료된 세션과, 그 만료된 토큰을 만든다."""
    auth = AuthClient(auth_http)
    tokens = auth.login("kim", DEMO_PASSWORD)
    expired = issue_access_token("kim", "employee", "영업팀", private_key, now=1_000_000)  # 1970년
    stale = TokenResponse(access_token=expired, expires_in=900, refresh_token=tokens.refresh_token)
    return Session(auth, stale, auth.me(tokens.access_token)), expired


def test_갱신하면_새_액세스_토큰을_쓴다(auth_http: TestClient, private_key: bytes) -> None:
    session, expired = expired_session(auth_http, private_key)
    new = session.renew(expired)
    assert new != expired
    assert session.access_token == new


def test_이미_갱신됐으면_다시_갱신하지_않는다(
    auth_http: TestClient, private_key: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, expired = expired_session(auth_http, private_key)
    used: list[str] = []
    original = AuthClient.refresh

    def counting_refresh(self: AuthClient, refresh_token: str) -> TokenResponse:
        used.append(refresh_token)  # 인증 서버에 갱신을 몇 번 요청했는지 센다
        return original(self, refresh_token)

    monkeypatch.setattr(AuthClient, "refresh", counting_refresh)
    first = session.renew(expired)
    second = session.renew(expired)  # 다른 스레드가 같은 옛 토큰으로 뒤늦게 부른 상황
    assert first == second == session.access_token
    assert len(used) == 1  # 리프레시 토큰은 한 번만 썼다


def test_리프레시_토큰이_무효면_다시_로그인하라고_알린다(
    auth_http: TestClient, private_key: bytes
) -> None:
    session, expired = expired_session(auth_http, private_key)
    session.logout()  # 서버에서 리프레시 토큰이 지워짐
    with pytest.raises(LoginError, match="다시 로그인해 주세요"):
        session.renew(expired)


def test_만료된_토큰이면_갱신해서_대화_목록을_받는다(
    auth_http: TestClient, message_http: TestClient, private_key: bytes
) -> None:
    session, expired = expired_session(auth_http, private_key)
    assert ChatHttp(message_http, session).conversations() == []  # 401 → 갱신 → 다시 → 200
    assert session.access_token != expired
