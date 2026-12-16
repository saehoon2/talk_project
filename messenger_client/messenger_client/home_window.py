"""로그인 뒤 첫 화면. 2권에서 대화 목록·채팅 화면으로 바뀐다."""

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget
from shared.auth_api import MeResponse

ROLE_NAMES = {
    "employee": "직원",
    "team_lead": "팀장",
    "finance": "재무",
    "admin": "관리자",
    "demo": "체험",
}


class HomeWindow(QWidget):
    def __init__(self, me: MeResponse) -> None:
        super().__init__()
        self.setWindowTitle("하네스톡")
        self.setMinimumWidth(320)
        self.greeting = QLabel(f"<b>{me.display_name}</b>님, 환영합니다")
        self.detail = QLabel(f"{ROLE_NAMES[me.role]} · {me.dept} · 아이디 {me.username}")
        layout = QVBoxLayout(self)
        layout.addWidget(self.greeting)
        layout.addWidget(self.detail)
        layout.addWidget(QLabel("대화 기능은 2권에서 만듭니다."))
