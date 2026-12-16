"""메시지 서버와 앱이 주고받는 형식 — 실시간 이벤트(WebSocket)와 대화 조회(HTTP)의 계약.

이벤트는 모두 type 칸으로 종류를 구분한다. 받는 쪽은 type을 보고 어떤 모델로 읽을지 정한다.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

Username = Annotated[str, Field(min_length=3, max_length=30, pattern=r"^[a-z0-9_]+$")]


class MessageOut(BaseModel):
    id: int  # 서버가 붙이는 번호. 클수록 나중 메시지
    conversation_id: int
    sender: str
    body: str
    sent_at: datetime


class ConversationOut(BaseModel):
    id: int
    peer: str  # 1:1 대화 상대
    last_message: MessageOut | None
    unread: int  # 내가 아직 읽지 않은 메시지 수


# ── 앱 → 서버 ──────────────────────────────
class AuthEvent(BaseModel):
    type: Literal["auth"] = "auth"
    token: str


class SendEvent(BaseModel):
    type: Literal["send"] = "send"
    to: Username
    body: str = Field(min_length=1, max_length=2000)
    # 앱이 메시지마다 붙이는 번호. 같은 번호로 다시 보내도 서버는 한 번만 저장한다
    client_id: str = Field(min_length=1, max_length=64)


class ReadEvent(BaseModel):
    type: Literal["read"] = "read"
    conversation_id: int
    up_to: int  # 이 번호의 메시지까지 읽었다


ClientEvent = Annotated[AuthEvent | SendEvent | ReadEvent, Field(discriminator="type")]
client_event: TypeAdapter[AuthEvent | SendEvent | ReadEvent] = TypeAdapter(ClientEvent)


# ── 서버 → 앱 ──────────────────────────────
class ReadyEvent(BaseModel):
    type: Literal["ready"] = "ready"
    username: str
    online: list[str]  # 지금 접속해 있는 사람들


class MessageEvent(BaseModel):
    type: Literal["message"] = "message"
    message: MessageOut
    client_id: str | None = None  # 보낸 사람에게만 채운다 (내가 보낸 것임을 알아보게)


class ReadReceiptEvent(BaseModel):
    type: Literal["read_receipt"] = "read_receipt"
    conversation_id: int
    reader: str
    up_to: int


class PresenceEvent(BaseModel):
    type: Literal["presence"] = "presence"
    username: str
    online: bool


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    detail: str


type AnyServerEvent = ReadyEvent | MessageEvent | ReadReceiptEvent | PresenceEvent | ErrorEvent
ServerEvent = Annotated[
    ReadyEvent | MessageEvent | ReadReceiptEvent | PresenceEvent | ErrorEvent,
    Field(discriminator="type"),
]
server_event: TypeAdapter[AnyServerEvent] = TypeAdapter(ServerEvent)
