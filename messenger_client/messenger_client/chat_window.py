"""채팅 화면: 왼쪽은 사람 목록(접속 표시·안 읽은 수), 오른쪽은 고른 사람과의 대화."""

from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shared.auth_api import MeResponse, UserSummary
from shared.chat import (
    AnyServerEvent,
    ConversationOut,
    ErrorEvent,
    MessageEvent,
    MessageOut,
    PresenceEvent,
    ReadReceiptEvent,
    ReadyEvent,
)

from messenger_client.background import run_in_background
from messenger_client.chat_connection import OfflineError
from messenger_client.home_window import ROLE_NAMES
from messenger_client.people_search import MAX_ROWS, PeopleFilter
from messenger_client.widgets import (
    ROW_SIZE,
    Avatar,
    Bubble,
    Stream,
    clear,
    header,
    label,
    list_row,
)

PAGE = 30  # 메시지 서버가 한 번에 주는 개수. 이보다 적으면 더 이전 대화가 없다
PEER = Qt.ItemDataRole.UserRole  # 목록 한 줄에 숨겨 두는 상대 아이디


class ChatApi(Protocol):
    def conversations(self) -> list[ConversationOut]: ...

    def messages(self, conversation_id: int, before: int | None = None) -> list[MessageOut]: ...


class Sender(Protocol):
    def send_message(self, to: str, body: str) -> str: ...

    def mark_read(self, conversation_id: int, up_to: int) -> None: ...


