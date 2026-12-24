"""/notify 계약: 업무도우미 서버가 메시지 서버에 '이 사람에게 알림을 전해 달라'고 하는 형식."""

from pydantic import BaseModel, Field

from shared.chat import Username

ASSISTANT = "assistant"  # 알림을 보낸 사람으로 표시되는 아이디 (사람 계정이 아님)
SERVICE_KEY_HEADER = "X-Service-Key"  # 서버끼리만 아는 비밀 열쇠를 담는 헤더


class NotifyRequest(BaseModel):
    to: Username
    body: str = Field(min_length=1, max_length=2000)
    notice_id: str = Field(min_length=1, max_length=64)  # 다시 보내도 한 번만 전달(멱등)


class NotifyResponse(BaseModel):
    message_id: int
