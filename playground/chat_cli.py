"""터미널 채팅: 로그인해서 메시지 서버에 붙고, 받은 이벤트를 출력하며, 친 줄을 상대에게 보낸다.

실행: uv run python playground/chat_cli.py 내아이디 상대아이디
      (인증 서버 8001, 메시지 서버 8002가 켜져 있어야 한다. 끝내기: Ctrl + D)
"""

import sys
import threading
import uuid

import httpx
from shared.chat import AuthEvent, SendEvent
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect

PASSWORD = "harness-demo-1234"  # 연습용 계정 비밀번호


def print_events(conn: ClientConnection) -> None:
    try:
        for raw in conn:  # 서버가 보내는 것을 하나씩, 연결이 닫힐 때까지
            print("\n[받음]", raw)
    except ConnectionClosed as exc:
        print("\n[연결 닫힘]", exc)


def main() -> None:
    me, peer = sys.argv[1], sys.argv[2]
    login = {"username": me, "password": PASSWORD}
    token = httpx.post("http://127.0.0.1:8001/auth/login", json=login).json()["access_token"]
    with connect("ws://127.0.0.1:8002/ws") as conn:
        conn.send(AuthEvent(token=token).model_dump_json())  # 첫 메시지는 반드시 토큰
        threading.Thread(target=print_events, args=(conn,), daemon=True).start()
        for line in sys.stdin:  # 키보드로 한 줄 칠 때마다
            if line.strip():
                event = SendEvent(to=peer, body=line.strip(), client_id=uuid.uuid4().hex)
                conn.send(event.model_dump_json())


if __name__ == "__main__":
    main()
