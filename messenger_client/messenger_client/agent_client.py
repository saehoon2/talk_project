"""업무도우미 서버의 HTTP 창구. 토큰 만료로 401이면 갱신해서 한 번 더 보낸다."""

from typing import Any

import httpx
from shared.agent_api import (
    ActionResult,
    ChatReply,
    ChatRequest,
    ClaimOut,
    DecideRequest,
    PolicyOut,
    ReceiptOut,
)

from messenger_client.session import Session


class AgentError(Exception):
    """화면에 그대로 보여 줄 수 있는 실패 이유."""


class AgentClient:
    def __init__(self, http: httpx.Client, session: Session) -> None:
        self._http = http
        self._session = session

    def chat(self, text: str, receipt_id: str | None = None) -> ChatReply:
        body = ChatRequest(text=text, receipt_id=receipt_id).model_dump()
        return ChatReply.model_validate(self._send("POST", "/agent/chat", json=body).json())

    def confirm(self, action_id: str) -> ActionResult:
        resp = self._send("POST", f"/agent/actions/{action_id}/confirm")
        return ActionResult.model_validate(resp.json())

    def reject(self, action_id: str) -> None:
        self._send("POST", f"/agent/actions/{action_id}/reject")

    def upload(self, content: bytes) -> str:
        """영수증 파일을 올리고 영수증 번호를 받는다."""
        resp = self._send("POST", "/agent/receipts", content=content)
        return ReceiptOut.model_validate(resp.json()).receipt_id

    def claims(self, box: str) -> list[ClaimOut]:
        """box: mine(내 청구) 또는 inbox(결재함)."""
        rows = self._send("GET", f"/agent/claims/{box}").json()
        return [ClaimOut.model_validate(row) for row in rows]

    def decide(self, claim: ClaimOut, action: str, comment: str = "") -> ActionResult:
        """action: approve · reject · fix(보완 요청) · answer(보완 제출)."""
        body = DecideRequest(version=claim.version, comment=comment).model_dump()
        resp = self._send("POST", f"/agent/claims/{claim.claim_no}/{action}", json=body)
        return ActionResult.model_validate(resp.json())

    def receipt(self, claim_no: str) -> tuple[bytes, str]:
        """영수증 원본과 형식(image/png 등)."""
        resp = self._send("GET", f"/agent/claims/{claim_no}/receipt")
        return resp.content, resp.headers.get("content-type", "")

    def policies(self) -> list[PolicyOut]:
        return [PolicyOut.model_validate(p) for p in self._send("GET", "/agent/policies").json()]

    def policy_pdf(self, title: str) -> bytes:
        return self._send("GET", f"/agent/policies/{title}.pdf").content

    def _send(
        self,
        method: str,
        url: str,
        json: dict[str, Any] | None = None,
        content: bytes | None = None,
    ) -> httpx.Response:
        def once(token: str) -> httpx.Response:
            return self._http.request(
                method, url, json=json, content=content, headers=_bearer(token)
            )

        token = self._session.access_token
        try:
            resp = once(token)
            if resp.status_code == 401:
                resp = once(self._session.renew(token))
        except httpx.TransportError as exc:
            raise AgentError("업무도우미 서버에 연결할 수 없습니다") from exc
        if resp.is_error:
            raise AgentError(_reason(resp))
        return resp


def _reason(resp: httpx.Response) -> str:
    try:
        detail = resp.json()["detail"]
    except ValueError, KeyError, TypeError:
        detail = None
    return detail if isinstance(detail, str) else f"업무도우미 서버 오류 ({resp.status_code})"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
