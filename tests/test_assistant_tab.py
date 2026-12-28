"""업무도우미 화면 시험. 서버 대신 가짜 창구(FakeAgent)를 끼운다."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from messenger_client.assistant_tab import AssistantTab, PendingCard
from messenger_client.chat_window import ChatWindow
from messenger_client.file_picker import places
from messenger_client.main_window import MainWindow
from messenger_client.widgets import Bubble, CardView
from PySide6.QtCore import QBuffer, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QImage
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot
from shared.agent_api import (
    ActionResult,
    Card,
    CardRow,
    ChatReply,
    ClaimOut,
    PendingOut,
    PolicyOut,
)
from shared.auth_api import MeResponse
from shared.chat import ConversationOut, MessageEvent, MessageOut, ReadyEvent

KIM = MeResponse(username="kim", display_name="김민준", role="employee", dept="영업팀")
LEE = MeResponse(username="lee", display_name="이서연", role="team_lead", dept="영업팀")
CLAIM = ClaimOut(
    claim_no="EX-0001",
    user_id="kim",
    user_name="김민준",
    title="부산 출장 숙박",
    amount=210_000,
    exception=True,
    reason="행사 기간",
    status="submitted",
    status_name="팀장 결재 대기",
    version=1,
    advice="확인 필요",
    advice_reasons=["한도 150,000원을 60,000원 초과"],
    cites=["출장규정 제7조 4항"],
    steps=["제출", "팀장", "재무팀", "완료"],
    step=1,
    has_receipt=True,
)


class FakeAgent:
    def __init__(self) -> None:
        self.asked: list[tuple[str, str | None]] = []
        self.confirmed: list[str] = []
        self.rejected: list[str] = []
        self.down = False
        self.decided: list[tuple[str, str, str]] = []

    def chat(self, text: str, receipt_id: str | None = None) -> ChatReply:
        self.asked.append((text, receipt_id))
        if self.down:
            raise OSError("업무도우미 서버에 연결할 수 없습니다")
        if "청구" in text:
            rows = [CardRow(label="사유", value="행사 기간이라 방이 없었어")]
            pending = PendingOut(
                action_id="act_1",
                tool="request_exception",
                args={},
                decision="need_confirm",
                rows=rows,
                confirm_label="예외 승인 요청",
            )
            card = Card(title="영수증 인식 결과", rows=[CardRow(label="금액", value="210,000원")])
            return ChatReply(reply="올릴까요?", pending=pending, request_id="r1", cards=[card])
        return ChatReply(reply="**15만 원**이에요.", request_id="r2", cites=["출장규정 제7조 2항"])

    def confirm(self, action_id: str) -> ActionResult:
        self.confirmed.append(action_id)
        return ActionResult(decision="executed", message="제출했어요. 청구 번호 EX-0001")

    def reject(self, action_id: str) -> None:
        self.rejected.append(action_id)

    def upload(self, content: bytes) -> str:
        return "r-abc123"

    def claims(self, box: str) -> list[ClaimOut]:
        return [CLAIM]

    def decide(self, claim: ClaimOut, action: str, comment: str = "") -> ActionResult:
        self.decided.append((claim.claim_no, action, comment))
        return ActionResult(decision="executed", message="처리했어요.")

    def receipt(self, claim_no: str) -> tuple[bytes, str]:
        out = QBuffer()
        out.open(QBuffer.OpenModeFlag.WriteOnly)
        picture = QImage(900, 300, QImage.Format.Format_RGB32)
        picture.fill(Qt.GlobalColor.white)
        picture.save(out, "PNG")  # type: ignore[call-overload]
        return out.data().data(), "image/png"

    def policies(self) -> list[PolicyOut]:
        base = {"number": "1", "effective": "2026-01-01", "owner": "재무팀", "articles": 24}
        return [PolicyOut.model_validate({"title": "경비규정", **base})]

    def policy_pdf(self, title: str) -> bytes:
        return b"%PDF"


def make_tab(qtbot: QtBot, me: MeResponse = KIM) -> tuple[AssistantTab, FakeAgent]:
    agent = FakeAgent()
    tab = AssistantTab(agent, me)
    qtbot.addWidget(tab)
    return tab, agent


def said(tab: AssistantTab) -> list[str]:
    return [b.text for b in tab.expense.stream.items if isinstance(b, Bubble)]


def ask(tab: AssistantTab, text: str) -> None:
    tab.expense.input.setText(text)
    tab.expense.input.returnPressed.emit()


def waiting(tab: AssistantTab) -> list[PendingCard]:
    return [w for w in tab.expense.stream.items if isinstance(w, PendingCard)]


def test_말을_걸면_답과_근거를_보여_준다(qtbot: QtBot) -> None:
    tab, _ = make_tab(qtbot)
    ask(tab, "숙박비 한도가 얼마야?")
    qtbot.waitUntil(lambda: len(said(tab)) == 2, timeout=3000)
    assert said(tab) == ["숙박비 한도가 얼마야?", "**15만 원**이에요."]
    assert waiting(tab) == []


def test_영수증을_붙이면_번호를_함께_보내고_한_번_쓰면_떼어_낸다(
    qtbot: QtBot, tmp_path: Path
) -> None:
    tab, agent = make_tab(qtbot)
    photo = tmp_path / "영수증.png"
    photo.write_bytes(b"png")
    tab.expense.attach(photo)
    qtbot.waitUntil(lambda: tab.expense.attached.count() > 0, timeout=3000)
    ask(tab, "18만 원 청구해 줘")
    qtbot.waitUntil(lambda: len(waiting(tab)) == 1, timeout=3000)
    ask(tab, "하나 더 물어볼게")
    qtbot.waitUntil(lambda: len(agent.asked) == 2, timeout=3000)
    assert agent.asked == [("18만 원 청구해 줘", "r-abc123"), ("하나 더 물어볼게", None)]


def test_영수증_올리기를_누르면_고른_파일이_올라간다(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tab, _ = make_tab(qtbot)
    photo = tmp_path / "점심.JPG"
    photo.write_bytes(b"jpg")
    monkeypatch.setattr("messenger_client.assistant_tab.pick_receipt", lambda _parent: photo)
    assert tab.expense.attach_button.text() == "영수증 올리기"
    tab.expense.attach_button.click()
    qtbot.waitUntil(lambda: tab.expense.attached.count() > 0, timeout=3000)
    assert tab.expense.attach_button.text() == "영수증 올리기"


def test_파일을_끌어다_놓아도_올라가고_다른_파일은_거절한다(qtbot: QtBot, tmp_path: Path) -> None:
    tab, _ = make_tab(qtbot)

    def drop(path: Path) -> None:
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(path))])
        copy, left, none = (
            Qt.DropAction.CopyAction,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        tab.expense.dropEvent(QDropEvent(QPointF(5, 5), copy, data, left, none))

    note, photo = tmp_path / "메모.txt", tmp_path / "점심.png"
    note.write_text("x")
    photo.write_bytes(b"png")
    drop(note)
    assert "JPG, PNG, PDF" in said(tab)[-1]
    drop(photo)
    qtbot.waitUntil(lambda: tab.expense.attached.count() > 0, timeout=3000)


def test_파일_찾기의_바로가기에는_있는_폴더만_나온다(tmp_path: Path) -> None:
    home, users = tmp_path / "home", tmp_path / "Users"
    for folder in (home / "Downloads", users / "me" / "Downloads", users / "Public" / "Downloads"):
        folder.mkdir(parents=True)
    found = places(home, users, tmp_path)
    assert found == [home, home / "Downloads", users / "me" / "Downloads"]


def test_확인_카드에_사유가_다_보이고_누르면_실행한다(qtbot: QtBot) -> None:
    tab, agent = make_tab(qtbot)
    ask(tab, "숙박비 청구해 줘")
    qtbot.waitUntil(lambda: len(waiting(tab)) == 1, timeout=3000)
    [card] = waiting(tab)
    assert "행사 기간이라 방이 없었어" in [w.text() for w in card.findChildren(QLabel)]
    assert [w.card.title for w in tab.expense.stream.items if isinstance(w, CardView)] == [
        "영수증 인식 결과"
    ]
    assert agent.confirmed == []  # 누르기 전에는 아무것도 실행되지 않는다
    card.confirm_button.click()
    card.confirm_button.click()  # 두 번 눌러도
    qtbot.waitUntil(lambda: "제출했어요" in said(tab)[-1], timeout=3000)
    assert agent.confirmed == ["act_1"]  # 한 번만 보낸다


def test_취소하면_실행하지_않는다(qtbot: QtBot) -> None:
    tab, agent = make_tab(qtbot)
    ask(tab, "숙박비 청구해 줘")
    qtbot.waitUntil(lambda: len(waiting(tab)) == 1, timeout=3000)
    waiting(tab)[0].reject_button.click()
    qtbot.waitUntil(lambda: agent.rejected == ["act_1"], timeout=3000)
    qtbot.waitUntil(lambda: "취소했어요" in said(tab)[-1], timeout=3000)
    assert agent.confirmed == []


def test_결재함은_결재자만_보고_반려는_사유를_적어야_한다(qtbot: QtBot) -> None:
    assert "inbox" not in make_tab(qtbot)[0].keys
    tab, agent = make_tab(qtbot, LEE)
    assert tab.keys[0] == "inbox"
    qtbot.waitUntil(lambda: len(tab.inbox.cards) == 1, timeout=3000)
    card = tab.inbox.cards[0]
    assert card.buttons["approve"].text() == "승인 (재무팀으로)"
    card.buttons["reject"].click()
    card.send.click()
    assert agent.decided == []  # 사유가 비어 있으면 보내지 않는다
    card.comment.setText("영수증이 흐려요")
    card.send.click()
    qtbot.waitUntil(lambda: len(agent.decided) == 1, timeout=3000)
    assert agent.decided == [("EX-0001", "reject", "영수증이 흐려요")]


def test_결재함에서_영수증_원본을_연다(qtbot: QtBot) -> None:
    tab, _ = make_tab(qtbot, LEE)
    qtbot.waitUntil(lambda: len(tab.inbox.cards) == 1, timeout=3000)
    tab.inbox.cards[0].receipt_button.click()
    qtbot.waitUntil(lambda: hasattr(tab, "receipt_dialog"), timeout=3000)
    assert "EX-0001" in tab.receipt_dialog.windowTitle()
    assert 0 < tab.receipt_dialog.picture.pixmap().width() <= 580  # 창 너비에 맞춘다


class NoChat:
    def conversations(self) -> list[ConversationOut]:
        return []

    def messages(self, conversation_id: int, before: int | None = None) -> list[MessageOut]:
        return []

    def send_message(self, to: str, body: str) -> str:
        return "c-1"

    def mark_read(self, conversation_id: int, up_to: int) -> None:
        return None


def test_업무도우미_알림이_오면_알림_창이_뜨고_결재함으로_간다(qtbot: QtBot) -> None:
    chat = ChatWindow(LEE, NoChat(), NoChat(), lambda: [])
    tab, _ = make_tab(qtbot, LEE)
    window = MainWindow(chat, tab, LEE)
    qtbot.addWidget(window)
    window.show()
    window.handle_event(ReadyEvent(username="lee", online=["lee"]))
    at = datetime(2026, 12, 7, 6, 0, tzinfo=UTC)
    person = MessageOut(id=1, conversation_id=4, sender="kim", body="안녕", sent_at=at)
    window.handle_event(MessageEvent(message=person))
    assert window.toast.isHidden()  # 사람의 말에는 뜨지 않는다
    notice = MessageOut(id=2, conversation_id=5, sender="assistant", body="새 청구", sent_at=at)
    window.handle_event(MessageEvent(message=notice))
    assert (window.toast.text, window.toast.isVisible()) == ("새 청구", True)
    window.toast.open_button.click()
    assert window.stack.currentIndex() == 1
    assert tab.keys[tab.menu.currentRow()] == "inbox"
    assert window.toast.isHidden()


def test_보내지_못하면_쓴_말과_영수증을_되돌려_준다(qtbot: QtBot, tmp_path: Path) -> None:
    tab, agent = make_tab(qtbot)
    photo = tmp_path / "영수증.png"
    photo.write_bytes(b"png")
    tab.expense.attach(photo)
    qtbot.waitUntil(lambda: tab.expense.attached.count() > 0, timeout=3000)
    agent.down = True
    ask(tab, "18만 원 확인해 줘")
    qtbot.waitUntil(lambda: tab.expense.input.text() == "18만 원 확인해 줘", timeout=3000)
    agent.down = False
    tab.expense.input.returnPressed.emit()
    qtbot.waitUntil(lambda: len(agent.asked) == 2, timeout=3000)
    assert agent.asked[0] == agent.asked[1] == ("18만 원 확인해 줘", "r-abc123")
