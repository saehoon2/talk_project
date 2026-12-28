"""로그인 창. 서버 요청은 작업 스레드에서 해서, 기다리는 동안에도 창이 멈추지 않게 한다."""

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from messenger_client.auth_client import AuthClient, LoginError


class _LoginSignals(QObject):
    succeeded = Signal(object, object)  # (TokenResponse, MeResponse)
    failed = Signal(str)  # 화면에 보여 줄 실패 이유


class _LoginTask(QRunnable):
    """작업 스레드에서 실행된다. 화면은 건드리지 않고, 결과를 시그널로만 알린다."""

    def __init__(self, client: AuthClient, username: str, password: str) -> None:
        super().__init__()
        self.signals = _LoginSignals()
        self._client = client
        self._username = username
        self._password = password

    def run(self) -> None:
        try:
            token = self._client.login(self._username, self._password)
            me = self._client.me(token.access_token)
        except LoginError as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.succeeded.emit(token, me)


class LoginWindow(QWidget):
    logged_in = Signal(object, object)  # 로그인에 성공하면 (토큰 묶음, 내 정보)를 알린다

    def __init__(self, client: AuthClient) -> None:
        super().__init__()
        self._client = client
        self._task: _LoginTask | None = None
        self.setWindowTitle("하네스톡 로그인")
        self.setObjectName("window")
        self.setFixedWidth(360)

        self.username = QLineEdit(placeholderText="아이디")
        self.password = QLineEdit(placeholderText="비밀번호")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.login_button = QPushButton("로그인")
        self.login_button.setObjectName("primary")
        self.status = QLabel("")
        self.status.setStyleSheet("color: #b42318;")

        form = QFormLayout()
        form.addRow("아이디", self.username)
        form.addRow("비밀번호", self.password)
        heading = QLabel("하네스톡 우리회사 사내 메신저")
        heading.setObjectName("title")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(14)
        layout.addWidget(heading)
        layout.addLayout(form)
        layout.addWidget(self.login_button)
        layout.addWidget(self.status)

        self.login_button.clicked.connect(self._start_login)
        self.password.returnPressed.connect(self._start_login)

    def _start_login(self) -> None:
        self.login_button.setEnabled(False)  # 두 번 누르기 방지
        self.status.setText("로그인 중…")
        self._task = _LoginTask(self._client, self.username.text(), self.password.text())
        self._task.signals.succeeded.connect(self._on_success)
        self._task.signals.failed.connect(self._on_failure)
        QThreadPool.globalInstance().start(self._task)

    def _on_success(self, token: object, me: object) -> None:
        self.status.setText("")
        self.logged_in.emit(token, me)

    def _on_failure(self, message: str) -> None:
        self.login_button.setEnabled(True)
        self.status.setText(message)
        self.password.clear()
