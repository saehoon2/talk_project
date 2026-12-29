"""업무도우미 화면: 경비 청구 · 규정 질문 대화, 내 청구 현황, 결재함."""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from shared.agent_api import ActionResult, ChatReply, ClaimOut, PendingOut, PolicyOut
from shared.auth_api import MeResponse
from shared.chat import AnyServerEvent, MessageEvent
from shared.claims import APPROVER_ROLES
from shared.notify import ASSISTANT

from messenger_client import theme
from messenger_client.background import run_in_background
from messenger_client.claims_view import ClaimsView
from messenger_client.file_picker import KINDS, pick_receipt
from messenger_client.receipt_view import ReceiptDialog
from messenger_client.widgets import (
    CARD_WIDTH,
    ROW_SIZE,
    Avatar,
    Bubble,
    CardView,
    Stream,
    button,
    chips,
    clear,
    header,
    label,
    list_row,
    rows_view,
)

MAX_BYTES = 5 * 1024 * 1024
KEY = Qt.ItemDataRole.UserRole
PAGES = {  # 열쇠: (아이콘, 제목, 목록 설명, 머리말 설명)
    "inbox": ("check", "결재함", "결재할 청구 보기", "검토 의견과 근거를 보고 결재하세요"),
    "expense": ("receipt", "경비 청구", "영수증 올리고 청구하기", "사내 규정 기반 AI"),
    "policy": ("book", "규정 질문", "경비·출장 규정 찾기", "규정 문서에서 근거를 찾아 답해요"),
    "mine": ("list", "내 청구 현황", "진행 상태 보기", "올린 청구의 결재 상태"),
}
HELLO = {
    "expense": "아래 “영수증 올리기”를 누르거나 파일을 이 화면에 끌어다 놓고,\n"
    "어떤 지출인지 말해 주세요. "
    "영수증을 읽어 규정과 맞춰 보고, 확인을 받은 뒤 결재를 올려요.",
    "policy": "궁금한 규정을 물어보세요. 근거 조항과 함께 답해요.\n"
    "문서 전체는 아래에서 열 수 있어요.",
}
HINTS = {
    "expense": "예: 어제 거래처 4명이랑 점심 먹었어. 18만 원 청구해 줘",
    "policy": "예: 출장 숙박비 한도가 얼마야?",
}


class AgentApi(Protocol):
    def chat(self, text: str, receipt_id: str | None = None) -> ChatReply: ...

    def confirm(self, action_id: str) -> ActionResult: ...

    def reject(self, action_id: str) -> None: ...

    def upload(self, content: bytes) -> str: ...

    def claims(self, box: str) -> list[ClaimOut]: ...

    def decide(self, claim: ClaimOut, action: str, comment: str = "") -> ActionResult: ...

    def receipt(self, claim_no: str) -> tuple[bytes, str]: ...

    def policies(self) -> list[PolicyOut]: ...

    def policy_pdf(self, title: str) -> bytes: ...


class PendingCard(QFrame):
    """확인 카드: 무엇이 실행되는지 모두 보여 주고, 사람이 누를 때까지 기다린다."""

    def __init__(
        self, text: str, pending: PendingOut, on_press: Callable[[PendingCard, bool], None]
    ) -> None:
        super().__init__()
        self.pending = pending
        self.setObjectName("bubble")
        self.setFixedWidth(CARD_WIDTH)
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 9, 14, 13)
        box.setSpacing(9)
        box.addWidget(label("업무도우미", "faint"))
        words = label(text, wrap=True)
        box.addWidget(words)
        box.addWidget(rows_view(pending.rows))
        line = QHBoxLayout()
        self.confirm_button = button(pending.confirm_label, lambda: on_press(self, True), "primary")
        self.reject_button = button(pending.cancel_label, lambda: on_press(self, False))
        line.addWidget(self.confirm_button)
        line.addWidget(self.reject_button)
        line.addStretch()
        box.addLayout(line)

    def close_buttons(self) -> None:
        self.confirm_button.setEnabled(False)
        self.reject_button.setEnabled(False)


