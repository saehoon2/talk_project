"""앱 조립 지점: 서버 주소를 정하고, 창을 만들고, 창끼리 연결한다.

실행: uv run harnesstalk   (인증 8001 · 메시지 8002 · 업무도우미 8003 서버가 먼저 켜져 있어야 한다)
"""

import os
import sys

import httpx
from PySide6.QtWidgets import QApplication, QWidget
from shared.auth_api import MeResponse, TokenResponse

from messenger_client import theme
from messenger_client.agent_client import AgentClient
from messenger_client.assistant_tab import AssistantTab
from messenger_client.auth_client import AuthClient
from messenger_client.chat_connection import ChatConnection
from messenger_client.chat_http import ChatHttp
from messenger_client.chat_window import ChatWindow
from messenger_client.login_window import LoginWindow
from messenger_client.main_window import MainWindow
from messenger_client.session import Session


def main() -> int:
    app = QApplication(sys.argv)
    theme.apply(app)
    auth_url = os.environ.get("HTK_AUTH_URL", "http://127.0.0.1:8001")
    message_url = os.environ.get("HTK_MESSAGE_URL", "http://127.0.0.1:8002")
    ws_url = os.environ.get("HTK_MESSAGE_WS", "ws://127.0.0.1:8002/ws")
    agent_url = os.environ.get("HTK_AGENT_URL", "http://127.0.0.1:8003")
    auth = AuthClient(httpx.Client(base_url=auth_url, timeout=httpx.Timeout(5.0, connect=3.0)))

    login = LoginWindow(auth)
    opened: list[QWidget] = []  # 창 객체가 사라지지 않게 붙잡아 둔다

    def open_main(tokens: TokenResponse, me: MeResponse) -> None:
        session = Session(auth, tokens, me)  # 토큰은 메모리에만 둔다 (파일에 저장하지 않음)
        chat_http = ChatHttp(
            httpx.Client(base_url=message_url, timeout=httpx.Timeout(5.0, connect=3.0)), session
        )
        connection = ChatConnection(ws_url, session)
        chat = ChatWindow(me, chat_http, connection, lambda: auth.users(session.access_token))
        agent = AgentClient(
            httpx.Client(base_url=agent_url, timeout=httpx.Timeout(60.0, connect=3.0)), session
        )
        window = MainWindow(chat, AssistantTab(agent, me), me)
        connection.event_received.connect(window.handle_event)
        connection.status_changed.connect(chat.status.setText)
        app.aboutToQuit.connect(connection.stop)  # 앱을 닫을 때: 연결 닫기 → 로그아웃
        app.aboutToQuit.connect(session.logout)
        opened.append(window)
        window.show()
        login.close()
        connection.start()

    login.logged_in.connect(open_main)
    login.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
