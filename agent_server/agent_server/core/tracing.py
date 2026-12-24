"""LLM 호출 추적. 기본은 아무것도 하지 않고(NoopTracer), 설정하면 Langfuse로 기록을 보낸다."""

import contextlib
import uuid
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Protocol

import httpx

# 지금 처리 중인 요청의 번호. API가 요청마다 넣고, 추적 기록이 같은 번호로 묶인다
current_request_id: ContextVar[str] = ContextVar("current_request_id", default="no-request")


class Tracer(Protocol):
    def generation(
        self, model: str, prompt: Any, completion: Any, started: datetime, ended: datetime
    ) -> None: ...


class NoopTracer:
    """추적을 끈 상태. 아무것도 보내지 않는다."""

    def generation(
        self, model: str, prompt: Any, completion: Any, started: datetime, ended: datetime
    ) -> None:
        return None


class LangfuseTracer:
    """Langfuse 수집 API(/api/public/ingestion)에 HTTP로 기록을 보낸다."""

    def __init__(self, http: httpx.Client) -> None:
        self._http = http  # 주소(base_url)와 인증(공개키·비밀키)은 만든 쪽이 정한다

    def generation(
        self, model: str, prompt: Any, completion: Any, started: datetime, ended: datetime
    ) -> None:
        trace_id = current_request_id.get()
        now = ended.isoformat()
        batch = [
            {
                "id": uuid.uuid4().hex,
                "type": "trace-create",
                "timestamp": now,
                "body": {"id": trace_id, "name": "agent-chat"},
            },
            {
                "id": uuid.uuid4().hex,
                "type": "generation-create",
                "timestamp": now,
                "body": {
                    "id": uuid.uuid4().hex,
                    "traceId": trace_id,
                    "name": "propose",
                    "model": model,
                    "input": prompt,
                    "output": completion,
                    "startTime": started.isoformat(),
                    "endTime": now,
                },
            },
        ]
        with contextlib.suppress(httpx.TransportError):  # 추적이 실패해도 업무는 계속한다
            self._http.post("/api/public/ingestion", json={"batch": batch})