class ChatPane(QWidget):
    """업무도우미와의 대화 한 갈래. 경비 청구에서는 영수증을 붙일 수 있다."""

    changed = Signal()  # 청구가 생기거나 바뀌었을 수 있음

    def __init__(self, api: AgentApi, kind: str, on_open: Callable[[str], None]) -> None:
        super().__init__()
        self._api, self._on_open = api, on_open
        self._receipt: tuple[str, str] | None = None  # (영수증 번호, 파일 이름)
        self._sending: tuple[str, tuple[str, str] | None] = ("", None)  # 답을 기다리는 말
        self.setObjectName("ground")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.stream = Stream()
        self.stream.add(Bubble(HELLO[kind], False, "업무도우미"), keep=False)
        self.docs = QHBoxLayout()
        self.docs.setContentsMargins(20, 0, 20, 8)
        self.attached = QHBoxLayout()
        self.attached.setContentsMargins(18, 8, 18, 0)
        self.input = QLineEdit(placeholderText=HINTS[kind])
        self.attach_button = button("영수증 올리기", self._pick)
        self.attach_button.setIcon(theme.pixmap("clip", theme.INK, 18))
        self.attach_button.setToolTip("JPG, PNG, PDF · 5MB까지")
        self.attach_button.setVisible(kind == "expense")
        self.setAcceptDrops(kind == "expense")
        self.send_button = QPushButton("보내기")
        self.send_button.setObjectName("primary")

        footer = QFrame()
        footer.setObjectName("footer")
        bottom = QVBoxLayout(footer)
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(0)
        bottom.addLayout(self.attached)
        row = QHBoxLayout()
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(10)
        row.addWidget(self.attach_button)
        row.addWidget(self.input)
        row.addWidget(self.send_button)
        bottom.addLayout(row)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.stream, 1)
        layout.addLayout(self.docs)
        layout.addWidget(footer)
        self.input.returnPressed.connect(self._send)
        self.send_button.clicked.connect(self._send)

    # ── 영수증 ────────────────────────────────
    def _pick(self) -> None:
        path = pick_receipt(self)
        if path is not None:
            self.attach(path)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if len(paths) != 1:
            self.say("영수증은 한 번에 한 장씩 올려 주세요")
            return
        event.acceptProposedAction()
        self.attach(paths[0])

    def attach(self, path: Path) -> None:
        if path.suffix.lower() not in KINDS or not path.is_file():
            self.say("JPG, PNG, PDF 파일만 올릴 수 있어요")
            return
        if path.stat().st_size > MAX_BYTES:
            self.say("영수증 파일은 5MB까지 올릴 수 있어요")
            return
        self.attach_button.setEnabled(False)
        self.attach_button.setText("올리는 중…")
        run_in_background(
            lambda: (self._api.upload(path.read_bytes()), path.name), self._attached, self._failed
        )

    def _attached(self, receipt: tuple[str, str]) -> None:
        self._receipt = receipt
        self._ready_to_attach()
        clear(self.attached)
        chip = button(f"{receipt[1]}  ✕", self._detach, "chip")
        chip.setIcon(theme.pixmap("receipt", theme.SUB, 16))
        chip.setToolTip("누르면 첨부를 뺍니다")
        self.attached.addWidget(chip)
        self.attached.addStretch()
        self.input.setFocus()

    def _ready_to_attach(self) -> None:
        self.attach_button.setEnabled(True)
        self.attach_button.setText("영수증 올리기")

    def _detach(self) -> None:
        self._receipt = None
        clear(self.attached)

    # ── 대화 ─────────────────────────────────
    def _send(self) -> None:
        text = self.input.text().strip()
        if not text and self._receipt:
            text = "이 영수증을 확인해 줘"
        if not text or not self.send_button.isEnabled():
            return
        mine = Bubble(text, True)
        receipt = self._receipt[0] if self._receipt else None
        if self._receipt:
            chip = button(self._receipt[1], lambda: None, "chip")
            chip.setIcon(theme.pixmap("receipt", theme.SUB, 16))
            mine.box.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        self.stream.add(mine, side="right")
        self._sending = (text, self._receipt)
        self.input.clear()
        self._detach()
        self.send_button.setEnabled(False)
        self.send_button.setText("확인 중…")
        run_in_background(lambda: self._api.chat(text, receipt), self._on_reply, self._not_sent)

    def _ready(self) -> None:
        self.send_button.setEnabled(True)
        self.send_button.setText("보내기")
        self._ready_to_attach()

    def _on_reply(self, reply: ChatReply) -> None:
        self._ready()
        for card in reply.cards:
            self.stream.add(CardView(card, self._on_open))
        if reply.pending is not None:
            self.stream.add(PendingCard(reply.reply, reply.pending, self._press))
            return
        bubble = Bubble(reply.reply, False, "업무도우미", rich=True)
        if reply.cites:
            bubble.box.addWidget(chips(reply.cites, self._on_open))
        self.stream.add(bubble)

    def _press(self, card: PendingCard, yes: bool) -> None:
        card.close_buttons()  # 두 번 누르지 못하게 버튼부터 막는다
        action_id = card.pending.action_id
        pressed = card.pending.confirm_label if yes else card.pending.cancel_label
        self.stream.add(Bubble(f"[{pressed}]", True), side="right")
        if yes:
            run_in_background(lambda: self._api.confirm(action_id), self._on_result, self._failed)
            return
        run_in_background(
            lambda: self._api.reject(action_id),
            lambda _result: self.say("취소했어요. 아무것도 실행하지 않았어요."),
            self._failed,
        )

    def _on_result(self, result: ActionResult) -> None:
        self.say(result.message or result.reason or "실행했어요.")
        self.changed.emit()

    def _failed(self, message: str) -> None:
        self._ready()
        self.say(message)

    def _not_sent(self, message: str) -> None:
        """보내지 못했으면 쓴 말과 영수증을 되돌려, 다시 올리지 않고 바로 다시 보내게 한다."""
        self._failed(message)
        text, receipt = self._sending
        if not self.input.text():
            self.input.setText(text)
        if receipt is not None and self._receipt is None:
            self._attached(receipt)

    def say(self, text: str) -> None:
        self.stream.add(Bubble(text, False, "업무도우미"))


