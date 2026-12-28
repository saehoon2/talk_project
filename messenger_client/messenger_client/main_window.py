"""로그인 뒤 큰 창: 왼쪽 메뉴(메시지 · 업무도우미 · 조직도 · 설정)와 오른쪽 화면, 알림 창."""

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent, QResizeEvent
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
from shared.claims import APPROVER_ROLES

from messenger_client import theme
from messenger_client.assistant_tab import AssistantTab
from messenger_client.chat_window import ChatWindow
from messenger_client.home_window import ROLE_NAMES
from messenger_client.people_search import MAX_ROWS, PeopleFilter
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


class PersonCard(QFrame):
    """조직도의 한 사람. 누르면 대화를 연다."""

    def __init__(self, person: UserSummary, on_pick: Callable[[str], None] | None) -> None:
        super().__init__()
        self.username = person.username
        self._on_pick = on_pick
        self.setObjectName("person" if on_pick else "claim")
        self.setFixedWidth(420)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        note = f"아이디 {person.username}" + (" · 눌러서 대화하기" if on_pick else " · 나")
        role = ROLE_NAMES[person.role]
        box.addWidget(list_row(Avatar(person.display_name), person.display_name, role, note))
        if on_pick:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.setAccessibleName(f"{person.display_name}, {person.dept}, 대화하기")

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pick()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._pick()
        else:
            super().keyPressEvent(event)

    def _pick(self) -> None:
        if self._on_pick:
            self._on_pick(self.username)


class Directory(QWidget):
    """조직도: 부서별 사람 목록과 찾기."""

    picked = Signal(str)  # 대화할 사람

    def __init__(self, me: MeResponse) -> None:
        super().__init__()
        self._me = me.username
        self._people: list[UserSummary] = []
        self.setObjectName("ground")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        top, _, self.about = header("조직도", "우리회사", None)
        self.filter = PeopleFilter()
        self.filter.setFixedWidth(444)
        self.filter.changed.connect(self._render)
        self.found = label("", "faint")
        self.found.setContentsMargins(22, 0, 22, 4)
        self.flow = Stream()
        self.cards: list[PersonCard] = []
        box.addWidget(top)
        box.addWidget(self.filter)
        box.addWidget(self.found)
        box.addWidget(self.flow, 1)

    def set_people(self, people: list[UserSummary]) -> None:
        self._people = sorted(people, key=lambda p: (p.dept, p.role != "team_lead", p.display_name))
        self.about.setText(f"우리회사 · {len(people):,}명")
        self.filter.set_people(people)
        self._render()

    def _render(self) -> None:
        self.flow.reset(follow=False)
        self.cards = []
        chosen = self.filter.pick(self._people)
        dept = None
        for person in chosen[:MAX_ROWS]:
            if person.dept != dept:
                dept = person.dept
                self.flow.add(label(dept, "title"))
            card = PersonCard(person, None if person.username == self._me else self.picked.emit)
            self.cards.append(card)
            self.flow.add(card)
        text = f"{len(chosen):,}명" if chosen else "찾는 사람이 없어요"
        if len(chosen) > MAX_ROWS:
            text += f" 중 {MAX_ROWS}명만 보여요. 검색하거나 부서를 골라 좁혀 보세요"
        self.found.setText(text)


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
        self._approver = me.role in APPROVER_ROLES
        self.setObjectName("window")
        self.setWindowTitle(chat.windowTitle())
        self.resize(1120, 760)
        self.setMinimumSize(1000, 600)
        self.stack = QStackedWidget()
        self.directory = Directory(me)
        for page in (chat, assistant, self.directory, settings_page(me)):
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
        chat.people_loaded.connect(self.directory.set_people)
        self.directory.picked.connect(self._talk_to)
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

    def _talk_to(self, username: str) -> None:
        self.go(0)
        self.chat.open_peer(username)
        self.chat.input.setFocus()

    def _place_toast(self) -> None:
        self.toast.move(
            self.width() - self.toast.width() - 24, self.height() - self.toast.height() - 88
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_toast()
