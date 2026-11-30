"""가장 작은 서버: 접속을 기다렸다가, 받은 글자를 대문자로 바꿔 돌려준다 (학습용).

실행: uv run python playground/echo_server.py
"""

import socket

HOST, PORT = "127.0.0.1", 9000

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))  # 이 주소·포트로 오는 연결은 내가 받겠다
    server.listen()  # 연결을 기다리기 시작
    print(f"[서버] {HOST}:{PORT} 에서 기다리는 중")
    for _ in range(2):  # 연결 두 번만 받고 끝낸다
        conn, addr = server.accept()  # 클라이언트가 올 때까지 여기서 멈춰 있다
        with conn:
            data = conn.recv(1024)  # 바이트로 받는다
            print(f"[서버] {addr} 에게서 받음: {data!r}")
            conn.sendall(data.upper())
    print("[서버] 종료")
