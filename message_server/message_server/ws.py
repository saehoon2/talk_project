"""WebSocket 연결 하나의 일생: 인증 → 접속 알림 → 이벤트 받기 반복 → 끊기면 정리."""

import asyncio
import time

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from shared.chat import (
    AuthEvent,
    ErrorEvent,
    PresenceEvent,
    ReadEvent,
    ReadyEvent,
    SendEvent,
    client_event,
)
from shared.claims import TokenClaims

from message_server.chat import ChatService
from message_server.hub import ConnectionHub
from message_server.security import InvalidTokenError, verify_access_token

AUTH_TIMEOUT_SECONDS = 5.0  # 연결 뒤 이 시간 안에 토큰을 보내야 한다
CLOSE_UNAUTHORIZED = 4401  # 4000~4999는 앱끼리 뜻을 정해 쓰는 닫기 번호


async def authenticate(socket: WebSocket, public_key_pem: bytes) -> TokenClaims | None:
    """첫 메시지로 토큰을 받아 확인한다. 실패하면 4401로 닫고 None을 돌려준다."""
    try:
        raw = await asyncio.wait_for(socket.receive_text(), AUTH_TIMEOUT_SECONDS)
        event = client_event.validate_json(raw)
        if not isinstance(event, AuthEvent):
            raise ValueError("첫 메시지는 auth여야 합니다")
        return verify_access_token(event.token, public_key_pem)
    except WebSocketDisconnect:
        return None
    except TimeoutError, ValueError, InvalidTokenError:  # ValidationError도 ValueError의 한 종류
        await socket.close(code=CLOSE_UNAUTHORIZED, reason="unauthorized")
        return None


async def serve_connection(
    socket: WebSocket, public_key_pem: bytes, hub: ConnectionHub, chat: ChatService
) -> None:
    await socket.accept()
    claims = await authenticate(socket, public_key_pem)
    if claims is None:
        return
    user = claims.sub
    if hub.add(user, socket):  # 이 사람의 첫 연결이면 다른 사람들에게 '접속함'을 알린다
        await hub.broadcast(PresenceEvent(username=user, online=True), exclude=user)
    try:
        await socket.send_text(ReadyEvent(username=user, online=hub.online()).model_dump_json())
        while True:
            # 다음 메시지를 기다리되 토큰이 끝나는 때까지만. 정지된 계정이 계속 붙어 있지 못한다
            left = max(0.0, claims.exp - time.time())
            raw = await asyncio.wait_for(socket.receive_text(), left)
            try:
                event = client_event.validate_json(raw)
            except ValidationError:
                error = ErrorEvent(detail="형식이 맞지 않는 메시지입니다")
                await socket.send_text(error.model_dump_json())
                continue
            match event:
                case SendEvent():
                    await chat.send(user, event)
                case ReadEvent():
                    await chat.read(user, event)
                case AuthEvent():
                    error = ErrorEvent(detail="이미 인증된 연결입니다")
                    await socket.send_text(error.model_dump_json())
    except TimeoutError:  # 앱은 새 토큰을 받아 바로 다시 붙는다
        await socket.close(code=CLOSE_UNAUTHORIZED, reason="token expired")
    except WebSocketDisconnect:
        pass  # 앱이 닫혔거나 네트워크가 끊김 — 아래 finally에서 정리한다
    finally:
        if hub.remove(user, socket):  # 마지막 연결이 끊겼으면 '나감'을 알린다
            await hub.broadcast(PresenceEvent(username=user, online=False))
