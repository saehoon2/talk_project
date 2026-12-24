"""Notifier의 실제 구현: 메시지 서버의 /notify를 HTTP로 부른다."""

import uuid

import httpx
from shared.notify import SERVICE_KEY_HEADER, NotifyRequest, NotifyResponse

from agent_server.core.notify import NotifyError


class HttpNotifier:
    def __init__(self, http: httpx.Client, service_key: str) -> None:
        self._http = http  # 메시지 서버 주소(base_url)와 제한 시간은 만든 쪽이 정한다
        self._key = service_key

    def notify(self, to: str, body: str) -> int:
        request = NotifyRequest(to=to, body=body, notice_id=uuid.uuid4().hex)
        headers = {SERVICE_KEY_HEADER: self._key}
        try:
            resp = self._http.post("/notify", json=request.model_dump(), headers=headers)
        except httpx.TransportError as exc:
            raise NotifyError("메시지 서버에 연결할 수 없습니다") from exc
        if resp.is_error:
            raise NotifyError(f"메시지 서버가 거절했습니다 ({resp.status_code})")
        return NotifyResponse.model_validate(resp.json()).message_id