class AssistantTab(QWidget):
    notified = Signal(str)  # 업무도우미가 보낸 알림

    def __init__(self, api: AgentApi, me: MeResponse) -> None:
        super().__init__()
        self._api = api
        approver = me.role in APPROVER_ROLES
        self.keys = [k for k in PAGES if k != "inbox" or approver]
        self.menu = QListWidget()
        self.menu.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.expense = ChatPane(api, "expense", self.open_policy)
        self.policy = ChatPane(api, "policy", self.open_policy)
        self.mine = ClaimsView(api, "mine", self.open_policy)
        self.inbox = ClaimsView(api, "inbox", self.open_policy)
        for view in (self.mine, self.inbox):
            view.receipt_asked.connect(self.open_receipt)
        self.pages: dict[str, QWidget] = {
            "inbox": self.inbox,
            "expense": self.expense,
            "policy": self.policy,
            "mine": self.mine,
        }
        self._counts: dict[str, str] = {}
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setFixedWidth(320)
        left = QVBoxLayout(panel)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        head, _, _ = header("업무도우미", "사내 규정 기반 AI", None)
        left.addWidget(head)
        left.addWidget(self.menu, 1)
        note = label(
            "업무도우미의 답변은 사내 규정 문서를 근거로 하며, 제출·결재는 확인 후에만 실행됩니다.",
            "sub",
            wrap=True,
        )
        note.setContentsMargins(16, 10, 16, 16)
        left.addWidget(note)
        right = QVBoxLayout()
        right.setSpacing(0)
        for key in self.keys:
            icon, title, _, about = PAGES[key]
            page = QWidget()
            box = QVBoxLayout(page)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            top, _, _ = header(f"업무도우미 · {title}", about, Avatar("", icon=icon))
            box.addWidget(top)
            box.addWidget(self.pages[key], 1)
            self.stack.addWidget(page)
        right.addWidget(self.stack)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(panel)
        layout.addLayout(right, 1)

        self._draw_menu()
        self.menu.currentRowChanged.connect(self._turn)
        self.menu.setCurrentRow(0)
        self.mine.loaded.connect(lambda n: self._count("mine", f"모두 {n}건"))
        self.inbox.loaded.connect(lambda n: self._count("inbox", f"대기 {n}건"))
        for pane in (self.expense, self.policy):
            pane.changed.connect(self.refresh)
        run_in_background(api.policies, self._on_policies, lambda _reason: None)
        self.refresh()

    def _draw_menu(self) -> None:
        for key in self.keys:
            icon, title, about, _ = PAGES[key]
            item = QListWidgetItem()
            item.setSizeHint(ROW_SIZE)
            item.setData(KEY, key)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, title)
            self.menu.addItem(item)
            self.menu.setItemWidget(item, list_row(Avatar("", icon=icon), title, "", about))

    def _count(self, key: str, text: str) -> None:
        if key not in self.keys:
            return
        self._counts[key] = text
        icon, title, _, _ = PAGES[key]
        item = self.menu.item(self.keys.index(key))
        self.menu.setItemWidget(item, list_row(Avatar("", icon=icon), title, "", text))

    def _turn(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        if self.keys[row] in ("mine", "inbox"):
            self.refresh()

    def show_page(self, key: str) -> None:
        if key in self.keys:
            self.menu.setCurrentRow(self.keys.index(key))
            self.refresh()

    def refresh(self) -> None:
        self.mine.refresh()
        if "inbox" in self.keys:
            self.inbox.refresh()

    # ── 규정 문서 ──────────────────────────────
    def _on_policies(self, found: list[PolicyOut]) -> None:
        self.policy.docs.addWidget(chips([p.title for p in found], self.open_policy))

    def open_policy(self, cite: str) -> None:
        """'출장규정 제7조 2항' → 출장규정 PDF를 받아 이 컴퓨터의 문서 보기로 연다."""
        title = cite.split(" ", 1)[0]
        run_in_background(
            lambda: (title, self._api.policy_pdf(title)), self._open_file, self.notified.emit
        )

    def open_receipt(self, claim_no: str) -> None:
        run_in_background(
            lambda: (claim_no, *self._api.receipt(claim_no)),
            self._show_receipt,
            self.notified.emit,
        )

    def _show_receipt(self, got: tuple[str, bytes, str]) -> None:
        claim_no, content, kind = got
        if kind == "application/pdf":
            self._open_file((f"영수증_{claim_no}", content))
            return
        picture = QPixmap()
        if not picture.loadFromData(content):
            self.notified.emit("영수증 그림을 열 수 없어요")
            return
        self.receipt_dialog = ReceiptDialog(self, claim_no, picture)
        self.receipt_dialog.show()

    def _open_file(self, got: tuple[str, bytes]) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.TempLocation)
        path = Path(folder) / f"{got[0]}.pdf"
        path.write_bytes(got[1])
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.notified.emit(f"문서를 열 프로그램이 없어 저장만 했어요: {path}")

    def handle_event(self, event: AnyServerEvent) -> None:
        """메시지 서버로 온 업무도우미 알림(보낸 사람 assistant). 목록도 새로 받는다."""
        if isinstance(event, MessageEvent) and event.message.sender == ASSISTANT:
            self.notified.emit(event.message.body)
            self.refresh()
