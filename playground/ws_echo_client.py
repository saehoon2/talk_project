"""WebSocket 연습용 클라이언트: 연결 하나로 세 번 보내고 세 번 받는다.

실행: uv run python playground/ws_echo_client.py   (ws_echo_server가 먼저 켜져 있어야 한다)
"""

from websockets.sync.client import connect

with connect("ws://127.0.0.1:9001/echo") as conn:  # 연결은 with 덩어리 동안 열려 있다
    for text in ["안녕", "두 번째", "세 번째"]:
        conn.send(text)
        print("보냄:", text, "→", conn.recv())
print("연결을 닫았습니다")
