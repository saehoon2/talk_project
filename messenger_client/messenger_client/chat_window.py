"""채팅 화면: 왼쪽은 사람 목록(접속 표시·안 읽은 수), 오른쪽은 고른 사람과의 대화."""

from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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

PEER = Qt.ItemDataRole.UserRole  # 목록 한 줄에 숨겨 두는 상대 아이디


class ChatApi(Protocol):
    def conversations(self) -> list[ConversationOut]: ...

    def messages(self, conversation_id: int, before: int | None = None) -> list[MessageOut]: ...


class Sender(Protocol):
    def send_message(self, to: str, body: str) -> str: ...

    def mark_read(self, conversation_id: int, up_to: int) -> None: ...


class ChatWindow(QWidget):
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
        self.resize(720, 460)
        self.people = QListWidget()
        self.title = QLabel("왼쪽에서 대화할 사람을 고르세요")
        self.more_button = QPushButton("이전 대화 더 보기")
        self.messages = QListWidget()
        self.input = QLineEdit(placeholderText="메시지를 입력하고 Enter")
        self.send_button = QPushButton("보내기")
        self.status = QLabel("연결하는 중…")

        right = QVBoxLayout()
        right.addWidget(self.title)
        right.addWidget(self.more_button)
        right.addWidget(self.messages)
        row = QHBoxLayout()
        row.addWidget(self.input)
        row.addWidget(self.send_button)
        right.addLayout(row)
        body = QHBoxLayout()
        body.addWidget(self.people, 2)  # 숫자는 너비 비율 (왼쪽 2 : 오른쪽 5)
        body.addLayout(right, 5)
        layout = QVBoxLayout(self)
        layout.addLayout(body)
        layout.addWidget(self.status)

        self.people.itemClicked.connect(self._open_conversation)
        self.more_button.clicked.connect(self._load_older)
        self.send_button.clicked.connect(self._send)
        self.input.returnPressed.connect(self._send)
        run_in_background(load_people, self._on_people, self.status.setText)

    # ── 서버에서 받아 오기 ─────────────────────────
    def _on_people(self, people: list[UserSummary]) -> None:
        self._people = [p for p in people if p.username != self._me]
        self.refresh_conversations()

    def refresh_conversations(self) -> None:
        run_in_background(self._api.conversations, self._on_conversations, self.status.setText)

    def _on_conversations(self, conversations: list[ConversationOut]) -> None:
        self._conversations = {c.peer: c for c in conversations}
        self._render_people()
        if self._peer is not None:  # 열어 둔 대화가 있으면 (재접속 뒤) 내용도 다시 받는다
            self._load_latest()

    def _open_conversation(self, item: QListWidgetItem) -> None:
        self._peer = item.data(PEER)
        self.title.setText(f"<b>{self._name(self._peer)}</b>님과의 대화")
        self._shown = []
        self._render_messages()
        self._load_latest()

    def _load_latest(self) -> None:
        conversation = self._conversations.get(self._peer or "")
        if conversation is not None:
            run_in_background(
                lambda: self._api.messages(conversation.id), self._on_latest, self.status.setText
            )

    def _on_latest(self, found: list[MessageOut]) -> None:
        self._shown = found
        self._render_messages()
        self._mark_read()

    def _load_older(self) -> None:
        conversation = self._conversations.get(self._peer or "")
        if conversation is None or not self._shown:
            return
        before = self._shown[0].id  # 지금 보이는 것 중 가장 오래된 메시지보다 앞쪽을 달라
        run_in_background(
            lambda: self._api.messages(conversation.id, before), self._on_older, self.status.setText
        )

    def _on_older(self, found: list[MessageOut]) -> None:
        if not found:
            self.status.setText("더 이전 대화가 없습니다")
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
                self.refresh_conversations()  # 끊긴 동안 온 메시지를 따라잡는다
            case PresenceEvent():
                if event.online:
                    self._online.add(event.username)
                else:
                    self._online.discard(event.username)
                self._render_people()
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
        for person in self._people:
            dot = "●" if person.username in self._online else "○"
            text = f"{dot} {person.display_name} ({ROLE_NAMES[person.role]} · {person.dept})"
            conversation = self._conversations.get(person.username)
            if conversation is not None and conversation.unread:
                text += f"  [{conversation.unread}]"
            item = QListWidgetItem(text)
            item.setData(PEER, person.username)
            self.people.addItem(item)
            if person.username == self._peer:
                item.setSelected(True)

    def _render_messages(self) -> None:
        self.messages.clear()
        conversation = self._conversations.get(self._peer or "")
        peer_read = self._peer_read_up_to.get(conversation.id, 0) if conversation else 0
        for message in self._shown:
            who = "나" if message.sender == self._me else self._name(message.sender)
            time = message.sent_at.astimezone().strftime("%H:%M")
            text = f"[{time}] {who}: {message.body}"
            if message.sender == self._me and message.id <= peer_read:
                text += "  · 읽음"
            self.messages.addItem(text)
        self.messages.scrollToBottom()
