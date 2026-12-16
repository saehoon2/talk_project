"""앱 조립 지점: 서버 주소를 정하고, 창을 만들고, 창끼리 연결한다.

실행: uv run harnesstalk (인증 서버가 먼저 켜져 있어야 한다)
"""

import os
import sys

import httpx
from PySide6.QtWidgets import QApplication, QWidget
from shared.auth_api import MeResponse

from messenger_client.auth_client import AuthClient
from messenger_client.home_window import HomeWindow
from messenger_client.login_window import LoginWindow


def main() -> int:
    app = QApplication(sys.argv)
    base_url = os.environ.get("HTK_AUTH_URL", "http://127.0.0.1:8001")
    client = AuthClient(httpx.Client(base_url=base_url, timeout=5.0))

    login = LoginWindow(client)
    opened: list[QWidget] = []  # 창 객체가 사라지지 않게 붙잡아 둔다

    def open_home(token: str, me: MeResponse) -> None:
        # 토큰은 메모리에만 둔다 (파일에 저장하지 않음). 2권에서 메시지 서버 접속에 쓴다.
        home = HomeWindow(me)
        opened.append(home)
        home.show()
        login.close()

    login.logged_in.connect(open_home)
    login.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
