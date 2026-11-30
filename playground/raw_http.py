"""HTTP도 결국 소켓 위의 '정해진 모양의 글자'라는 것을 확인한다 (학습용).

인증 서버(8001)를 켜 둔 상태에서 실행: uv run python playground/raw_http.py
"""

import socket

request = (
    "GET /health HTTP/1.1\r\n"  # 요청 줄: 메서드, 경로, 버전
    "Host: 127.0.0.1:8001\r\n"  # 헤더들 …
    "Connection: close\r\n"
    "\r\n"  # 빈 줄 = 헤더 끝
)

with socket.create_connection(("127.0.0.1", 8001)) as sock:
    sock.sendall(request.encode("ascii"))
    chunks = []
    while chunk := sock.recv(4096):  # 서버가 연결을 닫을 때까지 받는다
        chunks.append(chunk)

print(b"".join(chunks).decode("utf-8"))
