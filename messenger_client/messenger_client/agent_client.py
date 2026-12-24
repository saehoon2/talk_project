"""업무도우미 서버의 HTTP 창구. 토큰 만료로 401이면 갱신해서 한 번 더 보낸다."""

from typing import Any

import httpx
from shared.agent_api import ActionResult, ChatReply, ChatRequest

from messenger_client.session import Session


class AgentError(Exception):
    """화면에 그대로 보여 줄 수 있는 실패 이유."""


class AgentClient:
    def __init__(self, http: httpx.Client, session: Session) -> None:
        self._http = http
        self._session = session

    def chat(self, text: str) -> ChatReply:
        resp = self._post("/agent/chat", ChatRequest(text=text).model_dump())
        return ChatReply.model_validate(resp.json())

    def confirm(self, action_id: str) -> ActionResult:
        resp = self._post(f"/agent/actions/{action_id}/confirm", None)
        return ActionResult.model_validate(resp.json())

    def reject(self, action_id: str) -> None:
        self._post(f"/agent/actions/{action_id}/reject", None)

    def _post(self, url: str, body: dict[str, Any] | None) -> httpx.Response:
        token = self._session.access_token
        try:
            resp = self._http.post(url, json=body, headers=_bearer(token))
            if resp.status_code == 401:
                token = self._session.renew(token)
                resp = self._http.post(url, json=body, headers=_bearer(token))
        except httpx.TransportError as exc:
            raise AgentError("업무도우미 서버에 연결할 수 없습니다") from exc
        if resp.status_code == 404:
            raise AgentError(resp.json()["detail"])
        if resp.is_error:
            raise AgentError(f"업무도우미 서버 오류 ({resp.status_code})")
        return resp


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
