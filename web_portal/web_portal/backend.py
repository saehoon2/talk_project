"""웹 포털이 다른 서버에 묻는 창구. 화면을 모른다 — 인증 서버(로그인)와 업무도우미 서버(대화·관리).

웹 포털은 DB에 직접 가지 않는다. 사용자의 토큰을 그대로 붙여 보내므로, 권한 검사는 각 서버가 한다.
"""

from typing import Any

import httpx
from pydantic import ValidationError
from shared.admin_api import AuditRow, DocumentQuery, DocumentRow
from shared.agent_api import (
    ActionResult,
    CategoryOut,
    ChatReply,
    ChatRequest,
    ClaimOut,
    PolicyOut,
    ReceiptOut,
)
from shared.auth_api import LoginRequest, MeResponse, RefreshRequest, TokenResponse


class BackendError(Exception):
    """화면에 그대로 보여 줄 수 있는 실패 이유. status는 서버가 준 HTTP 상태 코드(연결 실패면 0)."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class Backend:
    def __init__(self, auth: httpx.Client, agent: httpx.Client) -> None:
        self._auth = auth  # 인증 서버 주소가 붙은 클라이언트
        self._agent = agent  # 업무도우미 서버 주소가 붙은 클라이언트

    def login(self, username: str, password: str) -> TokenResponse:
        try:
            body = LoginRequest(username=username, password=password)
        except ValidationError as exc:
            raise BackendError("아이디 또는 비밀번호 형식이 맞지 않습니다", 422) from exc
        resp = _send(self._auth, "POST", "/auth/login", json=body.model_dump())
        return TokenResponse.model_validate(resp.json())

    def refresh(self, refresh_token: str) -> TokenResponse:
        body = RefreshRequest(refresh_token=refresh_token).model_dump()
        return TokenResponse.model_validate(
            _send(self._auth, "POST", "/auth/refresh", json=body).json()
        )

    def logout(self, refresh_token: str) -> None:
        body = RefreshRequest(refresh_token=refresh_token).model_dump()
        _send(self._auth, "POST", "/auth/logout", json=body)

    def me(self, token: str) -> MeResponse:
        return MeResponse.model_validate(_send(self._auth, "GET", "/auth/me", token).json())

    def upload(self, token: str, content: bytes) -> str:
        """영수증 파일을 올리고 영수증 번호를 받는다."""
        resp = _send(self._agent, "POST", "/agent/receipts", token, content=content)
        return ReceiptOut.model_validate(resp.json()).receipt_id

    def claims(self, token: str, box: str) -> list[ClaimOut]:
        rows = _send(self._agent, "GET", f"/agent/claims/{box}", token).json()
        return [ClaimOut.model_validate(row) for row in rows]

    def decide(
        self, token: str, claim_no: str, action: str, version: int, comment: str
    ) -> ActionResult:
        body = {"version": version, "comment": comment}
        resp = _send(self._agent, "POST", f"/agent/claims/{claim_no}/{action}", token, json=body)
        return ActionResult.model_validate(resp.json())

    def categories(self, token: str) -> list[CategoryOut]:
        rows = _send(self._agent, "GET", "/agent/categories", token).json()
        return [CategoryOut.model_validate(row) for row in rows]

    def policies(self, token: str) -> list[PolicyOut]:
        rows = _send(self._agent, "GET", "/agent/policies", token).json()
        return [PolicyOut.model_validate(row) for row in rows]

    def chat(self, token: str, text: str, receipt_id: str | None = None) -> ChatReply:
        body = ChatRequest(text=text, receipt_id=receipt_id).model_dump()
        resp = _send(self._agent, "POST", "/agent/chat", token, json=body)
        return ChatReply.model_validate(resp.json())

    def confirm(self, token: str, action_id: str) -> ActionResult:
        resp = _send(self._agent, "POST", f"/agent/actions/{action_id}/confirm", token)
        return ActionResult.model_validate(resp.json())

    def reject(self, token: str, action_id: str) -> None:
        _send(self._agent, "POST", f"/agent/actions/{action_id}/reject", token)

    def audit(self, token: str, user_id: str = "", decision: str = "") -> list[AuditRow]:
        params = {"user_id": user_id, "decision": decision}
        resp = _send(self._agent, "GET", "/admin/audit", token, params=params)
        return [AuditRow.model_validate(row) for row in resp.json()]

    def documents(self, token: str, query: DocumentQuery) -> list[DocumentRow]:
        params = _query_params(query)
        resp = _send(self._agent, "GET", "/admin/documents", token, params=params)
        return [DocumentRow.model_validate(row) for row in resp.json()]

    def download(
        self, token: str, url: str, params: dict[str, str] | None = None
    ) -> httpx.Response:
        """PDF·CSV처럼 그대로 넘겨줄 파일. 응답(내용·형식·파일 이름)을 통째로 돌려준다."""
        return _send(self._agent, "GET", url, token, params=params)


def _query_params(query: DocumentQuery) -> dict[str, str]:
    """검색 조건 중 채운 칸만 쿼리 매개변수로 (날짜는 2026-12-07 모양의 글자로)."""
    return {k: str(v) for k, v in query.model_dump().items() if v not in (None, "")}


def _send(
    http: httpx.Client,
    method: str,
    url: str,
    token: str = "",
    json: dict[str, Any] | None = None,
    params: dict[str, str] | None = None,
    content: bytes | None = None,
) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else None
    try:
        resp = http.request(method, url, json=json, params=params, content=content, headers=headers)
    except httpx.TransportError as exc:
        raise BackendError("서버에 연결할 수 없습니다") from exc
    if resp.is_error:
        try:
            detail = resp.json()["detail"]
        except ValueError, KeyError, TypeError:
            detail = f"서버 오류가 발생했습니다 ({resp.status_code})"
        raise BackendError(str(detail), resp.status_code)
    return resp
