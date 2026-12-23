"""화면 테스트. 창을 실제로 띄우지 않고(offscreen) 버튼을 눌러 본다."""

from auth_service.demo_users import DEMO_PASSWORD
from fastapi.testclient import TestClient
from messenger_client.auth_client import AuthClient
from messenger_client.home_window import HomeWindow
from messenger_client.login_window import LoginWindow
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot
from shared.auth_api import MeResponse


def make_window(qtbot: QtBot, auth_http: TestClient) -> LoginWindow:
    window = LoginWindow(AuthClient(auth_http))
    qtbot.addWidget(window)
    return window


def test_로그인에_성공하면_logged_in_시그널이_나온다(qtbot: QtBot, auth_http: TestClient) -> None:
    window = make_window(qtbot, auth_http)
    window.username.setText("lee")
    window.password.setText(DEMO_PASSWORD)
    with qtbot.waitSignal(window.logged_in, timeout=5000) as blocker:
        qtbot.mouseClick(window.login_button, Qt.MouseButton.LeftButton)
    token, me = blocker.args
    assert token.access_token.count(".") == 2
    assert me.display_name == "이서연"


def test_실패하면_이유를_보여_주고_다시_누를_수_있다(qtbot: QtBot, auth_http: TestClient) -> None:
    window = make_window(qtbot, auth_http)
    window.username.setText("lee")
    window.password.setText("wrong-password")
    qtbot.mouseClick(window.login_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(window.login_button.isEnabled, timeout=5000)
    assert window.status.text() == "아이디 또는 비밀번호가 올바르지 않습니다"
    assert window.password.text() == ""  # 틀린 비밀번호는 지운다


def test_첫_화면은_이름과_역할을_보여_준다(qtbot: QtBot) -> None:
    me = MeResponse(username="park", display_name="박지호", role="finance", dept="재무팀")
    home = HomeWindow(me)
    qtbot.addWidget(home)
    assert "박지호" in home.greeting.text()
    assert home.detail.text() == "재무 · 재무팀 · 아이디 park"
