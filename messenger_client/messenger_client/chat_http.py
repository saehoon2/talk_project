"""메시지 서버의 HTTP 창구(대화 목록·이전 대화). 토큰 만료로 401이면 갱신해서 한 번 더 묻는다."""

from typing import Any

import httpx
from shared.chat import ConversationOut, MessageOut

from messenger_client.session import Session


class ChatHttpError(Exception):
    """화면에 그대로 보여 줄 수 있는 실패 이유."""


class ChatHttp:
    def __init__(self, http: httpx.Client, session: Session) -> None:
        self._http = http
        self._session = session

    def conversations(self) -> list[ConversationOut]:
        return [ConversationOut.model_validate(c) for c in self._get("/conversations", {})]

    def messages(self, conversation_id: int, before: int | None = None) -> list[MessageOut]:
        params = {} if before is None else {"before": before}
        found = self._get(f"/conversations/{conversation_id}/messages", params)
        return [MessageOut.model_validate(m) for m in found]

    def _get(self, url: str, params: dict[str, int]) -> Any:
        token = self._session.access_token
        try:
            resp = self._http.get(url, params=params, headers=_bearer(token))
            if resp.status_code == 401:  # 15분이 지나 만료 → 갱신해서 한 번만 다시
                token = self._session.renew(token)
                resp = self._http.get(url, params=params, headers=_bearer(token))
        except httpx.TransportError as exc:
            raise ChatHttpError("메시지 서버에 연결할 수 없습니다") from exc
        if resp.is_error:
            raise ChatHttpError(f"메시지 서버 오류 ({resp.status_code})")
        return resp.json()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
