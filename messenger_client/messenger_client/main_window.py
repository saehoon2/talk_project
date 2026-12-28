"""로그인 뒤 큰 창: 왼쪽 메뉴(메시지 · 업무도우미 · 조직도 · 설정)와 오른쪽 화면, 알림 창."""

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shared.agent_api import CardRow
from shared.auth_api import MeResponse, UserSummary
from shared.chat import AnyServerEvent

from messenger_client import theme
from messenger_client.assistant_tab import AssistantTab
from messenger_client.chat_window import ChatWindow
from messenger_client.home_window import ROLE_NAMES
from messenger_client.widgets import (
    Avatar,
    Stream,
    button,
    clear,
    count_badge,
    header,
    label,
    list_row,
    plain_block,
    rows_view,
)

MENU = [("chat", "메시지"), ("bot", "업무도우미"), ("people", "조직도"), ("gear", "설정")]
TOAST_MS = 8000


class Toast(QFrame):
    """오른쪽 아래에 잠깐 뜨는 업무도우미 알림."""

    def __init__(self, parent: QWidget, on_open: MainWindow) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.setFixedWidth(350)
        box = QVBoxLayout(self)
        box.setContentsMargins(15, 12, 15, 13)
        top = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(theme.pixmap("bell", theme.BLUE, 20))
        top.addWidget(icon)
        top.addWidget(label("업무도우미 알림", "strong"))
        top.addStretch()
        top.addWidget(button("✕", self.hide, "icon"))
        box.addLayout(top)
        self.words = QVBoxLayout()
        box.addLayout(self.words)
        self.open_button = button("업무도우미 열기", on_open.open_notice)
        box.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.text = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def say(self, text: str, button_text: str) -> None:
        self.text = text
        clear(self.words)
        self.words.addWidget(plain_block(text, 312))
        self.open_button.setText(button_text)
        self.adjustSize()
        self.show()
        self.raise_()
        self._timer.start(TOAST_MS)


def people_page(people: list[UserSummary]) -> QWidget:
    """조직도: 부서별 사람 목록."""
    page = QWidget()
    page.setObjectName("ground")
    page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    box = QVBoxLayout(page)
    box.setContentsMargins(0, 0, 0, 0)
    top, _, _ = header("조직도", f"한빛마켓 · {len(people)}명", None)
    box.addWidget(top)
    flow = Stream()
    flow.reset(follow=False)
    for dept in dict.fromkeys(p.dept for p in people):
        flow.add(label(dept, "title"))
        for person in (p for p in people if p.dept == dept):
            card = QFrame()
            card.setObjectName("claim")
            card.setFixedWidth(420)
            inner = QVBoxLayout(card)
            inner.setContentsMargins(0, 0, 0, 0)
            role = ROLE_NAMES[person.role]
            note = f"아이디 {person.username}"
            inner.addWidget(list_row(Avatar(person.display_name), person.display_name, role, note))
            flow.add(card)
    box.addWidget(flow, 1)
    return page


def settings_page(me: MeResponse) -> QWidget:
    page = QWidget()
    page.setObjectName("ground")
    page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    box = QVBoxLayout(page)
    box.setContentsMargins(0, 0, 0, 0)
    top, _, _ = header("설정", "내 정보", None)
    box.addWidget(top)
    card = QFrame()
    card.setObjectName("claim")
    card.setFixedWidth(420)
    inner = QVBoxLayout(card)
    inner.setContentsMargins(18, 16, 18, 16)
    rows = [("이름", me.display_name), ("아이디", me.username)]
    rows += [("부서", me.dept), ("역할", ROLE_NAMES[me.role])]
    inner.addWidget(rows_view([CardRow(label=k, value=v) for k, v in rows]))
    inner.addWidget(label("창을 닫으면 로그아웃됩니다. 로그인 정보는 저장하지 않습니다.", "faint"))
    flow = QVBoxLayout()
    flow.setContentsMargins(20, 18, 20, 18)
    flow.addWidget(card)
    flow.addStretch()
    box.addLayout(flow, 1)
    return page


class MainWindow(QWidget):
    def __init__(self, chat: ChatWindow, assistant: AssistantTab, me: MeResponse) -> None:
        super().__init__()
        self.chat, self.assistant = chat, assistant
        self._approver = me.role in ("team_lead", "finance")
        self.setObjectName("window")
        self.setWindowTitle(chat.windowTitle())
        self.resize(1120, 760)
        self.setMinimumSize(1000, 600)
        self.stack = QStackedWidget()
        self._directory = QWidget()
        for page in (chat, assistant, self._directory, settings_page(me)):
            self.stack.addWidget(page)

        nav = QFrame()
        nav.setObjectName("nav")
        nav.setFixedWidth(104)
        side = QVBoxLayout(nav)
        side.setContentsMargins(8, 14, 8, 14)
        side.setSpacing(8)
        self.menu = QButtonGroup(self)
        for n, (icon, text) in enumerate(MENU):
            made = QToolButton()
            made.setObjectName("navitem")
            made.setText(text)
            made.setIcon(theme.nav_icon(icon))
            made.setIconSize(QSize(26, 26))
            made.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            made.setCheckable(True)
            made.setFixedSize(88, 62)
            if text == "설정":
                side.addStretch()
            side.addWidget(made)
            self.menu.addButton(made, n)
        self.menu.idClicked.connect(self.go)
        self._badges: dict[int, QLabel] = {}
        self._news = 0

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(nav)
        layout.addWidget(self.stack, 1)
        self.toast = Toast(self, self)
        chat.unread_changed.connect(lambda n: self._badge(0, n))
        chat.people_loaded.connect(self._show_directory)
        assistant.notified.connect(self._notice)
        self.go(0)

    def go(self, index: int) -> None:
        self.menu.button(index).setChecked(True)
        self.stack.setCurrentIndex(index)
        if index == 1:
            self._news = 0
            self._badge(1, 0)

    def open_notice(self) -> None:
        self.toast.hide()
        self.go(1)
        self.assistant.show_page("inbox" if self._approver else "mine")

    def handle_event(self, event: AnyServerEvent) -> None:
        """실시간 이벤트 하나를 두 화면에 모두 전한다. 각 화면이 필요한 것만 골라 쓴다."""
        self.chat.handle_event(event)
        self.assistant.handle_event(event)

    def _notice(self, text: str) -> None:
        if self.stack.currentIndex() != 1:
            self._news += 1
            self._badge(1, self._news)
        self.toast.say(text, "결재함 열기" if self._approver else "내 청구 보기")
        self._place_toast()

    def _badge(self, index: int, count: int) -> None:
        if (old := self._badges.pop(index, None)) is not None:
            old.hide()
            old.deleteLater()
        if count:
            made = count_badge(count)
            made.setParent(self.menu.button(index))
            made.move(56, 4)
            made.show()
            self._badges[index] = made

    def _show_directory(self, people: list[UserSummary]) -> None:
        page = people_page(people)
        at = self.stack.indexOf(self._directory)
        self.stack.removeWidget(self._directory)
        self.stack.insertWidget(at, page)
        self._directory = page
        self.stack.setCurrentIndex(self.menu.checkedId())

    def _place_toast(self) -> None:
        self.toast.move(
            self.width() - self.toast.width() - 24, self.height() - self.toast.height() - 88
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_toast()
