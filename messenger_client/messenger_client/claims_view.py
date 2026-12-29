"""청구를 보여 주는 화면: 내 청구 현황과 결재함(검토 의견 + 승인·반려·보완 요청 버튼)."""

from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget
from shared.agent_api import ActionResult, CardRow, ClaimOut

from messenger_client import theme
from messenger_client.background import run_in_background
from messenger_client.widgets import (
    STATUS_TONES,
    Stream,
    badge,
    button,
    chips,
    label,
    rows_view,
)

ADVICE_TONES = {"승인": "ok", "확인 필요": "warn", "반려": "bad"}
ASK = {
    "reject": ("반려하기", "반려 사유를 적어 주세요"),
    "fix": ("보완 요청 보내기", "무엇을 보완해야 하는지 적어 주세요"),
    "answer": ("보완해서 다시 제출", "요청받은 내용을 적어 주세요"),
}


class ClaimsApi(Protocol):
    def claims(self, box: str) -> list[ClaimOut]: ...

    def decide(self, claim: ClaimOut, action: str, comment: str = "") -> ActionResult: ...


def steps_view(claim: ClaimOut) -> QWidget:
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    for n, step in enumerate(claim.steps):
        if n:
            line.addWidget(label("›", "sub"))
        now = n == claim.step and claim.status not in ("approved", "rejected")
        past = n < claim.step or claim.status == "approved"
        tone = "warn" if now else "ok" if past else ""
        line.addWidget(badge(f"{step} (현재)" if now else step, tone))
    line.addStretch()
    return row


class ClaimCard(QFrame):
    """청구 한 건. acting이 있으면 그 사람이 누를 수 있는 버튼을 보여 준다."""

    def __init__(
        self,
        claim: ClaimOut,
        inbox: bool,
        on_act: Callable[[ClaimOut, str, str], None],
        on_open: Callable[[str], None],
        on_receipt: Callable[[str], None],
    ) -> None:
        super().__init__()
        self.claim = claim
        self._on_act = on_act
        self.setObjectName("claim")
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(16, 12, 16, 13)
        self._box.setSpacing(9)
        top = QHBoxLayout()
        who = f"{claim.claim_no} {claim.user_name}" if inbox else claim.claim_no
        top.addWidget(label(who, "strong"))
        top.addWidget(label(f"· {claim.amount:,}원 · {claim.title}"))
        top.addStretch()
        if inbox and claim.advice:
            top.addWidget(badge(f"검토 의견: {claim.advice}", ADVICE_TONES[claim.advice]))
        elif not inbox:
            top.addWidget(badge(claim.status_name, STATUS_TONES.get(claim.status, "")))
        self._box.addLayout(top)
        rows = []
        if claim.merchant:
            rows.append(CardRow(label="영수증", value=f"{claim.receipt_date} · {claim.merchant}"))
        if claim.limit_text:
            rows.append(CardRow(label="규정", value=claim.limit_text))
        if claim.reason:
            rows.append(CardRow(label="신청 사유", value=claim.reason))
        if inbox:
            rows.append(CardRow(label="검토", value="\n".join(claim.advice_reasons)))
        if claim.fix_request:
            rows.append(CardRow(label="보완 요청", value=claim.fix_request))
        self._box.addWidget(rows_view(rows))
        if claim.has_receipt:
            self.receipt_button = button(
                "영수증 원본 보기", lambda: on_receipt(claim.claim_no), "chip"
            )
            self.receipt_button.setIcon(theme.pixmap("receipt", theme.SUB, 16))
            self._box.addWidget(self.receipt_button, 0, Qt.AlignmentFlag.AlignLeft)
        if claim.cites:
            self._box.addWidget(chips(claim.cites, on_open))
        self._box.addWidget(steps_view(claim))
        self.buttons: dict[str, QPushButton] = {}
        if inbox:
            approve = "승인"
            if claim.exception and claim.status == "submitted":
                approve = "승인 (재무팀으로)"
            self._add_buttons({"approve": approve, "reject": "반려", "fix": "보완 요청"})
        elif claim.status == "needs_fix":
            self._add_buttons({"answer": "보완하기"})
        self.comment = QLineEdit()
        self.comment.hide()
        self.send = button("", self._send, "primary")
        self.send.hide()
        self._action = ""
        ask = QHBoxLayout()
        ask.addWidget(self.comment, 1)
        ask.addWidget(self.send)
        self._box.addLayout(ask)

    def _add_buttons(self, names: dict[str, str]) -> None:
        line = QHBoxLayout()
        for n, (action, text) in enumerate(names.items()):
            made = button(text, lambda a=action: self._press(a), "" if n else "primary")  # type: ignore[misc]
            self.buttons[action] = made
            line.addWidget(made)
        line.addStretch()
        self._box.addLayout(line)

    def _press(self, action: str) -> None:
        if action == "approve":
            self._act(action, "")
            return
        text, hint = ASK[action]  # 반려·보완은 이유를 적어야 보낼 수 있다
        self._action = action
        self.comment.setPlaceholderText(hint)
        self.send.setText(text)
        self.comment.show()
        self.send.show()
        self.comment.setFocus()

    def _send(self) -> None:
        if len(self.comment.text().strip()) >= 2:
            self._act(self._action, self.comment.text().strip())

    def _act(self, action: str, comment: str) -> None:
        for made in (*self.buttons.values(), self.send):
            made.setEnabled(False)  # 두 번 누르지 못하게
        self._on_act(self.claim, action, comment)


class ClaimsView(QWidget):
    loaded = Signal(int)  # 목록을 받으면 건수를 알린다
    receipt_asked = Signal(str)  # 영수증 원본을 볼 청구 번호

    def __init__(self, api: ClaimsApi, box: str, on_open: Callable[[str], None]) -> None:
        super().__init__()
        self._api, self._kind, self._on_open = api, box, on_open
        self.setObjectName("ground")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.status = label("", "sub", wrap=True)
        self.status.setContentsMargins(22, 12, 22, 0)
        self.status.hide()
        self.list = Stream()
        layout.addWidget(self.status)
        layout.addWidget(self.list)
        self.cards: list[ClaimCard] = []

    def refresh(self) -> None:
        run_in_background(lambda: self._api.claims(self._kind), self._show, self._say)

    def _show(self, claims: list[ClaimOut]) -> None:
        self.list.reset(follow=False)
        inbox = self._kind == "inbox"
        self.cards = []
        for claim in claims if inbox else reversed(claims):  # 내 청구는 최근 것부터
            card = ClaimCard(claim, inbox, self._act, self._on_open, self.receipt_asked.emit)
            self.cards.append(card)
            self.list.add(card, side="full")
        if not claims:
            empty = "결재를 기다리는 청구가 없어요." if inbox else "아직 올린 청구가 없어요."
            self.list.add(label(empty, "sub"), keep=False)
        elif inbox:
            note = (
                "검토 의견은 규정과 맞춰 본 결과이고 결정은 결재자가 합니다 · "
                "결재 기록과 판단 근거는 감사 로그에 남습니다"
            )
            self.list.add(label(note, "faint"), keep=False)
        self.loaded.emit(len(claims))

    def _act(self, claim: ClaimOut, action: str, comment: str) -> None:
        run_in_background(
            lambda: self._api.decide(claim, action, comment), self._done, self._failed
        )

    def _done(self, result: ActionResult) -> None:
        self._say(result.message)
        self.refresh()

    def _failed(self, message: str) -> None:
        self._say(message)
        self.refresh()

    def _say(self, message: str) -> None:
        self.status.setText(message)
        self.status.setVisible(bool(message))
