"""메시지 서버와의 실시간 연결. 별도 스레드에서 계속 받고, 받은 이벤트는 시그널로 화면에 넘긴다.

끊기면 1초, 2초, 4초 … 최대 10초까지 늘려 가며 기다렸다가 다시 붙는다(재접속).
토큰이 만료돼 4401로 거절당하면 리프레시 토큰으로 새 토큰을 받아 바로 다시 붙는다.
"""

import threading
import uuid

from pydantic import BaseModel
from PySide6.QtCore import QObject, Signal
from shared.chat import AuthEvent, ReadEvent, ReadyEvent, SendEvent, server_event
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect

from messenger_client.auth_client import AuthOfflineError, LoginError
from messenger_client.session import Session

CLOSE_UNAUTHORIZED = 4401  # 메시지 서버 ws.py와 같은 번호
MAX_DELAY_SECONDS = 10.0


class OfflineError(Exception):
    """지금은 서버와 연결돼 있지 않아 보낼 수 없음."""


class ChatConnection(QObject):
    event_received = Signal(object)  # 서버 이벤트 하나 (ReadyEvent, MessageEvent …)
    status_changed = Signal(str)  # 화면 아래에 보여 줄 연결 상태 문장

    def __init__(self, url: str, session: Session) -> None:
        super().__init__()
        self._url = url
        self._session = session
        self._conn: ClientConnection | None = None
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        conn = self._conn
        if conn is not None:
            conn.close()
        self._thread.join(timeout=5)

    def send_message(self, to: str, body: str) -> str:
        """보내고, 이 메시지에 붙인 client_id를 돌려준다(서버 확인과 짝 맞추기용)."""
        client_id = uuid.uuid4().hex
        self._send(SendEvent(to=to, body=body, client_id=client_id))
        return client_id

    def mark_read(self, conversation_id: int, up_to: int) -> None:
        self._send(ReadEvent(conversation_id=conversation_id, up_to=up_to))

    def _send(self, event: BaseModel) -> None:
        conn = self._conn
        if conn is None:
            raise OfflineError("서버와 연결돼 있지 않습니다")
        try:
            conn.send(event.model_dump_json())
        except ConnectionClosed as exc:
            raise OfflineError("서버와 연결이 끊겼습니다") from exc

    def _run(self) -> None:
        """연결 → 받기 반복 → 끊기면 기다렸다 다시. stop()을 부를 때까지 계속한다."""
        delay = 1.0
        renewed = False  # 토큰을 바꾼 뒤 아직 한 번도 제대로 붙지 못했나
        token = self._session.access_token
        while not self._stopping.is_set():
            try:
                with connect(self._url, open_timeout=5) as conn:
                    conn.send(AuthEvent(token=token).model_dump_json())  # 첫 메시지는 토큰
                    self._conn = conn
                    for raw in conn:  # 서버가 보낸 것을 하나씩. 정상 종료면 반복이 끝난다
                        event = server_event.validate_json(raw)
                        if isinstance(event, ReadyEvent):
                            renewed = False
                            delay = 1.0  # 제대로 붙었으면 기다리는 시간을 처음으로
                            self.status_changed.emit("연결됨")
                        self.event_received.emit(event)
            except ConnectionClosed as exc:
                if exc.rcvd is not None and exc.rcvd.code == CLOSE_UNAUTHORIZED:
                    try:
                        token = self._session.renew(token)
                    except AuthOfflineError:
                        renewed = True  # 인증 서버가 잠깐 꺼짐: 기다렸다가 다시
                    except LoginError:
                        self.status_changed.emit("로그인이 만료됐습니다. 다시 로그인해 주세요")
                        return
                    if not renewed:
                        renewed = True
                        continue  # 새 토큰으로 바로 다시 붙는다. 또 거절당하면 기다린다
            except OSError:  # 서버가 꺼져 있음(연결 거부), 시간 초과 등
                pass
            finally:
                self._conn = None
            if self._stopping.is_set():
                return
            self.status_changed.emit(f"연결이 끊겼습니다 · {delay:.0f}초 뒤 다시 연결합니다")
            self._stopping.wait(delay)  # 기다리는 동안 stop()이 불리면 바로 깨어난다
            delay = min(delay * 2, MAX_DELAY_SECONDS)
