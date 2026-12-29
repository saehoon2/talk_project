"""People의 실제 구현: 인증 서버의 /staff에서 직원 정보를 가져온다."""

import threading
import time
from collections.abc import Callable

import httpx
from pydantic import TypeAdapter
from shared.auth_api import UserSummary
from shared.notify import SERVICE_KEY_HEADER

from agent_server.slices.approval.org import PeopleError

KEEP_SECONDS = 60.0  # 팀장이 바뀌면 늦어도 이 시간 안에 반영된다
RETRY_SECONDS = 10.0  # 실패한 뒤 이만큼은 다시 묻지 않는다 (요청마다 기다리지 않게)
_staff = TypeAdapter(list[UserSummary])


class HttpPeople:
    """받아 온 목록을 잠깐 들고 있는다. 인증 서버가 꺼지면 마지막으로 받은 목록을 쓴다."""

    def __init__(
        self, http: httpx.Client, service_key: str, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._http = http
        self._key = service_key
        self._clock = clock
        self._lock = threading.Lock()
        self._people: list[UserSummary] | None = None
        self._until: float | None = None  # 이때까지는 다시 묻지 않는다

    def all(self) -> list[UserSummary]:
        with self._lock:
            now = self._clock()
            if self._until is None or now >= self._until:
                fresh = self._fetch()
                self._until = now + (RETRY_SECONDS if fresh is None else KEEP_SECONDS)
                self._people = self._people if fresh is None else fresh
            if self._people is None:
                raise PeopleError("직원 정보를 확인할 수 없어요. 잠시 뒤 다시 시도해 주세요")
            return self._people

    def _fetch(self) -> list[UserSummary] | None:
        try:
            resp = self._http.get("/staff", headers={SERVICE_KEY_HEADER: self._key})
            resp.raise_for_status()
            return _staff.validate_json(resp.content)
        except httpx.HTTPError, ValueError:  # 꺼짐·거절·모르는 형식
            return None
