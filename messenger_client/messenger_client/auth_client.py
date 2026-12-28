"""앱이 인증 서버와 대화하는 창구. 화면(PySide6)을 모른다 — 그래서 화면 없이 시험할 수 있다."""

from typing import Any

import httpx
from pydantic import ValidationError
from shared.auth_api import LoginRequest, MeResponse, RefreshRequest, TokenResponse, UserSummary


class LoginError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 실패 이유."""


class AuthOfflineError(LoginError):
    """인증 서버가 잠깐 답하지 못함. 로그인이 끝난 것은 아니므로 나중에 다시 해 볼 수 있다."""


class AuthClient:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http  # 서버 주소(base_url)와 제한 시간(timeout)은 만든 쪽이 정한다

    def login(self, username: str, password: str) -> TokenResponse:
        try:
            body = LoginRequest(username=username, password=password)  # 보내기 전에 계약 확인
        except ValidationError as exc:
            raise LoginError("아이디 또는 비밀번호 형식이 맞지 않습니다") from exc
        resp = self._send("POST", "/auth/login", json=body.model_dump())
        return TokenResponse.model_validate(resp.json())

    def refresh(self, refresh_token: str) -> TokenResponse:
        body = RefreshRequest(refresh_token=refresh_token)
        resp = self._send("POST", "/auth/refresh", json=body.model_dump())
        return TokenResponse.model_validate(resp.json())

    def logout(self, refresh_token: str) -> None:
        body = RefreshRequest(refresh_token=refresh_token)
        self._send("POST", "/auth/logout", json=body.model_dump())

    def me(self, access_token: str) -> MeResponse:
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = self._send("GET", "/auth/me", headers=headers)
        return MeResponse.model_validate(resp.json())

    def users(self, access_token: str) -> list[UserSummary]:
        headers = {"Authorization": f"Bearer {access_token}"}
        resp = self._send("GET", "/auth/users", headers=headers)
        return [UserSummary.model_validate(item) for item in resp.json()]

    def _send(
        self,
        method: str,
        url: str,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            resp = self._http.request(method, url, json=json, headers=headers)
        except httpx.TransportError as exc:  # 서버가 꺼져 있음, 시간 초과 등
            raise AuthOfflineError("서버에 연결할 수 없습니다") from exc
        if resp.status_code == 401:
            raise LoginError(resp.json()["detail"])
        if resp.status_code >= 500:
            raise AuthOfflineError(f"서버 오류가 발생했습니다 ({resp.status_code})")
        if resp.is_error:
            raise LoginError(f"서버 오류가 발생했습니다 ({resp.status_code})")
        return resp
