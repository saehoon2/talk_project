"""업무도우미 탭: 말을 걸면 답을 보여 주고, 확인이 필요한 작업은 버튼으로 실행·거절한다."""

from typing import Protocol

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shared.agent_api import ActionResult, ChatReply, PendingOut
from shared.chat import AnyServerEvent, MessageEvent
from shared.notify import ASSISTANT

from messenger_client.background import run_in_background

DECISION_NAMES = {
    "executed": "실행했어요",
    "drafted": "초안을 만들었어요",
    "denied": "거절됐어요",
    "failed": "실행하지 못했어요",
    "need_human": "담당자 결정이 필요해요",
}


class AgentApi(Protocol):
    def chat(self, text: str) -> ChatReply: ...

    def confirm(self, action_id: str) -> ActionResult: ...

    def reject(self, action_id: str) -> None: ...


class AssistantTab(QWidget):
    def __init__(self, api: AgentApi) -> None:
        super().__init__()
        self._api = api
        self._pending: PendingOut | None = None  # 지금 확인을 기다리는 작업

        self.transcript = QListWidget()
        self.transcript.setWordWrap(True)  # 긴 답은 창 너비에서 줄을 바꿔 끝까지 보이게
        self.input = QLineEdit(placeholderText="업무도우미에게 말 걸기 (예: 오늘 며칠이야?)")
        self.send_button = QPushButton("보내기")
        self.pending_label = QLabel("")
        self.confirm_button = QPushButton("확인하고 실행")
        self.reject_button = QPushButton("거절")
        self.status = QLabel("")

        row = QHBoxLayout()
        row.addWidget(self.input)
        row.addWidget(self.send_button)
        buttons = QHBoxLayout()
        buttons.addWidget(self.pending_label, 1)
        buttons.addWidget(self.confirm_button)
        buttons.addWidget(self.reject_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.transcript)
        layout.addLayout(buttons)
        layout.addLayout(row)
        layout.addWidget(self.status)

        self.send_button.clicked.connect(self._send)
        self.input.returnPressed.connect(self._send)
        self.confirm_button.clicked.connect(self._confirm)
        self.reject_button.clicked.connect(self._reject)
        self._show_pending(None)

    def _send(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        self.transcript.addItem(f"나: {text}")
        self.input.clear()
        self.send_button.setEnabled(False)
        run_in_background(lambda: self._api.chat(text), self._on_reply, self._on_error)

    def _on_reply(self, reply: ChatReply) -> None:
        self.send_button.setEnabled(True)
        self.transcript.addItem(f"업무도우미: {reply.reply}")
        self._show_pending(reply.pending)

    def _confirm(self) -> None:
        if self._pending is None:
            return
        action_id = self._pending.action_id
        self._show_pending(None)  # 두 번 누르지 못하게 버튼부터 숨긴다
        run_in_background(lambda: self._api.confirm(action_id), self._on_result, self._on_error)

    def _on_result(self, result: ActionResult) -> None:
        text = DECISION_NAMES.get(result.decision, result.decision)
        reason = f" ({result.reason})" if result.reason else ""
        self.transcript.addItem(f"업무도우미: {text}{reason}")

    def _reject(self) -> None:
        if self._pending is None:
            return
        action_id = self._pending.action_id
        self._show_pending(None)
        self.transcript.addItem("업무도우미: 요청을 취소했어요")
        run_in_background(lambda: self._api.reject(action_id), lambda _r: None, self._on_error)

    def _on_error(self, message: str) -> None:
        self.send_button.setEnabled(True)
        self.status.setText(message)

    def _show_pending(self, pending: PendingOut | None) -> None:
        self._pending = pending
        waiting = pending is not None
        self.confirm_button.setVisible(waiting)
        self.reject_button.setVisible(waiting)
        self.pending_label.setText(f"확인 대기: {pending.tool} {pending.args}" if pending else "")

    def handle_event(self, event: AnyServerEvent) -> None:
        """메시지 서버로 온 업무도우미 알림(보낸 사람 assistant)을 이 탭에 보여 준다."""
        if isinstance(event, MessageEvent) and event.message.sender == ASSISTANT:
            self.transcript.addItem(f"[알림] {event.message.body}")
