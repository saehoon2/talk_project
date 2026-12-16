"""WebSocket 연습용 서버: 받은 글자를 앞에 '서버가 받음:'을 붙여 돌려준다.

실행: uv run uvicorn playground.ws_echo_server:app --port 9001
"""

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI()


@app.websocket("/echo")
async def echo(socket: WebSocket) -> None:
    await socket.accept()  # 업그레이드 요청을 받아들인다 (101 Switching Protocols)
    print("연결됨:", socket.client)
    try:
        while True:  # 연결이 살아 있는 동안 계속
            text = await socket.receive_text()
            print("받음:", text)
            await socket.send_text(f"서버가 받음: {text}")
    except WebSocketDisconnect as exc:
        print("끊김: 닫기 번호", exc.code)