class ChatWindow(QWidget):
    unread_changed = Signal(int)  # 안 읽은 메시지 전체 수
    people_loaded = Signal(object)  # 사내 사람 목록 (나 포함)

    def __init__(
        self,
        me: MeResponse,
        api: ChatApi,
        sender: Sender,
        load_people: Callable[[], list[UserSummary]],
    ) -> None:
        super().__init__()
        self._me = me.username
        self._api = api
        self._sender = sender
        self._people: list[UserSummary] = []
        self._conversations: dict[str, ConversationOut] = {}  # 상대 아이디 → 대화
        self._online: set[str] = set()
        self._peer: str | None = None  # 지금 열어 둔 대화의 상대
        self._shown: list[MessageOut] = []  # 지금 화면에 보이는 메시지들
        self._peer_read_up_to: dict[int, int] = {}  # 대화 번호 → 상대가 읽은 위치

        self.setWindowTitle(f"하네스톡 — {me.display_name} ({ROLE_NAMES[me.role]} · {me.dept})")
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(300)
        self._redraw.timeout.connect(self._render_people)
        self.filter = PeopleFilter()
        self.found = label("", "faint")
        self.found.setContentsMargins(16, 0, 16, 6)
        self.found.hide()
        self.people = QListWidget()
        self.people.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.face = QHBoxLayout()
        self.messages = Stream()
        self.more_button = QPushButton("이전 대화 더 보기")
        self.more_button.setObjectName("chip")
        self.more_button.hide()
        self.input = QLineEdit(placeholderText="메시지를 입력하세요")
        self.send_button = QPushButton("보내기")
        self.send_button.setObjectName("primary")
        self.status = QLabel("연결하는 중…")
        self.status.setObjectName("faint")

        panel = QFrame()
        panel.setObjectName("panel")
        panel.setFixedWidth(320)
        left = QVBoxLayout(panel)
        left.setContentsMargins(0, 0, 0, 8)
        left.setSpacing(0)
        head, _, _ = header("대화", "사람 간 메시지", None)
        left.addWidget(head)
        left.addWidget(self.filter)
        left.addWidget(self.found)
        left.addWidget(self.people, 1)
        self.status.setContentsMargins(16, 4, 16, 4)
        left.addWidget(self.status)

        self.top, self.title, self.presence = header("대화할 사람을 고르세요", "", None)
        top_line = self.top.layout()
        assert isinstance(top_line, QHBoxLayout)
        top_line.insertLayout(0, self.face)
        ground = QWidget()
        ground.setObjectName("ground")
        ground.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        flow = QVBoxLayout(ground)
        flow.setContentsMargins(0, 0, 0, 0)
        flow.setSpacing(0)
        flow.addWidget(self.more_button, 0, Qt.AlignmentFlag.AlignHCenter)
        flow.addWidget(self.messages)
        footer = QFrame()
        footer.setObjectName("footer")
        row = QHBoxLayout(footer)
        row.setContentsMargins(18, 12, 18, 12)
        row.addWidget(self.input)
        row.addWidget(self.send_button)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self.top)
        right.addWidget(ground, 1)
        right.addWidget(footer)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(panel)
        layout.addLayout(right, 1)

        self.people.itemClicked.connect(self._open_conversation)
        self.filter.changed.connect(self._render_people)
        self.filter.entered.connect(self._open_first)
        self.more_button.clicked.connect(self._load_older)
        self.send_button.clicked.connect(self._send)
        self.input.returnPressed.connect(self._send)
        self._load_people = load_people
        self._ask_people()

    # ── 서버에서 받아 오기 ─────────────────────────
    def _ask_people(self) -> None:
        run_in_background(self._load_people, self._on_people, self.status.setText)

    def _on_people(self, people: list[UserSummary]) -> None:
        self._people = [p for p in people if p.username != self._me]
        self.filter.set_people(self._people)
        self.people_loaded.emit(people)
        self.refresh_conversations()

    def refresh_conversations(self) -> None:
        run_in_background(self._api.conversations, self._on_conversations, self.status.setText)

    def _on_conversations(self, conversations: list[ConversationOut]) -> None:
        self._conversations = {c.peer: c for c in conversations}
        self._render_people()
        if self._peer is not None:  # 열어 둔 대화가 있으면 (재접속 뒤) 내용도 다시 받는다
            self._load_latest()

    def _open_conversation(self, item: QListWidgetItem) -> None:
        self.open_peer(item.data(PEER))

    def _open_first(self) -> None:
        if self.filter.active and self.people.count():
            self._open_conversation(self.people.item(0))

    def open_peer(self, username: str) -> None:
        """이 사람과의 대화를 연다. 조직도에서 사람을 눌렀을 때도 쓴다."""
        self._peer = username
        self._render_header()
        self._shown = []
        self._render_messages()
        self._load_latest()

    def _load_latest(self) -> None:
        conversation = self._conversations.get(self._peer or "")
        if conversation is not None:
            run_in_background(
                lambda: (conversation.peer, self._api.messages(conversation.id)),
                self._on_latest,
                self.status.setText,
            )

    def _on_latest(self, got: tuple[str, list[MessageOut]]) -> None:
        peer, found = got
        if peer != self._peer:  # 기다리는 사이 다른 사람의 대화를 열었다
            return
        self._shown = found
        self._render_messages()
        self._mark_read()

    def _load_older(self) -> None:
        conversation = self._conversations.get(self._peer or "")
        if conversation is None or not self._shown:
            return
        before = self._shown[0].id  # 지금 보이는 것 중 가장 오래된 메시지보다 앞쪽을 달라
        run_in_background(
            lambda: (conversation.peer, self._api.messages(conversation.id, before)),
            self._on_older,
            self.status.setText,
        )

    def _on_older(self, got: tuple[str, list[MessageOut]]) -> None:
        peer, found = got
        if peer != self._peer:
            return
        if not found:
            self.status.setText("더 이전 대화가 없습니다")
            self.more_button.hide()
            return
        self._shown = found + self._shown
        self._render_messages()

    # ── 보내기·읽음 ─────────────────────────────
    def _send(self) -> None:
        text = self.input.text().strip()
        if not text or self._peer is None:
            return
        try:
            self._sender.send_message(self._peer, text)
        except OfflineError as exc:
            self.status.setText(str(exc))  # 입력한 글자는 지우지 않는다 → 연결되면 다시 보내기
            return
        self.input.clear()

    def _mark_read(self) -> None:
        conversation = self._conversations.get(self._peer or "")
        if conversation is None or not self._shown or conversation.unread == 0:
            return
        try:
            self._sender.mark_read(conversation.id, self._shown[-1].id)
        except OfflineError:
            return  # 다음에 연결되면 다시 읽음 처리된다
        conversation.unread = 0
        self._render_people()

    # ── 실시간 이벤트 ───────────────────────────
    def handle_event(self, event: AnyServerEvent) -> None:
        match event:
            case ReadyEvent():
                self._online = set(event.online)
                if not self._people:  # 앱을 켤 때 인증 서버가 꺼져 있었다
                    self._ask_people()
                self.refresh_conversations()  # 끊긴 동안 온 메시지를 따라잡는다
            case PresenceEvent():
                if event.online:
                    self._online.add(event.username)
                else:
                    self._online.discard(event.username)
                self._redraw.start()  # 여러 명이 한꺼번에 접속해도 한 번만 그린다
            case MessageEvent():
                self._on_message(event.message)
            case ReadReceiptEvent():
                self._peer_read_up_to[event.conversation_id] = event.up_to
                self._render_messages()
            case ErrorEvent():
                self.status.setText(event.detail)

    def _on_message(self, message: MessageOut) -> None:
        conversation = next(
            (c for c in self._conversations.values() if c.id == message.conversation_id), None
        )
        if conversation is None:  # 처음 생긴 대화: 목록을 다시 받아 번호를 알아낸다
            self.refresh_conversations()
            return
        conversation.last_message = message
        if conversation.peer == self._peer:
            if all(m.id != message.id for m in self._shown):  # 같은 메시지를 두 번 붙이지 않는다
                self._shown.append(message)
            self._render_messages()
            if message.sender != self._me:
                conversation.unread += 1
                self._mark_read()
        elif message.sender != self._me:
            conversation.unread += 1
        self._render_people()

    # ── 그리기 ────────────────────────────────
    def _name(self, username: str) -> str:
        return next((p.display_name for p in self._people if p.username == username), username)

    def _render_people(self) -> None:
        self.people.clear()
        total = sum(c.unread for c in self._conversations.values() if self._known(c.peer))
        chosen = sorted(self.filter.pick(self._people), key=self._order)
        for person in chosen[:MAX_ROWS]:
            conversation = self._conversations.get(person.username)
            unread = conversation.unread if conversation else 0
            last = conversation.last_message if conversation else None
            online = person.username in self._online
            title = " 팀장" if person.role == "team_lead" else ""
            name = person.display_name + title
            words = last.body.replace("\n", " ") if last else ROLE_NAMES[person.role]
            row = list_row(Avatar(person.display_name, online), name, person.dept, words, unread)
            item = QListWidgetItem()
            item.setSizeHint(ROW_SIZE)
            item.setData(PEER, person.username)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, _spoken(person, online, unread))
            self.people.addItem(item)
            self.people.setItemWidget(item, row)
            if person.username == self._peer:
                item.setSelected(True)
        self.unread_changed.emit(total)
        self._render_found(len(chosen))
        self._render_header()

    def _known(self, username: str) -> bool:
        return any(p.username == username for p in self._people)

    def _order(self, person: UserSummary) -> tuple[float, str]:
        """최근에 대화한 사람이 위, 대화한 적 없는 사람은 이름 순서."""
        conversation = self._conversations.get(person.username)
        last = conversation.last_message if conversation else None
        return (-last.sent_at.timestamp() if last else 0.0, person.display_name)

    def _render_found(self, count: int) -> None:
        text = ""
        if not count and self._people:
            text = "찾는 사람이 없어요"
        elif count > MAX_ROWS:
            text = f"{count:,}명 중 {MAX_ROWS}명만 보여요. 검색해서 좁혀 보세요"
        elif self.filter.active:
            text = f"{count}명 찾음"
        self.found.setText(text)
        self.found.setVisible(bool(text))

    def _render_header(self) -> None:
        person = next((p for p in self._people if p.username == self._peer), None)
        if person is None:
            return
        online = person.username in self._online
        clear(self.face)
        self.face.addWidget(Avatar(person.display_name, online))
        self.title.setText(person.display_name)
        self.presence.setText(f"{person.dept} · {'접속 중' if online else '접속 안 함'}")

    def _render_messages(self) -> None:
        self.messages.reset()
        conversation = self._conversations.get(self._peer or "")
        peer_read = self._peer_read_up_to.get(conversation.id, 0) if conversation else 0
        self.more_button.setVisible(len(self._shown) >= PAGE)
        day = None
        for message in self._shown:
            at = message.sent_at.astimezone()
            if at.date() != day:
                day = at.date()
                text = f"{day.year}년 {day.month}월 {day.day}일 ({'월화수목금토일'[day.weekday()]})"
                self.messages.add(label(text, "faint"), side="center", keep=False)
            mine = message.sender == self._me
            time = f"{'오전' if at.hour < 12 else '오후'} {(at.hour - 1) % 12 + 1}:{at.minute:02d}"
            bubble = Bubble(
                message.body, mine, "" if mine else f"{self._name(message.sender)} · {time}"
            )
            self.messages.add(bubble, side="right" if mine else "left")
            if mine:
                read = "읽음 · " if message.id <= peer_read else ""
                bubble.note = f"{read}{time}"
                self.messages.add(label(bubble.note, "faint"), side="right", keep=False)


def _spoken(person: UserSummary, online: bool, unread: int) -> str:
    """화면 낭독기가 읽을 글. 접속 점과 빨간 숫자는 눈으로만 보이기 때문이다."""
    text = f"{person.display_name}, {ROLE_NAMES[person.role]}, {person.dept}, "
    text += "접속 중" if online else "접속 안 함"
    return f"{text}, 안 읽은 메시지 {unread}개" if unread else text
