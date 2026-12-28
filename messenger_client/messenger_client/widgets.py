"""여러 화면이 함께 쓰는 조각: 얼굴 동그라미 · 배지 · 말풍선 · 카드 · 대화 흐름."""

from collections.abc import Callable

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QTextDocument
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shared.agent_api import Card, CardRow, ClaimOut

from messenger_client import theme

BUBBLE_WIDTH, CARD_WIDTH = 430, 500
OpenCite = Callable[[str], None]
STATUS_TONES = {
    "submitted": "warn",
    "finance_review": "warn",
    "needs_fix": "bad",
    "approved": "ok",
    "rejected": "bad",
}


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    """글자 그대로 보여 주는 라벨. 상대가 보낸 글이 HTML로 해석되지 않게 한다."""
    made = QLabel(text)
    made.setTextFormat(Qt.TextFormat.PlainText)
    made.setObjectName(name)
    made.setWordWrap(wrap)
    return made


def badge(text: str, tone: str = "") -> QLabel:
    ink, ground = theme.TONES[tone]
    made = label(text)
    made.setStyleSheet(
        f"color: {ink}; background: {ground}; border-radius: 6px; padding: 2px 8px;"
        "font-size: 12px; font-weight: 700;"
    )
    made.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return made


def count_badge(count: int) -> QLabel:
    made = label(str(count) if count < 100 else "99+")
    made.setAlignment(Qt.AlignmentFlag.AlignCenter)
    made.setStyleSheet(
        f"background: {theme.ALERT}; color: white; border-radius: 9px; font-size: 11px;"
        "font-weight: 700; padding: 0 5px;"
    )
    made.setFixedHeight(18)
    made.setMinimumWidth(18)
    return made


def button(text: str, on_click: Callable[[], object], name: str = "") -> QPushButton:
    made = QPushButton(text)
    made.setObjectName(name)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    made.clicked.connect(lambda _checked=False: on_click())
    return made


def clear(layout: QLayout) -> None:
    while (item := layout.takeAt(0)) is not None:
        if (widget := item.widget()) is not None:
            widget.hide()
            widget.deleteLater()
        elif (inner := item.layout()) is not None:
            clear(inner)


class Avatar(QWidget):
    """성 한 글자가 든 동그라미. online이 None이 아니면 접속 점을 찍는다."""

    def __init__(self, text: str, online: bool | None = None, icon: str = "") -> None:
        super().__init__()
        self._text, self._online, self._icon = text[:1], online, icon
        self.setFixedSize(42, 42)

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.BLUE_BG if self._icon else "#d3d0c6"))
        p.drawEllipse(QRectF(1, 1, 40, 40))
        if self._icon:
            p.drawPixmap(11, 11, theme.pixmap(self._icon, theme.BLUE, 20))
        else:
            font = QFont(self.font())
            font.setPixelSize(16)
            p.setFont(font)
            p.setPen(QColor("#4a4842"))
            p.drawText(QRectF(1, 1, 40, 40), Qt.AlignmentFlag.AlignCenter, self._text)
        if self._online is not None:
            p.setPen(QColor("white"))
            p.setBrush(QColor(theme.ONLINE if self._online else theme.OFFLINE))
            p.drawEllipse(QRectF(30, 30, 10, 10))


class RichLabel(QLabel):
    """업무도우미의 답. 굵은 글씨·목록만 보여 주고, 답에 섞인 HTML은 해석하지 않는다."""

    def __init__(self, text: str, width: int) -> None:
        super().__init__()
        doc = QTextDocument()
        doc.setDefaultFont(self._sized())
        doc.setDocumentMargin(0)
        doc.setMarkdown(text, QTextDocument.MarkdownFeature.MarkdownNoHTML)
        wide = min(width, int(doc.idealWidth()) + 6)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setText(doc.toHtml())
        self.setWordWrap(True)
        self.setFixedWidth(wide)
        self.setMinimumHeight(self.heightForWidth(wide))
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.plain = text

    def _sized(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(14)
        return font


def plain_block(text: str, width: int) -> QLabel:
    """짧으면 글자 길이만큼, 길면 width에서 줄을 바꾸는 글."""
    made = label(text, wrap=True)
    font = QFont(made.font())
    font.setPixelSize(14)
    made.setFont(font)
    doc = QTextDocument()
    doc.setDefaultFont(font)
    doc.setDocumentMargin(0)
    doc.setPlainText(text)
    wide = min(width, int(doc.idealWidth()) + 6)
    made.setFixedWidth(wide)
    made.setMinimumHeight(made.heightForWidth(wide))
    made.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return made


def chips(cites: list[str], on_open: OpenCite) -> QWidget:
    """근거 조항. 누르면 그 규정 문서를 연다."""
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(6)
    for cite in cites:
        made = button(cite, lambda c=cite: on_open(c), "chip")  # type: ignore[misc]
        made.setIcon(theme.pixmap("doc", theme.SUB, 16))
        made.setToolTip("규정 문서 열기")
        line.addWidget(made)
    line.addStretch()
    return row


class Bubble(QFrame):
    def __init__(self, text: str, mine: bool, who: str = "", rich: bool = False) -> None:
        super().__init__()
        self.setObjectName("mine" if mine else "bubble")
        self.text, self.mine, self.note = text, mine, ""
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(14, 9, 14, 10)
        self.box.setSpacing(4)
        if who:
            self.box.addWidget(label(who, "faint"))
        self.box.addWidget(
            RichLabel(text, BUBBLE_WIDTH) if rich else plain_block(text, BUBBLE_WIDTH)
        )
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)


