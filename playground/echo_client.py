"""가장 작은 클라이언트: 서버에 접속해 한 줄 보내고, 답을 받아 출력한다 (학습용).

실행: uv run python playground/echo_client.py hello
"""

import socket
import sys

HOST, PORT = "127.0.0.1", 9000
message = sys.argv[1] if len(sys.argv) > 1 else "hello"

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
    client.connect((HOST, PORT))  # 서버에 전화 걸기
    client.sendall(message.encode("utf-8"))  # 글자 → 바이트
    reply = client.recv(1024)
    print(f"[클라이언트] 보냄: {message!r} → 받음: {reply.decode('utf-8')!r}")