def rows_view(rows: list[CardRow]) -> QWidget:
    view = QWidget()
    grid = QGridLayout(view)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(6)
    for n, row in enumerate(rows):
        grid.addWidget(label(row.label, "sub"), n, 0, Qt.AlignmentFlag.AlignTop)
        line = QHBoxLayout()
        line.setSpacing(8)
        room = CARD_WIDTH - 210 if row.badge else CARD_WIDTH - 110
        line.addWidget(plain_block(row.value, room))
        if row.badge:
            line.addWidget(badge(row.badge, row.tone), 0, Qt.AlignmentFlag.AlignTop)
        line.addStretch()
        grid.addLayout(line, n, 1)
    grid.setColumnStretch(1, 1)
    return view


def claim_line(claim: ClaimOut) -> QWidget:
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.addWidget(label(claim.claim_no, "strong"))
    line.addWidget(label(claim.title))
    line.addStretch()
    line.addWidget(label(f"{claim.amount:,}원"))
    line.addWidget(badge(claim.status_name, STATUS_TONES.get(claim.status, "")))
    return row


class CardView(QFrame):
    """도구 결과를 표로 보여 주는 카드."""

    def __init__(self, card: Card, on_open: OpenCite) -> None:
        super().__init__()
        self.card = card
        self.setObjectName("card")
        self.setFixedWidth(CARD_WIDTH)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        head = QFrame()
        warn = card.tone == "warn"
        head.setObjectName("cardheadwarn" if warn else "cardhead")
        line = QHBoxLayout(head)
        line.setContentsMargins(14, 9, 14, 9)
        icon = QLabel()
        color = theme.TONES["warn"][0] if warn else theme.INK
        icon.setPixmap(theme.pixmap("warn" if warn else "receipt", color, 18))
        line.addWidget(icon)
        line.addWidget(label(card.title, "strong"))
        line.addWidget(label(card.note, "sub"))
        line.addStretch()
        box.addWidget(head)
        body = QVBoxLayout()
        body.setContentsMargins(14, 11, 14, 12)
        body.setSpacing(9)
        if card.rows:
            body.addWidget(rows_view(card.rows))
        for claim in card.claims:
            body.addWidget(claim_line(claim))
        if not card.rows and not card.claims:
            body.addWidget(label("해당하는 청구가 없어요.", "sub"))
        if card.cites:
            body.addWidget(chips(card.cites, on_open))
        box.addLayout(body)


class Stream(QScrollArea):
    """위에서 아래로 쌓이는 대화. 새 말이 붙으면 끝으로 내려간다."""

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        self._box = QVBoxLayout(inside)
        self._box.setContentsMargins(20, 16, 20, 16)
        self._box.setSpacing(9)
        self._box.addStretch()
        self.setWidget(inside)
        self.items: list[QWidget] = []
        self._follow = True
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(lambda _low, high: bar.setValue(high) if self._follow else None)

    def add(self, widget: QWidget, side: str = "left", keep: bool = True) -> None:
        line = QWidget()
        row = QHBoxLayout(line)
        row.setContentsMargins(0, 0, 0, 0)
        if side in ("right", "center"):
            row.addStretch()
        row.addWidget(widget)
        if side in ("left", "center"):
            row.addStretch()
        self._box.insertWidget(self._box.count() - 1, line)
        if keep:
            self.items.append(widget)

    def reset(self, follow: bool = True) -> None:
        self._follow = follow
        clear(self._box)
        self._box.addStretch()
        self.items = []


def header(title: str, sub: str, avatar: QWidget | None) -> tuple[QFrame, QLabel, QLabel]:
    frame = QFrame()
    frame.setObjectName("header")
    frame.setFixedHeight(68)
    line = QHBoxLayout(frame)
    line.setContentsMargins(18, 8, 18, 8)
    line.setSpacing(12)
    if avatar is not None:
        line.addWidget(avatar)
    words = QVBoxLayout()
    words.setSpacing(1)
    top, below = label(title, "title"), label(sub, "sub")
    words.addStretch()
    words.addWidget(top)
    words.addWidget(below)
    words.addStretch()
    line.addLayout(words)
    line.addStretch()
    return frame, top, below


def list_row(avatar: QWidget, title: str, note: str, sub: str, unread: int = 0) -> QWidget:
    """목록 한 줄: 얼굴 · 이름 · 부서 · 마지막 말 · 안 읽은 수."""
    row = QWidget()
    row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    line = QHBoxLayout(row)
    line.setContentsMargins(14, 10, 14, 10)
    line.setSpacing(12)
    line.addWidget(avatar)
    words = QVBoxLayout()
    words.setSpacing(2)
    top = QHBoxLayout()
    top.setSpacing(6)
    top.addWidget(label(title, "strong"))
    top.addWidget(label(note, "sub"))
    top.addStretch()
    words.addLayout(top)
    below = label(sub, "sub")
    below.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    words.addWidget(below)
    line.addLayout(words, 1)
    if unread:
        line.addWidget(count_badge(unread))
    return row


ROW_SIZE = QSize(100, 66)
